import datetime
import zoneinfo
import os
import shutil
import logging
from pathlib import Path
from db import fetch_all, fetch_one, execute
from config import TZ
import messages

def _get_logger():
    for base_name in ("backup", "agent"):
        base_logger = logging.getLogger(base_name)
        if base_logger.handlers:
            return logging.getLogger(f"{base_name}.services")
    return logging.getLogger("services")

def get_local_tz():
    try:
        return zoneinfo.ZoneInfo(TZ)
    except Exception:
        return datetime.timezone.utc

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

def local_now():
    return datetime.datetime.now(get_local_tz())

def to_utc(dt: datetime.datetime):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_local_tz())
    return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)

def db_time(dt: datetime.datetime | None = None) -> str:
    if dt is None:
        return utc_now().isoformat()
    if dt.tzinfo is None:
        return dt.isoformat()
    return to_utc(dt).isoformat()

def to_local(dt: datetime.datetime):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(get_local_tz())

def parse_db_time(time_str: str):
    if not time_str:
        return None
    try:
        dt = datetime.datetime.fromisoformat(time_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return to_local(dt)
    except Exception:
        return None

def parse_db_time_utc(time_str: str):
    if not time_str:
        return None
    try:
        dt = datetime.datetime.fromisoformat(time_str)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return None

# Services for SSH Keys
def list_ssh_keys():
    return fetch_all("SELECT * FROM ssh_key ORDER BY id ASC")

def get_ssh_key(key_id: int):
    return fetch_one("SELECT * FROM ssh_key WHERE id = ?", (key_id,))

def create_ssh_key(name: str, description: str, path: str):
    row_id = execute("INSERT INTO ssh_key (name, description, path) VALUES (?, ?, ?)", (name, description, path))
    _get_logger().info("Добавлен SSH-ключ: id=%s name=%s", row_id, name)
    return row_id

def delete_ssh_key(key_id: int):
    used = fetch_one("SELECT id FROM target WHERE ssh_key_id = ? LIMIT 1", (key_id,))
    if used:
        raise ValueError("Невозможно удалить: ключ используется в одном или нескольких хостах.")
    execute("DELETE FROM ssh_key WHERE id = ?", (key_id,))
    _get_logger().info("Удален SSH-ключ: id=%s", key_id)

# Services for Scripts
def list_scripts():
    return fetch_all("SELECT * FROM script ORDER BY id ASC")

def get_script(script_id: int):
    return fetch_one("SELECT * FROM script WHERE id = ?", (script_id,))

def create_script(name: str, description: str, path: str):
    row_id = execute("INSERT INTO script (name, description, path) VALUES (?, ?, ?)", (name, description, path))
    _get_logger().info("Добавлен скрипт: id=%s name=%s", row_id, name)
    return row_id

def delete_script(script_id: int):
    used = fetch_one("SELECT id FROM task WHERE pre_script_id = ? OR post_script_id = ? LIMIT 1", (script_id, script_id))
    if used:
        raise ValueError("Невозможно удалить: скрипт используется в одной или нескольких конфигурациях задач.")
    execute("DELETE FROM script WHERE id = ?", (script_id,))
    _get_logger().info("Удален скрипт: id=%s", script_id)

# Services for Targets (Hosts)
def list_targets():
    query = """
    SELECT t.*, 
    (SELECT COUNT(*) FROM task WHERE target_id = t.id) as config_count 
    FROM target t ORDER BY t.id ASC
    """
    return fetch_all(query)

def get_target(target_id: int):
    return fetch_one("SELECT * FROM target WHERE id = ?", (target_id,))

def create_target(data: dict):
    cols = list(data.keys())
    vals = tuple(data.values())
    placeholders = ",".join(["?"] * len(cols))
    row_id = execute(f"INSERT INTO target ({','.join(cols)}) VALUES ({placeholders})", vals)
    _get_logger().info("Добавлен хост: id=%s name=%s", row_id, data.get("name"))
    return row_id

def update_target(target_id: int, data: dict):
    if not data:
        return
    cols = list(data.keys())
    vals = list(data.values())
    set_clause = ", ".join([f"{c} = ?" for c in cols])
    vals.append(target_id)
    execute(f"UPDATE target SET {set_clause} WHERE id = ?", tuple(vals))
    _get_logger().info("Обновлен хост: id=%s", target_id)

def delete_target(target_id: int):
    used = fetch_one("SELECT id FROM task WHERE target_id = ? LIMIT 1", (target_id,))
    if used:
        raise ValueError("Невозможно удалить: хост используется в конфигурациях задач.")
    execute("DELETE FROM target WHERE id = ?", (target_id,))
    _get_logger().info("Удален хост: id=%s", target_id)

# Services for Tasks (Configurations)
def list_tasks():
    return fetch_all("SELECT * FROM task ORDER BY id ASC")

def get_task(task_id: int):
    return fetch_one("SELECT * FROM task WHERE id = ?", (task_id,))

def create_task(data: dict):
    data['upd'] = 0
    cols = list(data.keys())
    vals = tuple(data.values())
    placeholders = ",".join(["?"] * len(cols))
    row_id = execute(f"INSERT INTO task ({','.join(cols)}) VALUES ({placeholders})", vals)
    _get_logger().info("Добавлена конфигурация: id=%s name=%s", row_id, data.get("name"))
    return row_id

def update_task(task_id: int, data: dict):
    if not data:
        return
    data['upd'] = 1
    cols = list(data.keys())
    vals = list(data.values())
    set_clause = ", ".join([f"{c} = ?" for c in cols])
    vals.append(task_id)
    execute(f"UPDATE task SET {set_clause} WHERE id = ?", tuple(vals))
    _get_logger().info("Обновлена конфигурация: id=%s, upd=1", task_id)

def delete_task(task_id: int):
    used = fetch_one("SELECT id FROM jobs WHERE task_id = ? AND status NOT IN ('pending', 'success', 'failed', 'cancelled') LIMIT 1", (task_id,))
    if used:
        raise ValueError("Невозможно удалить: есть активные задания для этой конфигурации. Сначала отмените задания или деактивируйте задачу.")
    execute("DELETE FROM task WHERE id = ?", (task_id,))
    _get_logger().info("Удалена конфигурация: id=%s", task_id)

# Services for Jobs
def list_current_jobs(show_all=False):
    if show_all:
        return fetch_all("SELECT j.*, COALESCE(t.name, '<нет конфигурации>') as task_name FROM jobs j LEFT JOIN task t ON j.task_id = t.id ORDER BY j.id DESC")
    
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=60)
    rows = fetch_all("""
    SELECT j.*, COALESCE(t.name, '<нет конфигурации>') as task_name
    FROM jobs j LEFT JOIN task t ON j.task_id = t.id
    ORDER BY j.id DESC
    """)
    filtered = []
    for row in rows:
        if row["status"] in (messages.STATUS_PENDING, messages.STATUS_PROCESSING):
            filtered.append(row)
            continue
        end_at = parse_db_time_utc(row["end_at"])
        if end_at and end_at > cutoff:
            filtered.append(row)
    return filtered

