# validators.py
import re
import os
from croniter import croniter
import messages

def validate_target(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    
    b_copy = data.get("backend_copy")
    b_conn = data.get("backend_connect")
    
    if not b_copy:
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_copy"))
    if not b_conn:
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_connect"))
        
    # TZ allowed combinations (line 245)
    allowed = {
        "tar": ["local-linux-cp", "local-linux-rsync", "ssh-linux-scp", "ssh-linux-sftp", "ssh-linux-rsync"],
        "robocopy-tar": ["local-windows"]
    }
    port = data.get("port")
    if port is not None and port != "":
        try:
            p = int(port)
            if p < 1 or p > 65535:
                errors.append(messages.ERR_INVALID_PORT.format(port))
        except ValueError:
            errors.append(messages.ERR_INVALID_PORT.format(port))
            
    # Check backend combinations
    bc = data.get("backend_copy")
    bcon = data.get("backend_connect")
    if bc == "tar":
        valid_bcon = ('local-linux-cp', 'local-linux-rsync', 'ssh-linux-scp', 'ssh-linux-sftp', 'ssh-linux-rsync')
        if bcon not in valid_bcon:
            errors.append(f"Для бекенда tar допустимы только: {', '.join(valid_bcon)}")
    elif bc == "robocopy-tar":
        if bcon != "local-windows":
            errors.append("Для бекенда robocopy-tar допустимо только local-windows")
            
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
        if len(cron.strip().split()) != 5:
            errors.append("Cron должен содержать ровно 5 полей.")
        try:
            croniter(cron)
        except Exception:
            errors.append(messages.ERR_INVALID_CRON.format(cron))
            
    # Check encryption (Point 7)
    if data.get("encrypt"):
        gpg_key = data.get("gpg_key")
        if not gpg_key:
            errors.append("GPG-ключ обязателен при включенном шифровании.")
        elif not os.path.exists(gpg_key):
            errors.append(f"GPG-ключ не найден по пути: {gpg_key}")
            
    # Check robocopy constraint (TZ line 249)
    # We need target info here. If it's robocopy-tar, include/exclude must have only one item.
    import db
    target = db.fetch_one("SELECT backend_copy, backend_connect FROM target WHERE id = ?", (data.get("target_id"),))
    if target:
        if target["backend_copy"] == "robocopy-tar":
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
                
        if target["backend_connect"] == "local-windows" and data.get("incremental"):
            errors.append("Инкрементное резервное копирование (incremental) не работает с local-windows.")
            
    if data.get("encrypt"):
        gpg = data.get("gpg_key")
        if not gpg or not str(gpg).strip():
            errors.append("Если включено шифрование, необходимо указать GPG-ключ.")

    return errors

def validate_ssh_key(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    path = data.get("path")
    if not path:
        errors.append(messages.ERR_FIELD_REQUIRED.format("path"))
    elif not os.path.exists(path):
        errors.append(f"Файл ключа не найден: {path}")
    return errors

def validate_script(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    path = data.get("path")
    if not path:
        errors.append(messages.ERR_FIELD_REQUIRED.format("path"))
    elif not os.path.exists(path):
        errors.append(f"Файл скрипта не найден: {path}")
    return errors

def validate_cron(cron_str: str) -> bool:
    if not cron_str:
        return True
    parts = cron_str.split()
    if len(parts) != 5:
        return False
    try:
        croniter(cron_str)
        return True
    except Exception:
        return False
