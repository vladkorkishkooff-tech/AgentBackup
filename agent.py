import sys
import time
import signal
import logging
import datetime
import os
import shutil
import traceback

from config import AGENT_MODE, AGENT_POLL_INTERVAL_SECONDS, BACKUP_DISK_USED_THRESHOLD, DEFAULT_BACKUP_DIR, setup_logging
import db
import services
import runner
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
    job_id = job["id"]
    logger.info(messages.MSG_JOB_START.format(job_id))
    db.execute("UPDATE jobs SET status = ? WHERE id = ?", (messages.STATUS_PROCESSING, job_id))
    
    try:
        # Fetch task and target
        task_row = db.fetch_one("SELECT * FROM task WHERE id = ?", (job["task_id"],))
        if not task_row:
            raise ValueError(f"Task {job['task_id']} not found")
        task = dict(task_row)
        
        target_row = db.fetch_one("SELECT * FROM target WHERE id = ?", (task["target_id"],))
        if not target_row:
            raise ValueError(f"Target {task['target_id']} not found")
        target = dict(target_row)
        
        # Get SSH Key path if linked
        if target["ssh_key_id"]:
            ssh_k = db.fetch_one("SELECT path FROM ssh_key WHERE id = ?", (target["ssh_key_id"],))
            target["ssh_key_path"] = ssh_k["path"] if ssh_k else ""
        else:
            target["ssh_key_path"] = ""
            
        # Get scripts
        pre_script = None
        post_script = None
        if task["pre_script_id"]:
            s = db.fetch_one("SELECT path, name FROM script WHERE id = ?", (task["pre_script_id"],))
            if s and os.path.exists(s["path"]):
                with open(s["path"], "r", encoding="utf-8") as f:
                    pre_script = {"name": s["name"], "content": f.read()}
            else:
                missing_path = s["path"] if s else "<нет записи>"
                raise FileNotFoundError(messages.MSG_SCRIPT_NOT_FOUND.format(task["pre_script_id"], missing_path))
        if task["post_script_id"]:
            s = db.fetch_one("SELECT path, name FROM script WHERE id = ?", (task["post_script_id"],))
            if s and os.path.exists(s["path"]):
                with open(s["path"], "r", encoding="utf-8") as f:
                    post_script = {"name": s["name"], "content": f.read()}
            else:
                missing_path = s["path"] if s else "<нет записи>"
                raise FileNotFoundError(messages.MSG_SCRIPT_NOT_FOUND.format(task["post_script_id"], missing_path))
            
        # Get GPG key path from task or default
        gpg_pubkey_path = task.get("gpg_key") or ""
        if gpg_pubkey_path and not os.path.exists(gpg_pubkey_path):
            # Fallback for local testing if not in task or not found
            fallback = os.path.join(os.getcwd(), "gpg.asc")
            if os.path.exists(fallback):
                gpg_pubkey_path = fallback

        # Effective backup dir
        effective_backup_dir = task.get("backup_dir") or DEFAULT_BACKUP_DIR

        # Run backup
        local_file = runner.run_backup_job(
            task=task,
            target=target,
            pre_script=pre_script,
            post_script=post_script,
            gpg_pubkey_path=gpg_pubkey_path,
            backup_dir=effective_backup_dir
        )
        
        logger.info(messages.MSG_JOB_SUCCESS.format(job_id, local_file))
        db.execute("UPDATE jobs SET status = ?, end_at = ? WHERE id = ?", (messages.STATUS_SUCCESS, services.db_time(), job_id))
    except Exception as e:
        error_msg = str(e)
        import subprocess
        if isinstance(e, subprocess.CalledProcessError):
            stderr = (e.stderr or "").strip()
            if "Permissions" in stderr and "too open" in stderr:
                error_msg += f"\nВНИМАНИЕ: Ошибка прав доступа к SSH-ключу! Убедитесь, что права на ключ установлены как 0600.\nДетали: {stderr}"
            elif stderr:
                error_msg += f"\nДетали ошибки: {stderr}"
        logger.error(messages.MSG_JOB_FAILED.format(job_id, error_msg))
        logger.debug(traceback.format_exc())
        db.execute("UPDATE jobs SET status = ?, end_at = ? WHERE id = ?", (messages.STATUS_FAILED, services.db_time(), job_id))

def agent_loop():
    logger.info(messages.MSG_AGENT_START.format(AGENT_MODE))
    db.init_db()
    
    while running:
        logger.debug(messages.MSG_AGENT_TICK)
        
        # Steps 1 & 2: Cancel invalid/updated jobs
        services.cancel_invalid_jobs()
            
        # Step 3: Check disk space
        if check_disk_space():
            
            # Step 4: Create missing cron jobs
            services.schedule_cron_jobs()
                        
            # Step 5: Process one pending job that is due
            now_utc = services.utc_now()
            now_str = now_utc.isoformat()
            logger.info(messages.LOG_CHECKING_DUE.format(status=messages.STATUS_PENDING, now=now_str))
            due_job_row = services.get_due_pending_job(now_utc)
            
            if due_job_row:
                due_job = dict(due_job_row)
                process_job(due_job)
                # If a job was processed, skip sleep and check for next due job immediately
                if AGENT_MODE != "ONETIME":
                    continue
            else:
                logger.info(messages.MSG_NO_DUE_JOB)
        
        if AGENT_MODE == "ONETIME":
            break
            
        # Sleep for interval, responding to signals
        next_wake = datetime.datetime.now() + datetime.timedelta(seconds=AGENT_POLL_INTERVAL_SECONDS)
        logger.info(messages.MSG_NEXT_WAKE.format(next_wake.strftime("%Y-%m-%d %H:%M:%S")))
        for _ in range(AGENT_POLL_INTERVAL_SECONDS):
            if not running:
                break
            time.sleep(1)
            
    logger.info(messages.MSG_AGENT_STOP)

if __name__ == "__main__":
    agent_loop()
