# Backup Tool

Консольная утилита резервного копирования файлов и директорий с локальных и удаленных хостов.

Поддерживаемые версии Python: **3.9-3.14**.

## Архитектура

Проект состоит из двух запускаемых модулей:

- `backup.py` - интерактивный консольный интерфейс для управления хостами, конфигурациями, заданиями, скриптами и ключами.
- `agent.py` - агент, который отдельно от интерфейса выполняет задания резервного копирования.

Бизнес-логика вынесена в модули:

- `db.py` - SQLite, WAL-режим, схема БД, общие функции запросов.
- `services.py` - операции над хостами, конфигурациями, заданиями, скриптами и ключами.
- `validators.py` - проверка пользовательского ввода.
- `config.py` - чтение переменных окружения и настройка логирования.
- `runner.py` - выполнение команд копирования, архивирования, шифрования и разделения архивов.
- `messages.py` - общие статусы и сообщения.

Интерфейс не делает резервное копирование напрямую: он создает записи в БД, а агент забирает pending-задания и выполняет их по одному.

## Возможности

- Локальное резервное копирование Linux через `cp` или `rsync`.
- Удаленное резервное копирование Linux через `scp`, `sftp` или `rsync` поверх SSH.
- Локальное резервное копирование Windows через `robocopy` и `tar.exe`.
- Pre/post-скрипты.
- Cron-планирование.
- Инкрементальные архивы `tar --listed-incremental` для Linux.
- GPG-шифрование архива на стороне хоста, где создается архив.
- Разделение архива на части `part000`, `part001` и далее.

Имя архива формируется по шаблону:

```text
YYYYMMDD_HHMMSS_taskname[_incN].tar.gz[.gpg][.partNNN]
```

Для Windows-шага `robocopy` флаг `/E` используется при копировании директории из `include`. Если `include` указывает на один файл, копируется только этот файл без рекурсивного обхода parent-директории.

## Конфигурация

Создайте `.env` на основе `.env.example`:

```env
LOG_LEVEL=INFO
DEFAULT_BACKUP_DIR=/app/backup
BACKUP_DISK_USED_THRESHOLD=90
AGENT_MODE=POLL
AGENT_POLL_INTERVAL_SECONDS=120
TZ=Europe/Moscow
```

Все значения времени в БД хранятся в UTC. В интерфейсе время показывается в системной таймзоне из `TZ`.

Переменная `BACKUP_DISK_USED_THRESHOLD`: если не задана или пустая — проверка диска отключена; иначе число — порог в процентах.

## Логи и кодировка

Логи записываются в кодировке **UTF-8**. При просмотре на Windows рекомендуется использовать редакторы, поддерживающие UTF-8 (VS Code, Notepad++, Sublime). Стандартный Блокнот (Notepad) в старых версиях Windows может отображать текст некорректно. На macOS/Linux проблем с кодировкой обычно нет, но в macOS TextEdit по умолчанию может открывать файлы в других кодировках — убедитесь, что выбрана UTF-8.

Документация API модулей (опционально): `pip install pdoc` затем `pdoc -o docs/api db.py services.py runner.py validators.py messages.py config.py`.

## Запуск без Docker

```bash
pip install -r requirements.txt
python backup.py
```

В отдельном терминале:

```bash
python agent.py
```

Для разового запуска агента:

```bash
AGENT_MODE=ONETIME python agent.py
```

Или через CLI-опцию:

```bash
python agent.py --mode ONETIME --poll-interval 120
```

## Запуск в Docker

```bash
cp .env.example .env
docker compose build
docker compose up -d backup-agent
docker compose run --rm backup-interface
```

В контейнере `backup-agent` поддерживаются Linux/SSH backend'ы. `local-windows` предназначен для запуска `agent.py` напрямую на Windows-хосте.

## Требования к хостам

Для Linux backend'ов:

- `tar`
- `bash`
- `split`, если включено разделение архива
- `gpg`, если включено шифрование
- `cp` для `local-linux-cp`
- `rsync` для `local-linux-rsync` и `ssh-linux-rsync`
- SSH-доступ и `scp`/`sftp`/`rsync` для соответствующих SSH backend'ов

Для Windows backend'а `robocopy-tar`:

- `robocopy`
- `tar.exe`
- PowerShell, если включено разделение архива
- Gpg4win, если включено шифрование

## Алгоритм работы

1. Пользователь через `backup.py` создает хост, конфигурацию задачи и задание.
2. `agent.py` проверяет pending-задания и cron-конфигурации.
3. Агент отменяет pending-задания для неактивных или измененных конфигураций.
4. Агент выполняет одно due-задание за раз.
5. При ошибке задание получает статус `failed`, при успехе - `success`.
6. При `success`, `failed` или `cancelled` в `end_at` записывается текущее UTC-время.

## Логи и БД

- База данных: `db/db.db`.
- Логи агента: `logs/agent.log`.
- Логи интерфейса: `logs/interface.log`.
- При `LOG_LEVEL=DEBUG` логируются SQL-запросы и результаты.
