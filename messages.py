# messages.py

# Job Statuses
STATUS_PENDING = "pending"
STATUS_PROCESSING = "processing"
STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

# Agent Loop Messages
MSG_AGENT_START = "Агент запущен в режиме: {}"
MSG_AGENT_STOP = "Агент остановлен."
MSG_AGENT_TICK = "Цикл агента..."
LOG_CHECKING_DUE = "Проверка заданий со статусом {status}, текущее UTC-время: {now}"
MSG_JOB_START = "Запуск задания: id={}"
MSG_JOB_SUCCESS = "Задание {} успешно завершено. Файл: {}"
MSG_JOB_FAILED = "Задание {} завершилось с ошибкой: {}"
MSG_SIG_TERM = "Получен сигнал остановки (SIGTERM/SIGINT). Завершаем текущие операции..."
MSG_DISK_USAGE_EXCEEDED = "Превышен порог использования диска ({:.1f}% > {}%). Пропускаем новые задания."
MSG_JOB_CANCELLED_INVALID = "Задание {} отменено: конфигурация отсутствует или неактивна."
MSG_TASK_UPDATED_CANCELLED = "Pending-задания конфигурации {} отменены из-за изменения конфигурации."
MSG_CRON_SCHEDULED = "Создано cron-задание для конфигурации {} на {} UTC."
MSG_CRON_FAILED = "Не удалось запланировать cron для конфигурации {}: {}"
MSG_NO_DUE_JOB = "Нет pending-заданий, срок которых наступил."
MSG_NEXT_WAKE = "Следующая проверка запланирована на: {}"
MSG_ROBOCOPY_FAILED = "Robocopy завершился ошибкой. Код возврата: {}"
MSG_SCRIPT_NOT_FOUND = "Скрипт с id={} не найден или файл отсутствует: {}"

# Error Messages for Services
ERR_SSH_KEY_IN_USE = "Невозможно удалить: ключ используется в одном или нескольких хостах."
ERR_SCRIPT_IN_USE = "Невозможно удалить: скрипт используется в одной или нескольких конфигурациях задач."
ERR_HOST_IN_USE = "Невозможно удалить: хост используется в конфигурациях задач."
ERR_TASK_HAS_ACTIVE_JOBS = "Невозможно удалить: есть активные задания для этой конфигурации. Сначала отмените задания или деактивируйте задачу."
ERR_CRON_PARSE = "Ошибка парсинга cron {}: {}"

# Runner / Backup Messages
MSG_RUNNING_TAR = "Выполнение TAR на целевом хосте"
MSG_RUNNING_GPG = "Выполнение GPG шифрования на целевом хосте"
MSG_RUNNING_SPLIT = "Разбиение архива на части по {}МБ"
MSG_RUNNING_PRE_SCRIPT = "Выполнение PRE-скрипта"
MSG_RUNNING_POST_SCRIPT = "Выполнение POST-скрипта"
MSG_RUNNING_ROBOCOPY = "Выполнение ROBOCOPY: {}"
MSG_RUNNING_WIN_TAR = "Выполнение TAR (Windows): {}"
MSG_DOWNLOADING = "Загрузка файла {} в {}"
MSG_TAR_COMPLETED = "TAR завершён: {}"
MSG_ROBOCOPY_COMPLETED = "Robocopy завершён, архив: {}"
MSG_GPG_COMPLETED = "GPG шифрование завершено: {}"
MSG_SPLIT_COMPLETED = "Разбиение завершено, частей: {}"
MSG_PRE_SCRIPT_COMPLETED = "PRE-скрипт завершён успешно"
MSG_POST_SCRIPT_COMPLETED = "POST-скрипт завершён успешно"
MSG_DOWNLOAD_COMPLETED = "Загрузка завершена: {}"

# Validation Errors
ERR_FIELD_REQUIRED = "Поле '{}' обязательно для заполнения."
ERR_INVALID_PORT = "Недопустимый порт: {}"
ERR_INVALID_HOST = "Недопустимый хост: {}"
ERR_INVALID_CRON = "Недопустимый cron: {}"

