import time
import signal
import logging
import datetime
import os
import shutil
import argparse

from config import AGENT_MODE, AGENT_POLL_INTERVAL_SECONDS, BACKUP_DISK_USED_THRESHOLD, DEFAULT_BACKUP_DIR, setup_logging
import db
import services
import messages

logger = setup_logging("agent", "agent.log")
running = True

def handle_sigterm(*args):
    global running
    logger.info(messages.MSG_SIG_TERM)
    running = False

signal.signal(signal.SIGTERM, handle_sigterm)
signal.signal(signal.SIGINT, handle_sigterm)

def check_disk_space():
    if not BACKUP_DISK_USED_THRESHOLD:
        return True
    usage_path = DEFAULT_BACKUP_DIR
    while usage_path and not os.path.exists(usage_path):
        parent = os.path.dirname(os.path.abspath(usage_path))
        if parent == usage_path:
            break
        usage_path = parent
    usage = shutil.disk_usage(usage_path or os.getcwd())
    percent = (usage.used / usage.total) * 100
    if percent > BACKUP_DISK_USED_THRESHOLD:
        logger.warning(messages.MSG_DISK_USAGE_EXCEEDED.format(percent, BACKUP_DISK_USED_THRESHOLD))
        return False
    return True


def process_job(job):
    services.run_job_backup(dict(job))

def configure_from_args(argv=None):
    """CLI overrides for agent mode; env values stay the defaults."""
    global AGENT_MODE, AGENT_POLL_INTERVAL_SECONDS
    parser = argparse.ArgumentParser(description="Backup agent")
    parser.add_argument("--mode", choices=("POLL", "ONETIME", "poll", "onetime"), default=AGENT_MODE)
    parser.add_argument("--poll-interval", type=int, default=AGENT_POLL_INTERVAL_SECONDS)
    args = parser.parse_args(argv)
    if args.poll_interval <= 0:
        parser.error("--poll-interval должен быть положительным числом секунд")
    AGENT_MODE = args.mode.upper()
    AGENT_POLL_INTERVAL_SECONDS = args.poll_interval

def agent_loop():
    logger.info(messages.MSG_AGENT_START.format(AGENT_MODE))
    db.init_db()

    while running:
        logger.debug(messages.MSG_AGENT_TICK)

        services.cancel_invalid_jobs()

        if check_disk_space():

            services.schedule_cron_jobs()

            now_utc = services.utc_now()
            now_str = now_utc.isoformat()
            logger.info(messages.LOG_CHECKING_DUE.format(status=messages.STATUS_PENDING, now=now_str))
            due_job_row = services.get_due_pending_job(now_utc)

            if due_job_row:
                due_job = dict(due_job_row)
                try:
                    process_job(due_job)
                except Exception as e:
                    logger.error("Критическая ошибка при обработке задания %s: %s", due_job.get("id"), e, exc_info=True)
                logger.info(
                    "Сразу следующая проверка pending (без ожидания интервала). "
                    "Локальное время: %s | UTC: %s",
                    datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                )
                continue
            else:
                logger.info(messages.MSG_NO_DUE_JOB)

        if AGENT_MODE == "ONETIME":
            break

        next_wake_local = datetime.datetime.now() + datetime.timedelta(seconds=AGENT_POLL_INTERVAL_SECONDS)
        next_wake_utc = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=AGENT_POLL_INTERVAL_SECONDS)
        logger.info(
            messages.MSG_NEXT_WAKE.format(next_wake_local.strftime("%Y-%m-%d %H:%M:%S"))
            + " | UTC: "
            + next_wake_utc.strftime("%Y-%m-%d %H:%M:%S"),
        )
        for _ in range(AGENT_POLL_INTERVAL_SECONDS):
            if not running:
                break
            time.sleep(1)

    logger.info(messages.MSG_AGENT_STOP)

if __name__ == "__main__":
    configure_from_args()
    agent_loop()
