# validators.py
import re
from croniter import croniter
import messages

def validate_target(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    if not data.get("backend_copy"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_copy"))
    if not data.get("backend_connect"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_connect"))
        
    port = data.get("port")
    if port is not None:
        try:
            p = int(port)
            if p < 1 or p > 65535:
                errors.append(messages.ERR_INVALID_PORT.format(port))
        except ValueError:
            errors.append(messages.ERR_INVALID_PORT.format(port))
            
    return errors

def validate_task(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    if not data.get("target_id"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("target_id"))
    if not data.get("include"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("include"))
        
    cron = data.get("cron")
    if cron:
        try:
            croniter(cron)
        except Exception:
            errors.append(messages.ERR_INVALID_CRON.format(cron))
            
    # Check robocopy constraint (TZ line 249)
    # We need target info here. If it's robocopy-tar, include/exclude must have only one item.
    import db
    target = db.fetch_one("SELECT backend_copy FROM target WHERE id = ?", (data.get("target_id"),))
    if target and target["backend_copy"] == "robocopy-tar":
        inc = data.get("include") or ""
        exc = data.get("exclude") or ""
        if ";" in inc:
            errors.append("Для robocopy-tar в include допускается только один путь.")
        elif " " in inc or not re.match(r'^[a-zA-Z0-9_\\\-.:]+$', inc):
            errors.append("Для robocopy-tar путь в include не должен содержать пробелов и спецсимволов.")
            
        if ";" in exc:
            errors.append("Для robocopy-tar в exclude допускается только один путь.")
        elif exc and (" " in exc or not re.match(r'^[a-zA-Z0-9_\\\-.:]+$', exc)):
            errors.append("Для robocopy-tar путь в exclude не должен содержать пробелов и спецсимволов.")

    return errors

def validate_ssh_key(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    if not data.get("path"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("path"))
    return errors

def validate_script(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    if not data.get("path"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("path"))
    return errors

def validate_cron(cron_str: str) -> bool:
    if not cron_str:
        return True
    try:
        croniter(cron_str)
        return True
    except Exception:
        return False