MESSAGES = {
    "welcome": "🚀 === Система резервного копирования === 🚀",
    "menu_prompt": "\nВыберите раздел:",
    "menu_hosts": "🖥️  1. Хосты",
    "menu_configs": "⚙️  2. Конфигурации задач",
    "menu_jobs": "⏳ 3. Текущие задачи",
    "menu_scripts": "📜 4. Скрипты",
    "menu_keys": "🔑 5. Ключи SSH",
    "menu_copies": "📦 6. Список копий",
    "menu_help": "❓ 7. Справка",
    "menu_exit": "🚪 0. Выход",
    "invalid_choice": "❌ Некорректный выбор. Попробуйте еще раз.",
    "press_enter": "\nНажмите Enter, чтобы продолжить...",
    "action_refresh": "🔄 1. Обновить",
    "action_back": "🔙 2. Вернуться в меню",
    "options": "\nДоступные действия:",
    "hint_prefix": "\n💡 Подсказка: ",
    "saved": "✅ Изменения сохранены.",
    "cancelled": "🚫 Отмена.",
    "error": "❌ Ошибка: {}",
    "validation_error": "⚠️ Ошибка валидации: {}",
    "backend_copy_hint": "tar используется для Linux, robocopy-tar только для локального Windows.",
    "backend_connect_hint": "local-* используется для локального хоста; ssh-linux-* требует host/user/port и при необходимости SSH-ключ.",
    "ssh_key_permissions_hint": "Убедитесь, что файл приватного ключа имеет права 0600, иначе SSH может отклонить подключение.",
    "delete_record_only_hint": "Удаляется только запись из базы данных. Файл на диске не удаляется.",
    "table_scroll_hint": "↔ Таблица шире окна: используйте стрелки ←/→ для прокрутки. Смещение: {}/{}",
    "no_data": "Нет данных.",
    "yes": "Да",
    "no": "Нет",
    "confirm_save": "Сохранить? [Y/n]: ",
    "confirm_delete": "Введите id для удаления: ",
    "id_prompt": "Введите ID для редактирования: ",
    "field_new_val": "Новое значение для {}: ",
    "edit_save": "S. Сохранить",
    "edit_exit": "Q. Выйти без сохранения",
    "edit_title": "=== Редактирование: {} ===",
    "edit_choice": "\nВыберите поле для редактирования: ",
    "add_title": "--- Добавление ---",
}

# UI Labels and Headers
LABELS = {
    "hosts": {
        "title": "=== Хосты ===",
        "headers": ["id", "Имя", "Описание", "Хост", "Юзер", "Порт", "SSH-ключ", "Активно", "Бекенд_коп", "Бекенд_подкл", "SSH опции", "rsync опции", "SFTP опции", "SCP опции", "cp опции", "robocopy опции", "Конфигураций"],
        "add": "3. Добавить хост",
        "edit": "4. Редактировать хост",
        "delete": "5. Удалить хост",
        "fields": {
            "name": "Имя (уникальное)",
            "description": "Описание",
            "backend_copy": "Бекенд копирования",
            "backend_connect": "Бекенд подключения",
            "host": "Хост",
            "user": "Пользователь",
            "port": "Порт",
            "ssh_key_id": "SSH ключ (ID)",
            "active": "Активно",
            "ssh_opts": "Доп. опции SSH",
            "rsync_opts": "Доп. опции rsync",
            "sftp_opts": "Доп. опции sftp",
            "scp_opts": "Доп. опции scp",
            "cp_opts": "Доп. опции cp",
            "robocopy_opts": "Доп. опции robocopy"
        }
    },
    "tasks": {
        "title": "=== Конфигурации задач ===",
        "headers": ["id", "Имя", "Описание", "Объект", "Активно", "Пре-скрипт", "Пост-скрипт", "cron", "include", "exclude", "Инкремент", "Кол-во инкрементов", "Шифровать", "GPG-ключ", "Директория", "Разделять", "Размер, МБ"],
        "add": "3. Добавить конфигурацию",
        "edit": "4. Редактировать конфигурацию",
        "delete": "5. Удалить конфигурацию",
        "fields": {
            "name": "Имя (уникальное)",
            "description": "Описание",
            "target_id": "Объект (ID)",
            "active": "Активно",
            "pre_script_id": "Пре-скрипт (ID)",
            "post_script_id": "Пост-скрипт (ID)",
            "cron": "cron-выражение",
            "include": "Include (пути через ;)",
            "exclude": "Exclude (пути через ;)",
            "incremental": "Инкремент",
            "inc_count": "Количество инкрементов",
            "encrypt": "Шифровать",
            "gpg_key": "Путь к GPG ключу",
            "backup_dir": "Директория бекапа",
            "split": "Разделять архив",
            "split_size_mb10": "Макс размер (МБ)"
        }
    },
    "jobs": {
        "title": "=== Текущие задачи ===",
        "headers": ["id", "Имя задачи", "Старт(Local)", "Статус", "Завершено(Local)"],
        "add": "4. Добавить разовое задание",
        "delete": "5. Отменить задание",
        "show_all": "3. Показать все задания",
        "hide_old": "3. Скрыть старые задания"
    },
    "scripts": {
        "title": "=== Скрипты ===",
        "headers": ["id", "Имя", "Описание", "Путь"],
        "add": "3. Добавить скрипт",
        "delete": "4. Удалить скрипт",
        "fields": {
            "name": "Имя скрипта (уникальное)",
            "description": "Описание",
            "path": "Путь к скрипту"
        }
    },
    "keys": {
        "title": "=== Ключи SSH ===",
        "headers": ["id", "Имя", "Описание", "Путь"],
        "add": "3. Добавить ключ",
        "delete": "4. Удалить ключ",
        "fields": {
            "name": "Имя ключа (уникальное)",
            "description": "Описание",
            "path": "Путь к ключу"
        }
    },
    "copies": {
        "title": "=== Список копий ===",
        "headers": ["Имя файла", "Размер (МБ)"],
        "dir_label": "Директория: {}",
        "not_found": "Бэкапы не найдены."
    }
}
