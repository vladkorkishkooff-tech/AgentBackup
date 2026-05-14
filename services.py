import datetime
import zoneinfo
import os
import shutil
import logging
import re
from pathlib import Path
from typing import Optional
from db import fetch_all, fetch_one, execute, execute_rowcount
from config import TZ, DEFAULT_BACKUP_DIR, BASE_DIR
import validators
import messages

TARGET_FIELDS = {
    "name", "description", "host", "user", "port", "ssh_key_id", "active",
    "backend_copy", "backend_connect", "ssh_opts", "rsync_opts", "sftp_opts",
    "scp_opts", "cp_opts", "robocopy_opts",
}
TASK_FIELDS = {
    "name", "description", "target_id", "active", "pre_script_id",
    "post_script_id", "cron", "include", "exclude", "incremental",
    "inc_count", "encrypt", "gpg_key", "backup_dir", "split",
    "split_size_mb10",
}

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
        fixed = _fixed_offset_tz(TZ)
        if fixed is not None:
            return fixed
        return datetime.timezone.utc

def _fixed_offset_tz(tz_name: str):
    known_offsets = {
        "Europe/Moscow": 3,
    }
    if tz_name in known_offsets:
        return datetime.timezone(datetime.timedelta(hours=known_offsets[tz_name]), tz_name)
    match = re.fullmatch(r"UTC([+-])(\d{1,2})(?::?(\d{2}))?", tz_name or "")
    if not match:
        return None
    sign, hours, minutes = match.groups()
    delta = datetime.timedelta(hours=int(hours), minutes=int(minutes or 0))
    if sign == "-":
        delta = -delta
    return datetime.timezone(delta, tz_name)

def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)

def local_now():
    return datetime.datetime.now(get_local_tz())

def to_utc(dt: datetime.datetime):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=get_local_tz())
    return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)

def db_time(dt: Optional[datetime.datetime] = None) -> str:
    if dt is None:
        return utc_now().isoformat()
    if dt.tzinfo is None:
        return to_utc(dt).isoformat()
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
    errors = validators.validate_ssh_key({"name": name, "path": path})
    if errors:
        raise ValueError("; ".join(errors))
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
    errors = validators.validate_script({"name": name, "path": path})
    if errors:
        raise ValueError("; ".join(errors))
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

def _reject_unknown_fields(data: dict, allowed_fields: set, entity_name: str):
    unknown = sorted(set(data) - allowed_fields - {"id", "upd"})
    if unknown:
        raise ValueError(f"Недопустимые поля для {entity_name}: {', '.join(unknown)}")

def _clean_payload(data: dict, allowed_fields: set, entity_name: str, expected_id=None) -> dict:
    _reject_unknown_fields(data, allowed_fields, entity_name)
    cleaned = {k: v for k, v in data.items() if k in allowed_fields}
    if "id" in data:
        if expected_id is None:
            raise ValueError("Нельзя задавать id записи вручную.")
        try:
            same_id = int(data["id"]) == int(expected_id)
        except (TypeError, ValueError):
            same_id = False
        if not same_id:
            raise ValueError("Нельзя изменять id записи.")
    return cleaned

def _normalize_target_payload(data: dict) -> dict:
    normalized = dict(data)
    if str(normalized.get("backend_connect") or "").startswith("local-"):
        normalized["host"] = None
        normalized["user"] = None
        normalized["port"] = None
        normalized["ssh_key_id"] = None
    return normalized

def create_target(data: dict):
    data = _normalize_target_payload(_clean_payload(data, TARGET_FIELDS, "хоста"))
    errors = validators.validate_target(data)
    if data.get("ssh_key_id") and not get_ssh_key(int(data["ssh_key_id"])):
        errors.append("SSH-ключ не найден.")
    if errors:
        raise ValueError("; ".join(errors))
    cols = list(data.keys())
    vals = tuple(data.values())
    placeholders = ",".join(["?"] * len(cols))
    row_id = execute(f"INSERT INTO target ({','.join(cols)}) VALUES ({placeholders})", vals)
    _get_logger().info("Добавлен хост: id=%s name=%s", row_id, data.get("name"))
    return row_id

