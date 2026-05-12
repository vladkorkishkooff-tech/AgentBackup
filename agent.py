import time
import signal
import logging
import datetime
import os
import shutil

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
    if not os.path.exists(DEFAULT_BACKUP_DIR):
        os.makedirs(DEFAULT_BACKUP_DIR, exist_ok=True)
    usage = shutil.disk_usage(DEFAULT_BACKUP_DIR)
    percent = (usage.used / usage.total) * 100
    if percent > BACKUP_DISK_USED_THRESHOLD:
        logger.warning(messages.MSG_DISK_USAGE_EXCEEDED.format(percent, BACKUP_DISK_USED_THRESHOLD))
        return False
    return True


def process_job(job):
    services.run_job_backup(dict(job))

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
                if AGENT_MODE != "ONETIME":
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
    agent_loop()
