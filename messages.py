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

# Validation Errors
ERR_FIELD_REQUIRED = "Поле '{}' обязательно для заполнения."
ERR_INVALID_PORT = "Недопустимый порт: {}"
ERR_INVALID_HOST = "Недопустимый хост: {}"
ERR_INVALID_CRON = "Недопустимый cron: {}"

MESSAGES = {
    "welcome": "=== Система резервного копирования ===",
    "menu_prompt": "\nВыберите раздел:",
    "menu_hosts": "1. Хосты",
    "menu_configs": "2. Конфигурации задач",
    "menu_jobs": "3. Текущие задачи",
    "menu_scripts": "4. Скрипты",
    "menu_keys": "5. Ключи SSH",
    "menu_copies": "6. Список копий",
    "menu_help": "7. Справка",
    "menu_exit": "0. Выход",
    "invalid_choice": "Некорректный выбор. Попробуйте еще раз.",
    "press_enter": "\nНажмите Enter, чтобы продолжить...",
    "action_refresh": "1. Обновить",
    "action_back": "2. Вернуться в меню",
    "hint_prefix": "💡 [Подсказка]: ",
    "saved": "Изменения сохранены.",
    "cancelled": "Отмена.",
    "error": "Ошибка: {}",
    "validation_error": "Ошибка валидации: {}",
    "backend_copy_hint": "tar используется для Linux, robocopy-tar только для локального Windows.",
    "backend_connect_hint": "local-* используется для локального хоста; ssh-linux-* требует host/user/port и при необходимости SSH-ключ.",
    "ssh_key_permissions_hint": "Убедитесь, что файл приватного ключа имеет права 0600, иначе SSH может отклонить подключение.",
}
