import sys
import os
import shutil
import db
import services
import validators
import messages
from messages import MESSAGES, LABELS
from config import DEFAULT_BACKUP_DIR, setup_logging
import datetime

logger = setup_logging("backup", "interface.log")

def clear_screen():
    os.system('cls' if os.name == 'nt' else 'clear')

def wait_enter():
    input(MESSAGES["press_enter"])

def print_hint(text):
    print(f"{MESSAGES['hint_prefix']}{text}")

def print_summary(data, labels):
    print("\nЗаполненные значения:")
    for key, label in labels:
        print(f"{label}: {data.get(key) if data.get(key) is not None else ''}")

def parse_bool_input(value, default=None):
    normalized = str(value).strip().lower()
    if not normalized and default is not None:
        return default
    if normalized in ("1", "y", "yes", "д", "да", "true"):
        return 1
    if normalized in ("0", "n", "no", "н", "нет", "false"):
        return 0
    return None

def parse_positive_int_input(value, default=None):
    normalized = str(value).strip()
    if not normalized and default is not None:
        return default
    return int(normalized) if normalized.isdigit() else normalized

def build_table_lines(headers, rows):
    col_widths = [len(str(h)) for h in headers]
    for row in rows:
        for i, val in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(val) if val is not None else ""))

    format_row = " | ".join(["{:<" + str(w) + "}" for w in col_widths])
    separator = "-" * (sum(col_widths) + 3 * len(headers))
    lines = [separator, format_row.format(*headers), separator]
    for row in rows:
        formatted_row = [str(val) if val is not None else "" for val in row]
        lines.append(format_row.format(*formatted_row))
    lines.append(separator)
    return lines

def table_window(lines, scroll_offset=0, viewport_width=None):
    viewport_width = viewport_width or shutil.get_terminal_size((120, 20)).columns
    viewport_width = max(40, viewport_width)
    total_width = max((len(line) for line in lines), default=0)
    max_offset = max(0, total_width - viewport_width)
    offset = min(max(0, int(scroll_offset or 0)), max_offset)
    return [line[offset:offset + viewport_width] for line in lines], offset, total_width, viewport_width