def update_target(target_id: int, data: dict):
    if not data:
        return
    current = get_target(target_id)
    if not current:
        raise ValueError("Хост не найден.")
    data = _clean_payload(data, TARGET_FIELDS, "хоста", expected_id=target_id)
    merged = dict(current)
    merged.update(data)
    merged = _normalize_target_payload(merged)
    errors = validators.validate_target(merged)
    if merged.get("ssh_key_id") and not get_ssh_key(int(merged["ssh_key_id"])):
        errors.append("SSH-ключ не найден.")
    if errors:
        raise ValueError("; ".join(errors))
    data = {key: merged.get(key) for key in TARGET_FIELDS if key in data or key in ("host", "user", "port", "ssh_key_id")}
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
    data = _clean_payload(data, TASK_FIELDS, "конфигурации")
    target = get_target(data.get("target_id")) if data.get("target_id") else None
    errors = validators.validate_task(data, target)
    if data.get("target_id") and not target:
        errors.append("Хост для конфигурации не найден.")
    for field_name, label in (("pre_script_id", "Пре-скрипт"), ("post_script_id", "Пост-скрипт")):
        if data.get(field_name) and not get_script(int(data[field_name])):
            errors.append(f"{label} не найден.")
    if errors:
        raise ValueError("; ".join(errors))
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
    current = get_task(task_id)
    if not current:
        raise ValueError("Конфигурация не найдена.")
    data = _clean_payload(data, TASK_FIELDS, "конфигурации", expected_id=task_id)
    merged = dict(current)
    merged.update(data)
    target = get_target(merged.get("target_id")) if merged.get("target_id") else None
    errors = validators.validate_task(merged, target)
    if merged.get("target_id") and not target:
        errors.append("Хост для конфигурации не найден.")
    for field_name, label in (("pre_script_id", "Пре-скрипт"), ("post_script_id", "Пост-скрипт")):
        if merged.get(field_name) and not get_script(int(merged[field_name])):
            errors.append(f"{label} не найден.")
    if errors:
        raise ValueError("; ".join(errors))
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
    
    # ТЗ: Показать задания только которые удовлетворяют условию: 
    # end_at не старше 60 минут ИЛИ статус pending ИЛИ статус processing
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=60)
    rows = fetch_all("""
    SELECT j.*, COALESCE(t.name, '<нет конфигурации>') as task_name
    FROM jobs j LEFT JOIN task t ON j.task_id = t.id
    ORDER BY j.id DESC
    """)
    filtered = []
    for row in rows:
        status = row["status"]
        if status in (messages.STATUS_PENDING, messages.STATUS_PROCESSING):
            filtered.append(row)
            continue
            
        # Для завершенных проверяем время окончания
        if row["end_at"]:
            end_at = parse_db_time_utc(row["end_at"])
            if end_at and end_at > cutoff:
                filtered.append(row)
    return filtered

def create_job(task_id: int, start_at_dt=None):
    t = fetch_one("SELECT id, active FROM task WHERE id = ?", (task_id,))
    if not t:
        raise ValueError("Конфигурация не найдена.")
    if not t["active"]:
        raise ValueError("Нельзя создать задание: конфигурация не активна.")
    start_at = utc_now().isoformat() if start_at_dt is None else db_time(start_at_dt)
    row_id = execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, start_at, messages.STATUS_PENDING))
    _get_logger().info("Создано задание: id=%s task_id=%s start_at=%s", row_id, task_id, start_at)
    return row_id

def create_cron_job_if_absent(task_id: int, start_at_dt) -> bool:
    start_at = db_time(start_at_dt)
    inserted = execute_rowcount(
        """
        INSERT INTO jobs (task_id, start_at, status)
        SELECT ?, ?, ?
        WHERE NOT EXISTS (
            SELECT 1 FROM jobs
            WHERE task_id = ? AND status IN (?, ?)
        )
        """,
        (
            task_id,
            start_at,
            messages.STATUS_PENDING,
            task_id,
            messages.STATUS_PENDING,
            messages.STATUS_PROCESSING,
        ),
    )
    if inserted:
        _get_logger().info("Создано cron-задание: task_id=%s start_at=%s", task_id, start_at)
    return inserted == 1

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

def resolve_backup_dir(path: str) -> str:
    raw_path = (path or "").strip() or DEFAULT_BACKUP_DIR
    if os.path.isabs(raw_path):
        return raw_path
    return str(BASE_DIR / raw_path)

def schedule_cron_jobs():
    from croniter import croniter
    logger = _get_logger()
    active_cron_tasks = fetch_all("SELECT * FROM task WHERE active = 1 AND cron IS NOT NULL AND cron != ''")
    for t in active_cron_tasks:
        local_dt = local_now()
        try:
            cron = croniter(t["cron"], local_dt)
            next_run_local = cron.get_next(datetime.datetime)
            next_run_utc = to_utc(next_run_local)
            if create_cron_job_if_absent(t["id"], next_run_utc.replace(tzinfo=datetime.timezone.utc)):
                logger.info(messages.MSG_CRON_SCHEDULED.format(t["id"], next_run_utc.isoformat()))
        except Exception as exc:
            logger.error(messages.MSG_CRON_FAILED.format(t["id"], t["cron"]), exc_info=True)


