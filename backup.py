import sys
import os
import db
import services
import validators
import messages
from messages import MESSAGES
from config import DEFAULT_BACKUP_DIR, setup_logging
import datetime

logger = setup_logging("backup", "interface.log")

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def wait_enter():
    input(MESSAGES["press_enter"])

def print_hint(text):
    print(f"{MESSAGES['hint_prefix']}{text}")

def print_table(headers, rows):
    if not rows:
        print("Нет данных.")
        return
    
    col_widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, val in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(val) if val is not None else ""))
            
    format_row = " | ".join(["{:<" + str(w) + "}" for w in col_widths])
    print("-" * (sum(col_widths) + 3 * len(headers)))
    print(format_row.format(*headers))
    print("-" * (sum(col_widths) + 3 * len(headers)))
    for row in rows:
        formatted_row = [str(val) if val is not None else "" for val in row]
        print(format_row.format(*formatted_row))
    print("-" * (sum(col_widths) + 3 * len(headers)))

def main_menu():
    while True:
        clear_screen()
        print(MESSAGES["welcome"])
        print(MESSAGES["menu_prompt"])
        print(MESSAGES["menu_hosts"])
        print(MESSAGES["menu_configs"])
        print(MESSAGES["menu_jobs"])
        print(MESSAGES["menu_scripts"])
        print(MESSAGES["menu_keys"])
        print(MESSAGES["menu_copies"])
        print(MESSAGES["menu_help"])
        print(MESSAGES["menu_exit"])
        
        choice = input("> ").strip()
        
        if choice == "1":
            hosts_menu()
        elif choice == "2":
            tasks_menu()
        elif choice == "3":
            jobs_menu()
        elif choice == "4":
            scripts_menu()
        elif choice == "5":
            keys_menu()
        elif choice == "6":
            copies_menu()
        elif choice == "7":
            help_menu()
        elif choice == "0":
            break
        else:
            print(MESSAGES["invalid_choice"])
            wait_enter()