def print_table(headers, rows, scroll_offset=0):
    if not rows:
        print(MESSAGES["no_data"])
        return {"offset": 0, "step": 40, "can_left": False, "can_right": False}

    lines = build_table_lines(headers, rows)
    visible_lines, offset, total_width, viewport_width = table_window(lines, scroll_offset)
    for line in visible_lines:
        print(line)

    step = max(20, viewport_width // 2)
    can_left = offset > 0
    can_right = offset + viewport_width < total_width
    if can_left or can_right:
        print(MESSAGES["table_scroll_hint"].format(offset, max(0, total_width - viewport_width)))
    return {"offset": offset, "step": step, "can_left": can_left, "can_right": can_right}

def print_table_scroll_actions(table_state):
    if table_state.get("can_left"):
        print("←  Прокрутить таблицу влево")
    if table_state.get("can_right"):
        print("→  Прокрутить таблицу вправо")

def apply_table_scroll_choice(choice, table_state):
    if choice == "<":
        return max(0, table_state.get("offset", 0) - table_state.get("step", 40))
    if choice == ">":
        return table_state.get("offset", 0) + table_state.get("step", 40)
    return None

def print_scrollable_table(headers, rows, table_offset):
    table_state = print_table(headers, rows, table_offset)
    return table_state, table_state["offset"]

def handle_table_scroll_choice(choice, table_state):
    if choice == "<":
        return apply_table_scroll_choice(choice, table_state) if table_state.get("can_left") else table_state.get("offset", 0)
    if choice == ">":
        return apply_table_scroll_choice(choice, table_state) if table_state.get("can_right") else table_state.get("offset", 0)
    return None

def read_menu_choice(prompt="> "):
    if not sys.stdin.isatty():
        return input(prompt).strip()
    if os.name == "nt":
        return read_menu_choice_windows(prompt).strip()
    return read_menu_choice_posix(prompt).strip()

def read_menu_choice_windows(prompt):
    import msvcrt

    print(prompt, end="", flush=True)
    buffer = []
    while True:
        ch = msvcrt.getwch()
        if ch in ("\r", "\n"):
            print()
            return "".join(buffer)
        if ch in ("\x00", "\xe0"):
            key = msvcrt.getwch()
            if key == "K":
                print()
                return "<"
            if key == "M":
                print()
                return ">"
            continue
        if ch in ("\b", "\x7f"):
            if buffer:
                buffer.pop()
                print("\b \b", end="", flush=True)
            continue
        if ch == "\x03":
            raise KeyboardInterrupt
        buffer.append(ch)
        print(ch, end="", flush=True)

def read_menu_choice_posix(prompt):
    import termios
    import tty

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    print(prompt, end="", flush=True)
    buffer = []
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ("\r", "\n"):
                print()
                return "".join(buffer)
            if ch == "\x1b":
                seq = sys.stdin.read(2)
                if seq == "[D":
                    print()
                    return "<"
                if seq == "[C":
                    print()
                    return ">"
                continue
            if ch in ("\b", "\x7f"):
                if buffer:
                    buffer.pop()
                    print("\b \b", end="", flush=True)
                continue
            if ch == "\x03":
                raise KeyboardInterrupt
            buffer.append(ch)
            print(ch, end="", flush=True)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)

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
        
        choice = read_menu_choice()
        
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
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["keys"]["title"])
        keys = services.list_ssh_keys()
        headers = LABELS["keys"]["headers"]
        rows = [[k["id"], k["name"], k["description"], k["path"]] for k in keys]
        table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
        
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print(LABELS["keys"]["add"])
        print(LABELS["keys"]["delete"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            name = input(f"{LABELS['keys']['fields']['name']}: ").strip()
            desc = input(f"{LABELS['keys']['fields']['description']}: ").strip()
            path = input(f"{LABELS['keys']['fields']['path']}: ").strip()
            data_val = {"name": name, "path": path}
            errors = validators.validate_ssh_key(data_val)
            if errors:
                for e in errors: print(MESSAGES["error"].format(e))
                wait_enter()
                continue
            
            print_hint(MESSAGES["ssh_key_permissions_hint"])
            print_summary({"name": name, "description": desc, "path": path}, [
                ("name", LABELS["keys"]["fields"]["name"]),
                ("description", LABELS["keys"]["fields"]["description"]),
                ("path", LABELS["keys"]["fields"]["path"]),
            ])
            confirm = input(MESSAGES["confirm_save"]).strip().lower()
            if confirm in ('n', 'no', 'нет'):
                print(MESSAGES["cancelled"])
                wait_enter()
                continue
            try:
                key_id = services.create_ssh_key(name, desc, path)
                logger.info("Через интерфейс добавлен SSH-ключ: id=%s name=%s", key_id, name)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()
        elif choice == "4":
            try:
                print_hint(MESSAGES["delete_record_only_hint"])
                key_id = int(input(MESSAGES["confirm_delete"]).strip())
                services.delete_ssh_key(key_id)
                logger.info("Через интерфейс удален SSH-ключ: id=%s", key_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()

# --- Раздел: Скрипты ---
def scripts_menu():
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["scripts"]["title"])
        scripts = services.list_scripts()
        headers = LABELS["scripts"]["headers"]
        rows = [[s["id"], s["name"], s["description"], s["path"]] for s in scripts]
        table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
        
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print(LABELS["scripts"]["add"])
        print(LABELS["scripts"]["delete"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            name = input(f"{LABELS['scripts']['fields']['name']}: ").strip()
            desc = input(f"{LABELS['scripts']['fields']['description']}: ").strip()
            path = input(f"{LABELS['scripts']['fields']['path']}: ").strip()
            data_val = {"name": name, "path": path}
            errors = validators.validate_script(data_val)
            if errors:
                for e in errors: print(MESSAGES["error"].format(e))
                wait_enter()
                continue

            print_summary({"name": name, "description": desc, "path": path}, [
                ("name", LABELS["scripts"]["fields"]["name"]),
                ("description", LABELS["scripts"]["fields"]["description"]),
                ("path", LABELS["scripts"]["fields"]["path"]),
            ])
            confirm = input(MESSAGES["confirm_save"]).strip().lower()
            if confirm in ('n', 'no', 'нет'):
                print(MESSAGES["cancelled"])
                wait_enter()
                continue
            try:
                script_id = services.create_script(name, desc, path)
                logger.info("Через интерфейс добавлен скрипт: id=%s name=%s", script_id, name)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()
        elif choice == "4":
            try:
                print_hint(MESSAGES["delete_record_only_hint"])
                script_id = int(input(MESSAGES["confirm_delete"]).strip())
                services.delete_script(script_id)
                logger.info("Через интерфейс удален скрипт: id=%s", script_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()

# --- Раздел: Хосты ---
def hosts_menu():
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["hosts"]["title"])
        targets = services.list_targets()
        headers = LABELS["hosts"]["headers"]
        rows = []
        for t in targets:
            key_name = ""
            if t["ssh_key_id"]:
                k = services.get_ssh_key(t["ssh_key_id"])
                if k:
                    key_name = k["name"]
            rows.append([t["id"], t["name"], t["description"], t["host"], t["user"], t["port"], key_name, 
                         MESSAGES["yes"] if t["active"] else MESSAGES["no"], t["backend_copy"], t["backend_connect"], 
                         t["ssh_opts"], t["rsync_opts"], t["sftp_opts"], t["scp_opts"], t["cp_opts"], t["robocopy_opts"], t["config_count"]])
        table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
        
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print(LABELS["hosts"]["add"])
        print(LABELS["hosts"]["edit"])
        print(LABELS["hosts"]["delete"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            add_host()
        elif choice == "4":
            edit_host()
        elif choice == "5":
            try:
                t_id = int(input(MESSAGES["confirm_delete"]).strip())
                services.delete_target(t_id)
                logger.info("Через интерфейс удален хост: id=%s", t_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()

def fill_backend_options(data):
    for key in ("ssh_opts", "rsync_opts", "sftp_opts", "scp_opts", "cp_opts", "robocopy_opts"):
        data[key] = ""

    bcon = data["backend_connect"]
    bcopy = data["backend_copy"]

    if bcon.startswith("ssh-linux-"):
        data["ssh_opts"] = input(f"{LABELS['hosts']['fields']['ssh_opts']}: ").strip()

    if bcon in ("local-linux-rsync", "ssh-linux-rsync"):
        data["rsync_opts"] = input(f"{LABELS['hosts']['fields']['rsync_opts']}: ").strip()
    elif bcon == "ssh-linux-sftp":
        data["sftp_opts"] = input(f"{LABELS['hosts']['fields']['sftp_opts']}: ").strip()
    elif bcon == "ssh-linux-scp":
        data["scp_opts"] = input(f"{LABELS['hosts']['fields']['scp_opts']}: ").strip()
    elif bcon == "local-linux-cp":
        data["cp_opts"] = input(f"{LABELS['hosts']['fields']['cp_opts']}: ").strip()

    if bcopy == "robocopy-tar":
        data["robocopy_opts"] = input(f"{LABELS['hosts']['fields']['robocopy_opts']}: ").strip()

def add_host():
    print(MESSAGES["add_title"])
    data = {}
    data["name"] = input(f"{LABELS['hosts']['fields']['name']}: ").strip()
    data["description"] = input(f"{LABELS['hosts']['fields']['description']}: ").strip()
    
    print_hint(MESSAGES["backend_copy_hint"])
    data["backend_copy"] = input(f"{LABELS['hosts']['fields']['backend_copy']} [tar]: ").strip() or "tar"
    
    print_hint(MESSAGES["backend_connect_hint"])
    default_connect = "local-windows" if data["backend_copy"] == "robocopy-tar" else "ssh-linux-scp"
    data["backend_connect"] = input(f"{LABELS['hosts']['fields']['backend_connect']} [{default_connect}]: ").strip() or default_connect
    
    if data["backend_connect"].startswith("local-"):
        data["host"] = None
        data["user"] = None
        data["port"] = None
        data["ssh_key_id"] = None
    else:
        data["host"] = input(f"{LABELS['hosts']['fields']['host']}: ").strip()
        data["user"] = input(f"{LABELS['hosts']['fields']['user']}: ").strip()
        port_str = input(f"{LABELS['hosts']['fields']['port']} [22]: ").strip() or "22"
        data["port"] = int(port_str) if port_str.isdigit() else 22
        
        keys = services.list_ssh_keys()
        if keys:
            print("Доступные SSH ключи:")
            for k in keys:
                print(f"{k['id']}: {k['name']}")
            key_id_str = input(f"{LABELS['hosts']['fields']['ssh_key_id']}: ").strip()
            data["ssh_key_id"] = int(key_id_str) if key_id_str.isdigit() else None
        else:
            data["ssh_key_id"] = None
            
    active_str = input("Активно? [Y/n]: ").strip().lower()
    data["active"] = active_str not in ('n', 'no', 'нет')
    
    fill_backend_options(data)
    
    errors = validators.validate_target(data)
    if errors:
        for e in errors: print(MESSAGES["validation_error"].format(e))
        wait_enter()
        return

    host_summary = [
        ("name", LABELS["hosts"]["fields"]["name"]),
        ("description", LABELS["hosts"]["fields"]["description"]),
        ("backend_copy", LABELS["hosts"]["fields"]["backend_copy"]),
        ("backend_connect", LABELS["hosts"]["fields"]["backend_connect"]),
        ("host", LABELS["hosts"]["fields"]["host"]),
        ("user", LABELS["hosts"]["fields"]["user"]),
        ("port", LABELS["hosts"]["fields"]["port"]),
        ("ssh_key_id", LABELS["hosts"]["fields"]["ssh_key_id"]),
        ("active", LABELS["hosts"]["fields"]["active"]),
        ("ssh_opts", LABELS["hosts"]["fields"]["ssh_opts"]),
        ("rsync_opts", LABELS["hosts"]["fields"]["rsync_opts"]),
        ("sftp_opts", LABELS["hosts"]["fields"]["sftp_opts"]),
        ("scp_opts", LABELS["hosts"]["fields"]["scp_opts"]),
        ("cp_opts", LABELS["hosts"]["fields"]["cp_opts"]),
        ("robocopy_opts", LABELS["hosts"]["fields"]["robocopy_opts"]),
    ]
    print_summary(data, host_summary)
    confirm = input(MESSAGES["confirm_save"]).strip().lower()
    if confirm not in ('n', 'no', 'нет'):
        try:
            target_id = services.create_target(data)
            logger.info("Через интерфейс добавлен хост: id=%s name=%s", target_id, data["name"])
            print(MESSAGES["saved"])
        except Exception as e:
            print(MESSAGES["error"].format(e))
    else:
        print(MESSAGES["cancelled"])
    wait_enter()

def edit_host():
    print(MESSAGES["add_title"])
    h_id_str = input(MESSAGES["id_prompt"]).strip()
    if not h_id_str.isdigit():
        return
    h_id = int(h_id_str)
    target = services.get_target(h_id)
    if not target:
        print(MESSAGES["no_data"])
        wait_enter()
        return
    
    data = dict(target)
    while True:
        clear_screen()
        
        b_conn = data.get("backend_connect", "")
        b_copy = data.get("backend_copy", "")
        
        fields = [
            ("name", LABELS["hosts"]["fields"]["name"]),
            ("description", LABELS["hosts"]["fields"]["description"]),
            ("backend_copy", LABELS["hosts"]["fields"]["backend_copy"]),
            ("backend_connect", LABELS["hosts"]["fields"]["backend_connect"])
        ]
        
        if not b_conn.startswith("local-"):
            fields.extend([
                ("host", LABELS["hosts"]["fields"]["host"]),
                ("user", LABELS["hosts"]["fields"]["user"]),
                ("port", LABELS["hosts"]["fields"]["port"]),
                ("ssh_key_id", LABELS["hosts"]["fields"]["ssh_key_id"])
            ])
            
        fields.append(("active", LABELS["hosts"]["fields"]["active"]))
        
        if b_conn.startswith("ssh-linux-"):
            fields.append(("ssh_opts", LABELS["hosts"]["fields"]["ssh_opts"]))
            
        if b_conn in ("local-linux-rsync", "ssh-linux-rsync"):
            fields.append(("rsync_opts", LABELS["hosts"]["fields"]["rsync_opts"]))
        elif b_conn == "ssh-linux-sftp":
            fields.append(("sftp_opts", LABELS["hosts"]["fields"]["sftp_opts"]))
        elif b_conn == "ssh-linux-scp":
            fields.append(("scp_opts", LABELS["hosts"]["fields"]["scp_opts"]))
        elif b_conn == "local-linux-cp":
            fields.append(("cp_opts", LABELS["hosts"]["fields"]["cp_opts"]))
            
        if b_copy == "robocopy-tar":
            fields.append(("robocopy_opts", LABELS["hosts"]["fields"]["robocopy_opts"]))

        print(MESSAGES["edit_title"].format(data['name']))
        for i, (key, label) in enumerate(fields, 1):
            val = data.get(key)
            if key == "ssh_key_id" and val:
                k = services.get_ssh_key(val)
                val_disp = f"{val} ({k['name'] if k else '?'})"
            else:
                val_disp = val
            print(f"{i}. {label}: {val_disp}")
        
        print("\n" + MESSAGES["edit_save"])
        print(MESSAGES["edit_exit"])
        
        choice = input(MESSAGES["edit_choice"]).strip().upper()
        if choice == "S":
            errors = validators.validate_target(data)
            if errors:
                for e in errors: print(MESSAGES["validation_error"].format(e))
                wait_enter()
                continue
                
            try:
                services.update_target(h_id, data)
                logger.info("Через интерфейс обновлен хост: id=%s", h_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()
            break
        elif choice == "Q":
            break
        elif choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(fields):
                key, label = fields[idx]
                new_val = input(MESSAGES["field_new_val"].format(label)).strip()
                if key == "active":
                    parsed = parse_bool_input(new_val)
                    data[key] = parsed if parsed is not None else data.get(key)
                elif key in ("port", "ssh_key_id"):
                    data[key] = int(new_val) if new_val.isdigit() else None
                else:
                    data[key] = new_val
                    
                # Clear irrelevant fields if backend changes
                if key in ("backend_connect", "backend_copy"):
                    b_conn = data.get("backend_connect", "")
                    b_copy = data.get("backend_copy", "")
                    if b_conn.startswith("local-"):
                        data["host"] = None; data["user"] = None; data["port"] = None; data["ssh_key_id"] = None
                    if not b_conn.startswith("ssh-linux-"): data["ssh_opts"] = ""
                    if b_conn not in ("local-linux-rsync", "ssh-linux-rsync"): data["rsync_opts"] = ""
                    if b_conn != "ssh-linux-sftp": data["sftp_opts"] = ""
                    if b_conn != "ssh-linux-scp": data["scp_opts"] = ""
                    if b_conn != "local-linux-cp": data["cp_opts"] = ""
                    if b_copy != "robocopy-tar": data["robocopy_opts"] = ""

# --- Раздел: Конфигурации задач ---
def tasks_menu():
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["tasks"]["title"])
        tasks = services.list_tasks()
        headers = LABELS["tasks"]["headers"]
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
                t["id"], t["name"], t["description"], tgt_name, MESSAGES["yes"] if t["active"] else MESSAGES["no"],
                pre_name, post_name, t["cron"] or "", t["include"], t["exclude"],
                MESSAGES["yes"] if t["incremental"] else MESSAGES["no"], t["inc_count"],
                MESSAGES["yes"] if t["encrypt"] else MESSAGES["no"], t["gpg_key"], t["backup_dir"],
                MESSAGES["yes"] if t["split"] else MESSAGES["no"], t["split_size_mb10"] or ""
            ])
        table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
        
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print(LABELS["tasks"]["add"])
        print(LABELS["tasks"]["edit"])
        print(LABELS["tasks"]["delete"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            add_task()
        elif choice == "4":
            edit_task()
        elif choice == "5":
            try:
                t_id = int(input(MESSAGES["confirm_delete"]).strip())
                services.delete_task(t_id)
                logger.info("Через интерфейс удалена конфигурация: id=%s", t_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()

def add_task():
    print(MESSAGES["add_title"])
    data = {}
    data["name"] = input(f"{LABELS['tasks']['fields']['name']}: ").strip()
    data["description"] = input(f"{LABELS['tasks']['fields']['description']}: ").strip()
    
    targets = services.list_targets()
    if not targets:
        print(MESSAGES["no_data"])
        wait_enter()
        return
    
    print("Доступные хосты:")
    for t in targets:
        print(f"{t['id']}: {t['name']}")
    while True:
        target_str = input(f"{LABELS['tasks']['fields']['target_id']}: ").strip()
        if target_str.isdigit():
            data["target_id"] = int(target_str)
            break
            
    active_str = input("Активно? [Y/n]: ").strip().lower()
    data["active"] = parse_bool_input(active_str, default=1)
    
    scripts = services.list_scripts()
    if scripts:
        print("Доступные скрипты:")
        for s in scripts: print(f"{s['id']}: {s['name']}")
        pre_id = input(f"{LABELS['tasks']['fields']['pre_script_id']} (пусто если нет): ").strip()
        data["pre_script_id"] = int(pre_id) if pre_id.isdigit() else None
        post_id = input(f"{LABELS['tasks']['fields']['post_script_id']} (пусто если нет): ").strip()
        data["post_script_id"] = int(post_id) if post_id.isdigit() else None
    else:
        data["pre_script_id"] = None
        data["post_script_id"] = None
        
    data["cron"] = input(f"{LABELS['tasks']['fields']['cron']} (пусто если нет): ").strip()
    data["include"] = input(f"{LABELS['tasks']['fields']['include']}: ").strip()
    data["exclude"] = input(f"{LABELS['tasks']['fields']['exclude']}: ").strip()
    
    inc_str = input("Инкремент? [y/N]: ").strip().lower()
    data["incremental"] = parse_bool_input(inc_str, default=0)
    if data["incremental"]:
        inc_count_str = input(f"{LABELS['tasks']['fields']['inc_count']} [5]: ").strip()
        data["inc_count"] = parse_positive_int_input(inc_count_str, default=5)
    else:
        data["inc_count"] = None
        
    enc_str = input("Шифровать? [y/N]: ").strip().lower()
    data["encrypt"] = parse_bool_input(enc_str, default=0)
    if data["encrypt"]:
        data["gpg_key"] = input(f"{LABELS['tasks']['fields']['gpg_key']}: ").strip()
    else:
        data["gpg_key"] = None
        
    data["backup_dir"] = input(f"{LABELS['tasks']['fields']['backup_dir']} (пусто - дефолт): ").strip()
    
    split_str = input("Разделять архив? [y/N]: ").strip().lower()
    data["split"] = parse_bool_input(split_str, default=0)
    if data["split"]:
        split_size_str = input(f"{LABELS['tasks']['fields']['split_size_mb10']} [1000]: ").strip()
        data["split_size_mb10"] = parse_positive_int_input(split_size_str, default=1000)
    else:
        data["split_size_mb10"] = None
        
    errors = validators.validate_task(data, services.get_target(data["target_id"]) if data.get("target_id") else None)
    if errors:
        for e in errors: print(MESSAGES["validation_error"].format(e))
        wait_enter()
        return

    task_summary = [
        ("name", LABELS["tasks"]["fields"]["name"]),
        ("description", LABELS["tasks"]["fields"]["description"]),
        ("target_id", LABELS["tasks"]["fields"]["target_id"]),
        ("active", LABELS["tasks"]["fields"]["active"]),
        ("pre_script_id", LABELS["tasks"]["fields"]["pre_script_id"]),
        ("post_script_id", LABELS["tasks"]["fields"]["post_script_id"]),
        ("cron", LABELS["tasks"]["fields"]["cron"]),
        ("include", LABELS["tasks"]["fields"]["include"]),
        ("exclude", LABELS["tasks"]["fields"]["exclude"]),
        ("incremental", LABELS["tasks"]["fields"]["incremental"]),
        ("inc_count", LABELS["tasks"]["fields"]["inc_count"]),
        ("encrypt", LABELS["tasks"]["fields"]["encrypt"]),
        ("gpg_key", LABELS["tasks"]["fields"]["gpg_key"]),
        ("backup_dir", LABELS["tasks"]["fields"]["backup_dir"]),
        ("split", LABELS["tasks"]["fields"]["split"]),
        ("split_size_mb10", LABELS["tasks"]["fields"]["split_size_mb10"]),
    ]
    print_summary(data, task_summary)
    confirm = input(MESSAGES["confirm_save"]).strip().lower()
    if confirm not in ('n', 'no', 'нет'):
        try:
            services.create_task(data)
            logger.info("Через интерфейс добавлена конфигурация: name=%s", data["name"])
            print(MESSAGES["saved"])
        except Exception as e:
            print(MESSAGES["error"].format(e))
    else:
        print(MESSAGES["cancelled"])
    wait_enter()

def edit_task():
    print(MESSAGES["add_title"])
    t_id_str = input(MESSAGES["id_prompt"]).strip()
    if not t_id_str.isdigit():
        return
    t_id = int(t_id_str)
    task = services.get_task(t_id)
    if not task:
        print(MESSAGES["no_data"])
        wait_enter()
        return
    
    data = dict(task)
    fields = [
        ("name", LABELS["tasks"]["fields"]["name"]),
        ("description", LABELS["tasks"]["fields"]["description"]),
        ("target_id", LABELS["tasks"]["fields"]["target_id"]),
        ("active", LABELS["tasks"]["fields"]["active"]),
        ("pre_script_id", LABELS["tasks"]["fields"]["pre_script_id"]),
        ("post_script_id", LABELS["tasks"]["fields"]["post_script_id"]),
        ("cron", LABELS["tasks"]["fields"]["cron"]),
        ("include", LABELS["tasks"]["fields"]["include"]),
        ("exclude", LABELS["tasks"]["fields"]["exclude"]),
        ("incremental", LABELS["tasks"]["fields"]["incremental"]),
        ("inc_count", LABELS["tasks"]["fields"]["inc_count"]),
        ("encrypt", LABELS["tasks"]["fields"]["encrypt"]),
        ("gpg_key", LABELS["tasks"]["fields"]["gpg_key"]),
        ("backup_dir", LABELS["tasks"]["fields"]["backup_dir"]),
        ("split", LABELS["tasks"]["fields"]["split"]),
        ("split_size_mb10", LABELS["tasks"]["fields"]["split_size_mb10"])
    ]
    
    while True:
        clear_screen()
        print(MESSAGES["edit_title"].format(data['name']))
        for i, (key, label) in enumerate(fields, 1):
            val = data.get(key)
            disp = val
            if key == "target_id" and val:
                obj = services.get_target(val); disp = f"{val} ({obj['name'] if obj else '?'})"
            elif key in ("pre_script_id", "post_script_id") and val:
                scr = services.get_script(val); disp = f"{val} ({scr['name'] if scr else '?'})"
            print(f"{i}. {label}: {disp}")
        
        print("\n" + MESSAGES["edit_save"])
        print(MESSAGES["edit_exit"])
        
        choice = input(MESSAGES["edit_choice"]).strip().upper()
        if choice == "S":
            errors = validators.validate_task(data, services.get_target(data["target_id"]) if data.get("target_id") else None)
            if errors:
                for e in errors: print(MESSAGES["validation_error"].format(e))
                wait_enter()
                continue
                
            try:
                services.update_task(t_id, data)
                logger.info("Через интерфейс обновлена конфигурация: id=%s", t_id)
                print(MESSAGES["saved"])
            except Exception as e:
                print(MESSAGES["error"].format(e))
            wait_enter()
            break
        elif choice == "Q":
            break
        elif choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(fields):
                key, label = fields[idx]
                new_val = input(MESSAGES["field_new_val"].format(label)).strip()
                if key in ("active", "incremental", "encrypt", "split"):
                    parsed = parse_bool_input(new_val)
                    data[key] = parsed if parsed is not None else data.get(key)
                elif key in ("target_id", "pre_script_id", "post_script_id", "inc_count", "split_size_mb10"):
                    data[key] = int(new_val) if new_val.isdigit() else None
                else:
                    data[key] = new_val

# --- Раздел: Текущие задачи ---
def jobs_menu():
    show_all = False
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["jobs"]["title"])
        jobs = services.list_current_jobs(show_all)
        headers = LABELS["jobs"]["headers"]
        rows = []
        for j in jobs:
            start_l = services.parse_db_time(j["start_at"]).strftime("%Y-%m-%d %H:%M:%S") if j["start_at"] else ""
            end_l = services.parse_db_time(j["end_at"]).strftime("%Y-%m-%d %H:%M:%S") if j["end_at"] else ""
            rows.append([j["id"], j["task_name"], start_l, j["status"], end_l])
        table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
        
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        print(LABELS["jobs"]["hide_old"] if show_all else LABELS["jobs"]["show_all"])
        print(LABELS["jobs"]["add"])
        print(LABELS["jobs"]["delete"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break
        elif choice == "3":
            show_all = not show_all
        elif choice == "4":
            tasks = services.list_tasks()
            active_tasks = [t for t in tasks if t["active"]]
            if not active_tasks:
                print(MESSAGES["no_data"])
                wait_enter()
                continue
            for t in active_tasks: print(f"{t['id']}: {t['name']}")
            task_id_str = input(f"{LABELS['tasks']['fields']['target_id']}: ").strip()
            if task_id_str.isdigit():
                try:
                    services.create_job(int(task_id_str))
                    logger.info("Через интерфейс создано разовое задание для task_id=%s", task_id_str)
                    print(MESSAGES["saved"])
                except Exception as e:
                    print(MESSAGES["error"].format(e))
            wait_enter()
        elif choice == "5":
            job_id_str = input(MESSAGES["confirm_delete"]).strip()
            if job_id_str.isdigit():
                try:
                    services.cancel_job(int(job_id_str))
                    logger.info("Через интерфейс отменено задание: id=%s", job_id_str)
                    print(MESSAGES["saved"])
                except Exception as e:
                    print(MESSAGES["error"].format(e))
            wait_enter()

# --- Раздел: Список копий ---
def copies_menu():
    table_offset = 0
    while True:
        clear_screen()
        print(LABELS["copies"]["title"])
        print(LABELS["copies"]["dir_label"].format(DEFAULT_BACKUP_DIR))
        
        headers = LABELS["copies"]["headers"]
        rows = []
        if os.path.exists(DEFAULT_BACKUP_DIR):
            for f in os.listdir(DEFAULT_BACKUP_DIR):
                path = os.path.join(DEFAULT_BACKUP_DIR, f)
                if os.path.isfile(path):
                    size_mb = os.path.getsize(path) / 1000000
                    rows.append([f, f"{size_mb:.2f}"])
        
        if not rows:
            print(LABELS["copies"]["not_found"])
            table_state = {"offset": 0, "step": 40, "can_left": False, "can_right": False}
            table_offset = 0
        else:
            table_state, table_offset = print_scrollable_table(headers, rows, table_offset)
            
        print(MESSAGES["options"])
        print_table_scroll_actions(table_state)
        print(MESSAGES["action_refresh"])
        print(MESSAGES["action_back"])
        
        choice = read_menu_choice()
        next_offset = handle_table_scroll_choice(choice, table_state)
        if next_offset is not None:
            table_offset = next_offset
            continue
        elif choice == "1":
            continue
        elif choice == "2":
            break

# --- Раздел: Справка ---
def help_menu():
    clear_screen()
    print(MESSAGES["welcome"])
    help_path = os.path.join(os.path.dirname(__file__), "help.md")
    if os.path.exists(help_path):
        with open(help_path, "r", encoding="utf-8") as f: print(f.read())
    else:
        print(MESSAGES["error"].format("help.md not found"))
    wait_enter()

if __name__ == "__main__":
    db.init_db()
    try:
        main_menu()
    except KeyboardInterrupt:
        print("\nВыход...")
        sys.exit(0)