def create_job(task_id: int, start_at_dt=None):
    start_at = utc_now().isoformat() if start_at_dt is None else db_time(start_at_dt)
    row_id = execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, start_at, messages.STATUS_PENDING))
    _get_logger().info("Создано задание: id=%s task_id=%s start_at=%s", row_id, task_id, start_at)
    return row_id

def cancel_job(job_id: int):
    execute("UPDATE jobs SET status = ?, end_at = ? WHERE id = ?", (messages.STATUS_CANCELLED, utc_now().isoformat(), job_id))
    _get_logger().info("Задание отменено: id=%s", job_id)

def get_job(job_id: int):
    return fetch_one("SELECT * FROM jobs WHERE id = ?", (job_id,))

def cancel_invalid_jobs():
    logger = _get_logger()
    now = utc_now()
    
    # Pending-задания без конфигурации или с неактивной конфигурацией не должны висеть вечно.
    invalid = fetch_all("""
        SELECT j.id
        FROM jobs j
        LEFT JOIN task t ON j.task_id = t.id
        WHERE j.status = ? AND (t.id IS NULL OR t.active = 0)
    """, (messages.STATUS_PENDING,))
    for j in invalid:
        cancel_job(j['id'])
        logger.info(messages.MSG_JOB_CANCELLED_INVALID.format(j["id"]))
    
    # 2. Cancel pending jobs if task was updated (upd = 1)
    upd_tasks = fetch_all("SELECT id FROM task WHERE upd = 1")
    for t in upd_tasks:
        # Check if there are actually pending jobs before logging
        pending_jobs = fetch_all(
            "SELECT id FROM jobs WHERE task_id = ? AND status = ?",
            (t['id'], messages.STATUS_PENDING)
        )
        execute("UPDATE jobs SET status = ?, end_at = ? WHERE task_id = ? AND status = ?", 
                (messages.STATUS_CANCELLED, now.isoformat(), t['id'], messages.STATUS_PENDING))
        execute("UPDATE task SET upd = 0 WHERE id = ?", (t['id'],))
        if pending_jobs:
            logger.info(messages.MSG_TASK_UPDATED_CANCELLED.format(t["id"]))

def get_due_pending_job(now_dt=None):
    now_dt = now_dt or datetime.datetime.now(datetime.timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=datetime.timezone.utc)
    rows = fetch_all("SELECT * FROM jobs WHERE status = ? ORDER BY id ASC", (messages.STATUS_PENDING,))
    for row in rows:
        start_at = parse_db_time_utc(row["start_at"])
        if start_at and start_at <= now_dt:
            return row
    return None

def schedule_cron_jobs():
    from croniter import croniter
    logger = _get_logger()
    active_cron_tasks = fetch_all("SELECT * FROM task WHERE active = 1 AND cron IS NOT NULL AND cron != ''")
    for t in active_cron_tasks:
        # Check if there is already a pending or processing job for this task
        existing = fetch_one("SELECT id FROM jobs WHERE task_id = ? AND status IN (?, ?) LIMIT 1", 
                             (t["id"], messages.STATUS_PENDING, messages.STATUS_PROCESSING))
        if not existing:
            # Parse cron relative to LOCAL time
            local_dt = local_now()
            try:
                cron = croniter(t["cron"], local_dt)
                next_run_local = cron.get_next(datetime.datetime)
                next_run_utc = to_utc(next_run_local)
                create_job(t["id"], next_run_utc)
                logger.info(messages.MSG_CRON_SCHEDULED.format(t["id"], next_run_utc.isoformat()))
            except Exception as exc:
                logger.error(messages.MSG_CRON_FAILED.format(t["id"], t["cron"]), exc_info=True)