# --- Раздел: Ключи SSH ---
def keys_menu():
    while True:
        clear_screen()
        print("=== Ключи SSH ===")
        keys = services.list_ssh_keys()
        headers = ["id", "Имя", "Описание", "Путь"]
        rows = [[k["id"], k["name"], k["description"], k["path"]] for k in keys]
        print_table(headers, rows)
        
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print("3. Добавить ключ")
        print("4. Удалить ключ")
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            name = input("Имя ключа (уникальное): ").strip()
            desc = input("Описание: ").strip()
            path = input("Путь к ключу: ").strip()
            data_val = {"name": name, "path": path}
            errors = validators.validate_ssh_key(data_val)
            if not os.path.exists(path):
                errors.append(f"Файл ключа не найден по указанному пути: {path}")
            if errors:
                for e in errors: print(f"Ошибка: {e}")
                wait_enter()
                continue
            
            print_hint(MESSAGES["ssh_key_permissions_hint"])
            try:
                key_id = services.create_ssh_key(name, desc, path)
                logger.info("Через интерфейс добавлен SSH-ключ: id=%s name=%s", key_id, name)
                print("Ключ добавлен.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()
        elif choice == "4":
            try:
                key_id = int(input("Введите id ключа для удаления: ").strip())
                services.delete_ssh_key(key_id)
                logger.info("Через интерфейс удален SSH-ключ: id=%s", key_id)
                print("Ключ удален.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()

# --- Раздел: Скрипты ---
def scripts_menu():
    while True:
        clear_screen()
        print("=== Скрипты ===")
        scripts = services.list_scripts()
        headers = ["id", "Имя", "Описание", "Путь"]
        rows = [[s["id"], s["name"], s["description"], s["path"]] for s in scripts]
        print_table(headers, rows)
        
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print("3. Добавить скрипт")
        print("4. Удалить скрипт")
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            name = input("Имя скрипта (уникальное): ").strip()
            desc = input("Описание: ").strip()
            path = input("Путь к скрипту: ").strip()
            data_val = {"name": name, "path": path}
            errors = validators.validate_script(data_val)
            if not os.path.exists(path):
                errors.append(f"Скрипт не найден по указанному пути: {path}")
            if errors:
                for e in errors: print(f"Ошибка: {e}")
                wait_enter()
                continue
                
            try:
                script_id = services.create_script(name, desc, path)
                logger.info("Через интерфейс добавлен скрипт: id=%s name=%s", script_id, name)
                print("Скрипт добавлен.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()
        elif choice == "4":
            print("Удаление скрипта только удалит запись из базы данных, сам файл затронут не будет.")
            try:
                script_id = int(input("Введите id скрипта для удаления: ").strip())
                services.delete_script(script_id)
                logger.info("Через интерфейс удален скрипт: id=%s", script_id)
                print("Скрипт удален.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()

# --- Раздел: Хосты ---
def hosts_menu():
    while True:
        clear_screen()
        print("=== Хосты ===")
        targets = services.list_targets()
        headers = ["id", "Имя", "Описание", "Хост", "Юзер", "Порт", "SSH-ключ", "Активно", "Бекенд_коп", "Бекенд_подкл", "SSH опции", "rsync опции", "SFTP опции", "SCP опции", "cp опции", "robocopy опции", "Конфигураций"]
        rows = []
        for t in targets:
            key_name = ""
            if t["ssh_key_id"]:
                k = services.get_ssh_key(t["ssh_key_id"])
                if k:
                    key_name = k["name"]
            rows.append([t["id"], t["name"], t["description"], t["host"], t["user"], t["port"], key_name, 
                         "Да" if t["active"] else "Нет", t["backend_copy"], t["backend_connect"], 
                         t["ssh_opts"], t["rsync_opts"], t["sftp_opts"], t["scp_opts"], t["cp_opts"], t["robocopy_opts"], t["config_count"]])
        print_table(headers, rows)
        
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print("3. Добавить хост")
        print("4. Редактировать хост")
        print("5. Удалить хост")
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            add_host()
        elif choice == "4":
            edit_host()
        elif choice == "5":
            try:
                t_id = int(input("Введите id хоста для удаления: ").strip())
                services.delete_target(t_id)
                logger.info("Через интерфейс удален хост: id=%s", t_id)
                print("Хост удален.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()

def fill_backend_options(data):
    for key in ("ssh_opts", "rsync_opts", "sftp_opts", "scp_opts", "cp_opts", "robocopy_opts"):
        data[key] = ""

    backend_connect = data["backend_connect"]
    if backend_connect.startswith("ssh-linux-"):
        data["ssh_opts"] = input("Доп. опции SSH: ").strip()

    if backend_connect in ("local-linux-rsync", "ssh-linux-rsync"):
        data["rsync_opts"] = input("Доп. опции rsync: ").strip()
    elif backend_connect == "ssh-linux-sftp":
        data["sftp_opts"] = input("Доп. опции sftp: ").strip()
    elif backend_connect == "ssh-linux-scp":
        data["scp_opts"] = input("Доп. опции scp: ").strip()
    elif backend_connect == "local-linux-cp":
        data["cp_opts"] = input("Доп. опции cp: ").strip()

    if data["backend_copy"] == "robocopy-tar":
        data["robocopy_opts"] = input("Доп. опции robocopy: ").strip()

def add_host():
    print("--- Добавление хоста ---")
    data = {}
    data["name"] = input("Имя (уникальное): ").strip()
    data["description"] = input("Описание: ").strip()
    
    print("Бекенды копирования: tar, robocopy-tar (только для Windows)")
    print_hint(MESSAGES["backend_copy_hint"])
    data["backend_copy"] = input("Бекенд копирования [tar]: ").strip() or "tar"
    
    print("Бекенды подключения: local-windows, local-linux-cp, local-linux-rsync, ssh-linux-scp, ssh-linux-sftp, ssh-linux-rsync")
    print_hint(MESSAGES["backend_connect_hint"])
    data["backend_connect"] = input("Бекенд подключения [ssh-linux-scp]: ").strip() or "ssh-linux-scp"
    
    if data["backend_connect"].startswith("local-"):
        data["host"] = None
        data["user"] = None
        data["port"] = None
        data["ssh_key_id"] = None
    else:
        data["host"] = input("Хост (ip или домен): ").strip()
        data["user"] = input("Пользователь: ").strip()
        port_str = input("Порт [22]: ").strip() or "22"
        data["port"] = int(port_str) if port_str.isdigit() else 22
        
        keys = services.list_ssh_keys()
        if keys:
            print("Доступные SSH ключи:")
            for k in keys:
                print(f"{k['id']}: {k['name']}")
            key_id_str = input("ID ключа (оставьте пустым если не нужен): ").strip()
            data["ssh_key_id"] = int(key_id_str) if key_id_str.isdigit() else None
        else:
            print("Нет доступных SSH ключей. Добавьте их в разделе 'Ключи SSH'.")
            data["ssh_key_id"] = None
            
    active_str = input("Активно? [Y/n]: ").strip().lower()
    data["active"] = active_str not in ('n', 'no', 'нет')
    
    fill_backend_options(data)
    
    print("\nПодтверждение данных:")
    for k, v in data.items():
        print(f"{k}: {v}")
        
    errors = validators.validate_target(data)
    if errors:
        for e in errors: print(f"Ошибка валидации: {e}")
        wait_enter()
        return
    
    confirm = input("Сохранить? [Y/n]: ").strip().lower()
    if confirm not in ('n', 'no', 'нет'):
        try:
            target_id = services.create_target(data)
            logger.info("Через интерфейс добавлен хост: id=%s name=%s", target_id, data["name"])
            print("Хост успешно добавлен.")
        except Exception as e:
            print(f"Ошибка сохранения: {e}")
    else:
        print("Отмена.")
    wait_enter()

def edit_host():
    print("--- Редактирование хоста ---")
    h_id_str = input("Введите ID хоста для редактирования: ").strip()
    if not h_id_str.isdigit():
        return
    h_id = int(h_id_str)
    target = services.get_target(h_id)
    if not target:
        print("Хост не найден.")
        wait_enter()
        return
    
    data = dict(target)
    while True:
        clear_screen()
        
        b_conn = data.get("backend_connect", "")
        b_copy = data.get("backend_copy", "")
        
        fields = [
            ("name", "Имя"), ("description", "Описание"), ("backend_copy", "Бекенд копирования"),
            ("backend_connect", "Бекенд подключения")
        ]
        
        if not b_conn.startswith("local-"):
            fields.extend([
                ("host", "Хост"), ("user", "Юзер"), ("port", "Порт"), ("ssh_key_id", "SSH-ключ (ID)")
            ])
            
        fields.append(("active", "Активно (1/0)"))
        
        if b_conn.startswith("ssh-linux-"):
            fields.append(("ssh_opts", "SSH опции"))
            
        if b_conn in ("local-linux-rsync", "ssh-linux-rsync"):
            fields.append(("rsync_opts", "rsync опции"))
        elif b_conn == "ssh-linux-sftp":
            fields.append(("sftp_opts", "SFTP опции"))
        elif b_conn == "ssh-linux-scp":
            fields.append(("scp_opts", "SCP опции"))
        elif b_conn == "local-linux-cp":
            fields.append(("cp_opts", "cp опции"))
            
        if b_copy == "robocopy-tar":
            fields.append(("robocopy_opts", "robocopy опции"))

        print(f"=== Редактирование: {data['name']} ===")
        for i, (key, label) in enumerate(fields, 1):
            val = data.get(key)
            if key == "ssh_key_id" and val:
                k = services.get_ssh_key(val)
                val_disp = f"{val} ({k['name'] if k else '?'})"
            else:
                val_disp = val
            print(f"{i}. {label}: {val_disp}")
        
        print("\nS. Сохранить")
        print("Q. Выйти без сохранения")
        
        choice = input("\nВыберите поле для редактирования: ").strip().upper()
        if choice == "S":
            errors = validators.validate_target(data)
            if errors:
                for e in errors: print(f"Ошибка валидации: {e}")
                wait_enter()
                continue
                
            try:
                services.update_target(h_id, data)
                logger.info("Через интерфейс обновлен хост: id=%s", h_id)
                print("Изменения сохранены.")
            except Exception as e:
                print(f"Ошибка сохранения: {e}")
            wait_enter()
            break
        elif choice == "Q":
            break
        elif choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(fields):
                key, label = fields[idx]
                new_val = input(f"Новое значение для {label}: ").strip()
                if key in ("port", "ssh_key_id", "active"):
                    data[key] = int(new_val) if new_val.isdigit() else None
                else:
                    data[key] = new_val
                    
                # Clear irrelevant fields if backend changes
                if key in ("backend_connect", "backend_copy"):
                    b_conn = data.get("backend_connect", "")
                    b_copy = data.get("backend_copy", "")
                    if b_conn.startswith("local-"):
                        data["host"] = None
                        data["user"] = None
                        data["port"] = None
                        data["ssh_key_id"] = None
                    if not b_conn.startswith("ssh-linux-"):
                        data["ssh_opts"] = ""
                    if b_conn not in ("local-linux-rsync", "ssh-linux-rsync"):
                        data["rsync_opts"] = ""
                    if b_conn != "ssh-linux-sftp":
                        data["sftp_opts"] = ""
                    if b_conn != "ssh-linux-scp":
                        data["scp_opts"] = ""
                    if b_conn != "local-linux-cp":
                        data["cp_opts"] = ""
                    if b_copy != "robocopy-tar":
                        data["robocopy_opts"] = ""

# --- Раздел: Конфигурации задач ---
def tasks_menu():
    while True:
        clear_screen()
        print("=== Конфигурации задач ===")
        tasks = services.list_tasks()
        headers = ["id", "Имя", "Описание", "Объект", "Активно", "Пре-скрипт", "Пост-скрипт", "cron", "include", "exclude", "Инкремент", "Количество инкрементов", "Шифровать", "GPG-ключ", "Директория для бекапа", "Разделять", "Размер архива, МБ"]
        rows = []
        for t in tasks:
            tgt = services.get_target(t["target_id"])
            tgt_name = tgt["name"] if tgt else t["target_id"]
            
            pre_name = ""
            if t["pre_script_id"]:
                scr = services.get_script(t["pre_script_id"])
                pre_name = scr["name"] if scr else ""
                
            post_name = ""
            if t["post_script_id"]:
                scr = services.get_script(t["post_script_id"])
                post_name = scr["name"] if scr else ""
                
            rows.append([
                t["id"], t["name"], t["description"], tgt_name, "Да" if t["active"] else "Нет",
                pre_name, post_name, t["cron"] or "", t["include"], t["exclude"],
                "Да" if t["incremental"] else "Нет", t["inc_count"],
                "Да" if t["encrypt"] else "Нет", t["gpg_key"], t["backup_dir"],
                "Да" if t["split"] else "Нет", t["split_size_mb10"] or ""
            ])
        print_table(headers, rows)
        
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print("3. Добавить конфигурацию")
        print("4. Редактировать конфигурацию")
        print("5. Удалить конфигурацию")
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            add_task()
        elif choice == "4":
            edit_task()
        elif choice == "5":
            try:
                t_id = int(input("Введите id задачи для удаления: ").strip())
                services.delete_task(t_id)
                logger.info("Через интерфейс удалена конфигурация: id=%s", t_id)
                print("Конфигурация удалена.")
            except Exception as e:
                print(f"Ошибка: {e}")
            wait_enter()

def add_task():
    print("--- Добавление конфигурации ---")
    data = {}
    data["name"] = input("Имя (уникальное): ").strip()
    data["description"] = input("Описание: ").strip()
    
    targets = services.list_targets()
    if not targets:
        print("Нет доступных хостов. Добавьте хост сначала.")
        wait_enter()
        return
    
    print("Доступные хосты:")
    for t in targets:
        print(f"{t['id']}: {t['name']}")
    while True:
        target_str = input("ID хоста: ").strip()
        if target_str.isdigit():
            data["target_id"] = int(target_str)
            break
            
    active_str = input("Активно? [Y/n]: ").strip().lower()
    data["active"] = active_str not in ('n', 'no', 'нет')
    
    scripts = services.list_scripts()
    if scripts:
        print("Доступные скрипты:")
        for s in scripts:
            print(f"{s['id']}: {s['name']}")
        pre_id = input("ID Пре-скрипта (пусто если нет): ").strip()
        data["pre_script_id"] = int(pre_id) if pre_id.isdigit() else None
        post_id = input("ID Пост-скрипта (пусто если нет): ").strip()
        data["post_script_id"] = int(post_id) if post_id.isdigit() else None
    else:
        data["pre_script_id"] = None
        data["post_script_id"] = None
        
    cron_str = input("cron-выражение (пусто если нет): ").strip()
    if cron_str and not validators.validate_cron(cron_str):
        print("Невалидное cron-выражение. Оставлено пустым.")
        cron_str = ""
    data["cron"] = cron_str
    
    data["include"] = input("Include (пути через ;): ").strip()
    data["exclude"] = input("Exclude (пути через ;): ").strip()
    
    inc_str = input("Инкремент? [y/N]: ").strip().lower()
    data["incremental"] = inc_str in ('y', 'yes', 'да')
    if data["incremental"]:
        data["inc_count"] = int(input("Количество инкрементов [5]: ").strip() or "5")
    else:
        data["inc_count"] = None
        
    enc_str = input("Шифровать? [y/N]: ").strip().lower()
    data["encrypt"] = enc_str in ('y', 'yes', 'да')
    if data["encrypt"]:
        data["gpg_key"] = input("Путь к GPG ключу: ").strip()
    else:
        data["gpg_key"] = None
        
    data["backup_dir"] = input("Директория бекапа (пусто - по умолчанию): ").strip()
    
    split_str = input("Разделять архив? [y/N]: ").strip().lower()
    data["split"] = split_str in ('y', 'yes', 'да')
    if data["split"]:
        data["split_size_mb10"] = int(input("Макс размер (МБ) [1000]: ").strip() or "1000")
    else:
        data["split_size_mb10"] = None
        
    print("\nПодтверждение данных:")
    for k, v in data.items():
        print(f"{k}: {v}")
        
    errors = validators.validate_task(data)
    if errors:
        for e in errors: print(f"Ошибка валидации: {e}")
        wait_enter()
        return
    
    confirm = input("Сохранить? [Y/n]: ").strip().lower()
    if confirm not in ('n', 'no', 'нет'):
        try:
            services.create_task(data)
            logger.info("Через интерфейс добавлена конфигурация: name=%s", data["name"])
            print("Конфигурация успешно добавлена.")
        except Exception as e:
            print(f"Ошибка сохранения: {e}")
    else:
        print("Отмена.")
    wait_enter()

def edit_task():
    print("--- Редактирование конфигурации ---")
    t_id_str = input("Введите ID задачи для редактирования: ").strip()
    if not t_id_str.isdigit():
        return
    t_id = int(t_id_str)
    task = services.get_task(t_id)
    if not task:
        print("Конфигурация не найдена.")
        wait_enter()
        return
    
    data = dict(task)
    fields = [
        ("name", "Имя"), ("description", "Описание"), ("target_id", "Объект (ID)"),
        ("active", "Активно (1/0)"), ("pre_script_id", "Пре-скрипт (ID)"),
        ("post_script_id", "Пост-скрипт (ID)"), ("cron", "cron"), ("include", "include"),
        ("exclude", "exclude"), ("incremental", "Инкремент (1/0)"),
        ("inc_count", "Кол-во инкрементов"), ("encrypt", "Шифровать (1/0)"),
        ("gpg_key", "GPG-ключ"), ("backup_dir", "Директория бекапа"),
        ("split", "Разделять (1/0)"), ("split_size_mb10", "Размер (МБ)")
    ]
    
    while True:
        clear_screen()
        print(f"=== Редактирование: {data['name']} ===")
        for i, (key, label) in enumerate(fields, 1):
            val = data.get(key)
            # Display readable names for linked IDs
            disp = val
            if key == "target_id" and val:
                obj = services.get_target(val)
                disp = f"{val} ({obj['name'] if obj else '?'})"
            elif key in ("pre_script_id", "post_script_id") and val:
                scr = services.get_script(val)
                disp = f"{val} ({scr['name'] if scr else '?'})"
            
            print(f"{i}. {label}: {disp}")
        
        print("\nS. Сохранить")
        print("Q. Выйти без сохранения")
        
        choice = input("\nВыберите поле для редактирования: ").strip().upper()
        if choice == "S":
            errors = validators.validate_task(data)
            if errors:
                for e in errors: print(f"Ошибка валидации: {e}")
                wait_enter()
                continue
                
            try:
                services.update_task(t_id, data)
                logger.info("Через интерфейс обновлена конфигурация: id=%s", t_id)
                print("Изменения сохранены (поле upd установлено в 1).")
            except Exception as e:
                print(f"Ошибка сохранения: {e}")
            wait_enter()
            break
        elif choice == "Q":
            break
        elif choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(fields):
                key, label = fields[idx]
                new_val = input(f"Новое значение для {label}: ").strip()
                if key in ("target_id", "pre_script_id", "post_script_id", "active", "incremental", "inc_count", "encrypt", "split", "split_size_mb10"):
                    data[key] = int(new_val) if new_val.isdigit() else None
                else:
                    data[key] = new_val

# --- Раздел: Текущие задачи ---
def jobs_menu():
    show_all = False
    while True:
        clear_screen()
        print("=== Текущие задачи ===")
        jobs = services.list_current_jobs(show_all)
        headers = ["id", "Имя задачи", "Старт(Local)", "Статус", "Завершено(Local)"]
        rows = []
        for j in jobs:
            start_l = services.parse_db_time(j["start_at"]).strftime("%Y-%m-%d %H:%M:%S") if j["start_at"] else ""
            end_l = services.parse_db_time(j["end_at"]).strftime("%Y-%m-%d %H:%M:%S") if j["end_at"] else ""
            rows.append([j["id"], j["task_name"], start_l, j["status"], end_l])
        print_table(headers, rows)
        
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print("3. Показать все задания" if not show_all else "3. Скрыть старые задания")
        print("4. Добавить разовое задание")
        print("5. Отменить задание")
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            show_all = not show_all
        elif choice == "4":
            tasks = services.list_tasks()
            active_tasks = [t for t in tasks if t["active"]]
            if not active_tasks:
                print("Нет активных конфигураций.")
                wait_enter()
                continue
            for t in active_tasks:
                print(f"{t['id']}: {t['name']}")
            task_id_str = input("ID конфигурации: ").strip()
            if task_id_str.isdigit():
                try:
                    services.create_job(int(task_id_str))
                    logger.info("Через интерфейс создано разовое задание для task_id=%s", task_id_str)
                    print("Задание создано (pending).")
                except Exception as e:
                    print(f"Ошибка: {e}")
            wait_enter()
        elif choice == "5":
            job_id_str = input("Введите ID задания для отмены: ").strip()
            if job_id_str.isdigit():
                try:
                    services.cancel_job(int(job_id_str))
                    logger.info("Через интерфейс отменено задание: id=%s", job_id_str)
                    print("Задание отменено.")
                except Exception as e:
                    print(f"Ошибка: {e}")
            wait_enter()

# --- Раздел: Список копий ---
def copies_menu():
    while True:
        clear_screen()
        print("=== Список копий ===")
        print(f"Директория: {DEFAULT_BACKUP_DIR}")
        
        headers = ["Имя файла", "Размер (МБ)"]
        rows = []
        if os.path.exists(DEFAULT_BACKUP_DIR):
            for f in os.listdir(DEFAULT_BACKUP_DIR):
                path = os.path.join(DEFAULT_BACKUP_DIR, f)
                if os.path.isfile(path):
                    size_mb = os.path.getsize(path) / 1000000
                    rows.append([f, f"{size_mb:.2f}"])
        
        if not rows:
            print("Бэкапы не найдены.")
        else:
            print_table(headers, rows)
            
        print("\nОпции:")
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        
        choice = input("> ").strip()
        if choice == "1":
            continue
        elif choice == "2":
            break

# --- Раздел: Справка ---
def help_menu():
    clear_screen()
    print("=== Справка ===")
    help_path = os.path.join(os.path.dirname(__file__), "help.md")
    if os.path.exists(help_path):
        with open(help_path, "r", encoding="utf-8") as f:
            print(f.read())
    else:
        print("Файл справки help.md не найден.")
    print("\n")
    wait_enter()

if __name__ == "__main__":
    db.init_db()
    try:
        main_menu()
    except KeyboardInterrupt:
        print("\nВыход...")
        sys.exit(0)