def run_job_backup(job: dict):
    """Полный цикл выполнения задания: загрузка из БД, runner, success/failed. SQL только здесь."""
    import subprocess
    import traceback

    import runner as runner_mod

    job_id = job["id"]
    logger = _get_logger()
    claimed = execute_rowcount(
        "UPDATE jobs SET status = ? WHERE id = ? AND status = ?",
        (messages.STATUS_PROCESSING, job_id, messages.STATUS_PENDING),
    )
    if claimed != 1:
        logger.info("Задание %s пропущено: оно уже не находится в статусе pending.", job_id)
        return
    logger.info(messages.MSG_JOB_START.format(job_id))

    try:
        task_row = fetch_one("SELECT * FROM task WHERE id = ?", (job["task_id"],))
        if not task_row:
            raise ValueError(f"Task {job['task_id']} not found")
        task = dict(task_row)

        target_row = fetch_one("SELECT * FROM target WHERE id = ?", (task["target_id"],))
        if not target_row:
            raise ValueError(f"Target {task['target_id']} not found")
        target = dict(target_row)

        if target["ssh_key_id"]:
            ssh_k = fetch_one("SELECT path FROM ssh_key WHERE id = ?", (target["ssh_key_id"],))
            target["ssh_key_path"] = ssh_k["path"] if ssh_k else ""
        else:
            target["ssh_key_path"] = ""

        validation_errors = validators.validate_target(target)
        validation_errors.extend(validators.validate_task(task, target))
        if target.get("ssh_key_id") and not target.get("ssh_key_path"):
            validation_errors.append("SSH-ключ не найден.")
        if validation_errors:
            raise ValueError("; ".join(validation_errors))

        pre_script = None
        post_script = None
        if task["pre_script_id"]:
            s = fetch_one("SELECT path, name FROM script WHERE id = ?", (task["pre_script_id"],))
            if not s or not os.path.exists(s["path"]):
                missing_path = s["path"] if s else "<нет записи>"
                raise FileNotFoundError(messages.MSG_SCRIPT_NOT_FOUND.format(task["pre_script_id"], missing_path))
            pre_script = {"name": s["name"], "path": s["path"]}
        if task["post_script_id"]:
            s = fetch_one("SELECT path, name FROM script WHERE id = ?", (task["post_script_id"],))
            if not s or not os.path.exists(s["path"]):
                missing_path = s["path"] if s else "<нет записи>"
                raise FileNotFoundError(messages.MSG_SCRIPT_NOT_FOUND.format(task["post_script_id"], missing_path))
            post_script = {"name": s["name"], "path": s["path"]}

        gpg_pubkey_path = (task.get("gpg_key") or "").strip()
        if task.get("encrypt"):
            if not gpg_pubkey_path or not os.path.exists(gpg_pubkey_path):
                raise FileNotFoundError(
                    f"Шифрование включено, но GPG-ключ не найден или путь пуст: {gpg_pubkey_path!r}"
                )

        effective_backup_dir = resolve_backup_dir(task.get("backup_dir"))

        local_file = runner_mod.run_backup_job(
            task=task,
            target=target,
            pre_script=pre_script,
            post_script=post_script,
            gpg_pubkey_path=gpg_pubkey_path,
            backup_dir=effective_backup_dir,
        )

        logger.info(messages.MSG_JOB_SUCCESS.format(job_id, local_file))
        execute(
            "UPDATE jobs SET status = ?, end_at = ? WHERE id = ?",
            (messages.STATUS_SUCCESS, utc_now().isoformat(), job_id),
        )
    except Exception as e:
        error_msg = str(e)
        if isinstance(e, subprocess.CalledProcessError):
            stderr = (e.stderr or "").strip()
            if "Permissions" in stderr and "too open" in stderr:
                error_msg += (
                    "\nВНИМАНИЕ: Ошибка прав доступа к SSH-ключу! "
                    "Убедитесь, что права на ключ установлены как 0600.\nДетали: "
                    + stderr
                )
            elif stderr:
                error_msg += f"\nДетали ошибки: {stderr}"
        logger.error(messages.MSG_JOB_FAILED.format(job_id, error_msg))
        logger.debug(traceback.format_exc())
        execute(
            "UPDATE jobs SET status = ?, end_at = ? WHERE id = ?",
            (messages.STATUS_FAILED, utc_now().isoformat(), job_id),
        )
