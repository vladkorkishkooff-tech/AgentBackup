# validators.py
import os
from typing import Optional
from croniter import croniter
import messages

def _is_bool_like(value) -> bool:
    return isinstance(value, bool) or value in (0, 1)

def validate_target(data: dict):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    if "active" not in data or data.get("active") is None or not _is_bool_like(data.get("active")):
        errors.append("Поле 'active' должно быть заполнено как Да/Нет.")
    
    b_copy = data.get("backend_copy")
    b_conn = data.get("backend_connect")
    
    if not b_copy:
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_copy"))
    elif b_copy not in ("tar", "robocopy-tar"):
        errors.append("Недопустимый backend_copy.")
    if not b_conn:
        errors.append(messages.ERR_FIELD_REQUIRED.format("backend_connect"))
    elif b_conn not in ("local-windows", "local-linux-cp", "local-linux-rsync", "ssh-linux-scp", "ssh-linux-sftp", "ssh-linux-rsync"):
        errors.append("Недопустимый backend_connect.")
        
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

    if bcon and not bcon.startswith("local-"):
        if not data.get("host"):
            errors.append(messages.ERR_FIELD_REQUIRED.format("host"))
        if not data.get("user"):
            errors.append(messages.ERR_FIELD_REQUIRED.format("user"))
        if not data.get("port"):
            errors.append(messages.ERR_FIELD_REQUIRED.format("port"))
            
    return errors

def validate_task(data: dict, target_row: Optional[dict] = None):
    errors = []
    if not data.get("name"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("name"))
    else:
        name = str(data.get("name"))
        invalid_filename_chars = set('<>:"/\\|?*')
        if name != name.strip() or any(ch in invalid_filename_chars or ord(ch) < 32 for ch in name):
            errors.append("Имя конфигурации должно быть безопасным именем файла без служебных символов.")
    if not data.get("target_id"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("target_id"))
    if not data.get("include"):
        errors.append(messages.ERR_FIELD_REQUIRED.format("include"))
    for field in ("active", "incremental", "encrypt", "split"):
        if field not in data or data.get(field) is None or not _is_bool_like(data.get(field)):
            errors.append(f"Поле '{field}' должно быть заполнено как Да/Нет.")

    cron = data.get("cron")
    if cron:
        if len(cron.strip().split()) != 5:
            errors.append("Cron должен содержать ровно 5 полей.")
        try:
            croniter(cron)
        except Exception:
            errors.append(messages.ERR_INVALID_CRON.format(cron))

    if data.get("encrypt"):
        gpg_key = data.get("gpg_key")
        if not gpg_key:
            errors.append("GPG-ключ обязателен при включенном шифровании.")
        elif not os.path.exists(gpg_key):
            errors.append(f"GPG-ключ не найден по пути: {gpg_key}")

    target = target_row
    if target:
        if target["backend_copy"] == "robocopy-tar":
            inc = data.get("include") or ""
            exc = data.get("exclude") or ""
            if ";" in inc:
                errors.append("Для robocopy-tar в include допускается только один путь.")

            if ";" in exc:
                errors.append("Для robocopy-tar в exclude допускается только один путь.")

        if target["backend_connect"] == "local-windows" and data.get("incremental"):
            errors.append("Инкрементное резервное копирование (incremental) не работает с local-windows.")

    if data.get("incremental"):
        try:
            inc_count = int(data.get("inc_count"))
            if inc_count <= 0:
                errors.append("Количество инкрементов должно быть положительным числом.")
        except (TypeError, ValueError):
            errors.append("Количество инкрементов обязательно при включенном incremental.")

    if data.get("split"):
        try:
            split_size = int(data.get("split_size_mb10"))
            if split_size <= 0:
                errors.append("Размер части split должен быть положительным числом.")
        except (TypeError, ValueError):
            errors.append("Размер архива обязателен при включенном split.")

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
