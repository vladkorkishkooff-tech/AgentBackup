import datetime
import zoneinfo
import os
import shutil
from pathlib import Path
from db import fetch_all, fetch_one, execute
from config import TZ
import messages

def prepare_ssh_keys():
    """Copy SSH keys to /root/.ssh and set permissions (Docker/Linux only)"""
    if os.name == 'nt':
        return
        
    ssh_dir = Path("/root/.ssh")
    ssh_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(str(ssh_dir), 0o700)
    
    keys = fetch_all("SELECT id, path FROM ssh_key")
    for k in keys:
        src = Path(k['path'])
        if src.exists():
            dst = ssh_dir / f"key_{k['id']}"
            shutil.copy2(src, dst)
            os.chmod(str(dst), 0o600)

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
    return dt.astimezone(datetime.timezone.utc)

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

# Services for SSH Keys
def list_ssh_keys():
    return fetch_all("SELECT * FROM ssh_key ORDER BY id ASC")

def get_ssh_key(key_id: int):
    return fetch_one("SELECT * FROM ssh_key WHERE id = ?", (key_id,))

def create_ssh_key(name: str, description: str, path: str):
    return execute("INSERT INTO ssh_key (name, description, path) VALUES (?, ?, ?)", (name, description, path))

def delete_ssh_key(key_id: int):
    used = fetch_one("SELECT id FROM target WHERE ssh_key_id = ? LIMIT 1", (key_id,))
    if used:
        raise ValueError("Невозможно удалить: ключ используется в одном или нескольких хостах.")
    execute("DELETE FROM ssh_key WHERE id = ?", (key_id,))

# Services for Scripts
def list_scripts():
    return fetch_all("SELECT * FROM script ORDER BY id ASC")

def get_script(script_id: int):
    return fetch_one("SELECT * FROM script WHERE id = ?", (script_id,))

def create_script(name: str, description: str, path: str):
    return execute("INSERT INTO script (name, description, path) VALUES (?, ?, ?)", (name, description, path))

def delete_script(script_id: int):
    used = fetch_one("SELECT id FROM task WHERE pre_script_id = ? OR post_script_id = ? LIMIT 1", (script_id, script_id))
    if used:
        raise ValueError("Невозможно удалить: скрипт используется в одной или нескольких конфигурациях задач.")
    execute("DELETE FROM script WHERE id = ?", (script_id,))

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
    return execute(f"INSERT INTO target ({','.join(cols)}) VALUES ({placeholders})", vals)

def update_target(target_id: int, data: dict):
    if not data:
        return
    cols = list(data.keys())
    vals = list(data.values())
    set_clause = ", ".join([f"{c} = ?" for c in cols])
    vals.append(target_id)
    execute(f"UPDATE target SET {set_clause} WHERE id = ?", tuple(vals))

def delete_target(target_id: int):
    used = fetch_one("SELECT id FROM task WHERE target_id = ? LIMIT 1", (target_id,))
    if used:
        raise ValueError("Невозможно удалить: хост используется в конфигурациях задач.")
    execute("DELETE FROM target WHERE id = ?", (target_id,))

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
    return execute(f"INSERT INTO task ({','.join(cols)}) VALUES ({placeholders})", vals)

def update_task(task_id: int, data: dict):
    if not data:
        return
    data['upd'] = 1
    cols = list(data.keys())
    vals = list(data.values())
    set_clause = ", ".join([f"{c} = ?" for c in cols])
    vals.append(task_id)
    execute(f"UPDATE task SET {set_clause} WHERE id = ?", tuple(vals))

def delete_task(task_id: int):
    used = fetch_one("SELECT id FROM jobs WHERE task_id = ? AND status NOT IN ('pending', 'success', 'failed', 'cancelled') LIMIT 1", (task_id,))
    if used:
        raise ValueError("Невозможно удалить: есть активные задания для этой конфигурации. Сначала отмените задания или деактивируйте задачу.")
    execute("DELETE FROM task WHERE id = ?", (task_id,))

# Services for Jobs
def list_current_jobs(show_all=False):
    if show_all:
        return fetch_all("SELECT j.*, t.name as task_name FROM jobs j JOIN task t ON j.task_id = t.id ORDER BY j.id DESC")
    
    cutoff = (utc_now() - datetime.timedelta(minutes=60)).isoformat()
    query = """
    SELECT j.*, t.name as task_name 
    FROM jobs j JOIN task t ON j.task_id = t.id 
    WHERE j.status IN ('pending', 'processing') OR (j.end_at IS NOT NULL AND j.end_at > ?)
    ORDER BY j.id DESC
    """
    return fetch_all(query, (cutoff,))

def create_job(task_id: int, start_at_dt=None):
    if start_at_dt is None:
        start_at_dt = utc_now()
    import messages
    return execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, start_at_dt.isoformat(), messages.STATUS_PENDING))

def cancel_job(job_id: int):
    import messages
    execute("UPDATE jobs SET status = ?, end_at = ? WHERE id = ?", (messages.STATUS_CANCELLED, utc_now().isoformat(), job_id))

def get_job(job_id: int):
    return fetch_one("SELECT * FROM jobs WHERE id = ?", (job_id,))

def cancel_invalid_jobs():
    import messages
    now = utc_now()
    
    # 1. Cancel pending jobs if their task is inactive
    invalid = fetch_all("SELECT j.id FROM jobs j JOIN task t ON j.task_id = t.id WHERE j.status = ? AND t.active = 0", (messages.STATUS_PENDING,))
    for j in invalid:
        cancel_job(j['id'])
    
    # 2. Cancel pending jobs if task was updated (upd = 1)
    upd_tasks = fetch_all("SELECT id FROM task WHERE upd = 1")
    for t in upd_tasks:
        execute("UPDATE jobs SET status = ?, end_at = ? WHERE task_id = ? AND status = ?", 
                (messages.STATUS_CANCELLED, now.isoformat(), t['id'], messages.STATUS_PENDING))
        execute("UPDATE task SET upd = 0 WHERE id = ?", (t['id'],))

    # 3. Cancel processing jobs older than 24 hours (TZ requirement)
    day_ago = now - datetime.timedelta(days=1)
    # Since we store as ISO string, we can compare if the DB supports it, or fetch and filter.
    # SQLite can compare ISO strings lexically.
    execute("UPDATE jobs SET status = ?, end_at = ? WHERE status = ? AND start_at < ?",
            (messages.STATUS_CANCELLED, now.isoformat(), messages.STATUS_PROCESSING, day_ago.isoformat()))

def schedule_cron_jobs():
    from croniter import croniter
    active_cron_tasks = fetch_all("SELECT * FROM task WHERE active = 1 AND cron IS NOT NULL AND cron != ''")
    for t in active_cron_tasks:
        # Check if there is already a pending or processing job for this task
        import messages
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
            except Exception:
                pass # Already logged or will be validated
