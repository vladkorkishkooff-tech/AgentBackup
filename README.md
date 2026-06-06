# AgentBackup

AgentBackup is a Python backup automation tool for creating local and remote file backups from an interactive console interface and a separate worker process. It stores backup targets, task definitions, schedules, and job state in SQLite, then lets the agent execute pending work independently from the UI.

The project is intended for maintainers, homelab operators, and small teams that need a reproducible backup runner they can inspect, self-host, and adapt. It is not a managed backup service and does not claim production adoption.

## Why Use It

- Keep backup definitions in a local SQLite database instead of one-off shell scripts.
- Run the interface and worker separately so scheduled jobs can continue without an open console session.
- Support Linux, Windows, and SSH-based copy workflows with optional archive encryption and splitting.
- Use Docker for Linux/SSH deployments while keeping direct Windows execution available for `robocopy` workflows.

## Supported Platforms And Backends

AgentBackup is a plain Python project. CI targets Python 3.9, 3.10, 3.11, 3.12, and 3.13. The current local validation for this update also passed on Python 3.14.3, but 3.14 is not part of the required CI matrix.

Supported connection backends:

- `local-linux-cp`: local Linux copy through `cp`.
- `local-linux-rsync`: local Linux copy through `rsync`.
- `local-windows`: local Windows backup through `robocopy` and `tar.exe`.
- `ssh-linux-scp`: remote Linux backup over SSH and `scp`.
- `ssh-linux-sftp`: remote Linux backup over SSH and `sftp`.
- `ssh-linux-rsync`: remote Linux backup over SSH and `rsync`.

Supported archive backends:

- `tar`: Linux local or remote archive creation.
- `robocopy-tar`: Windows local copy with `robocopy`, then archive creation with `tar.exe`.

Docker images are Linux-based and are intended for Linux local paths and SSH targets. The `local-windows` backend is intended for running `agent.py` directly on a Windows host.

## Architecture

- `backup.py`: interactive console interface for managing hosts, backup task configurations, jobs, scripts, SSH keys, and local backup copies.
- `agent.py`: worker process that polls SQLite for due jobs, schedules cron-based jobs, validates pending work, and runs one due backup at a time.
- `db.py`: SQLite connection management, WAL mode, schema initialization, and query helpers.
- `services.py`: service layer for targets, tasks, jobs, scripts, SSH keys, cron scheduling, validation, and job status transitions.
- `runner.py`: command execution layer for copy, archive, encryption, split, cleanup, and connector-specific behavior.
- `config.py`: `.env` loading, runtime settings, timezone configuration, and logging setup.
- `validators.py`: input validation for hosts, tasks, scripts, and keys.
- `messages.py`: shared statuses, labels, and user-facing messages.

The interface does not perform backups directly. It writes configuration and job records to SQLite. The agent reads pending or scheduled jobs, claims one due job, executes it through the service and runner layers, and records `success`, `failed`, or `cancelled` state.

## Core Features

- Local backups on Linux and Windows.
- Remote Linux backups over SSH.
- Copy support for `rsync`, `scp`, `sftp`, `cp`, and `robocopy`.
- Archive creation with `tar` or `tar.exe`.
- Cron scheduling through `croniter`.
- Incremental Linux archives with `tar --listed-incremental`.
- GPG archive encryption using a configured public key file.
- Archive splitting into numbered `.part000`, `.part001`, and later files.
- Pre-backup and post-backup scripts.
- SQLite state with WAL mode.
- Docker images for the console interface and background agent.
- Disk usage threshold guard before agent execution.

Archive names follow this pattern:

```text
YYYYMMDD_HHMMSS_taskname[_incN].tar.gz[.gpg][.partNNN]
```

## Requirements

Base requirements:

- Python 3.9 or newer.
- Dependencies from `requirements.txt`.

Linux target requirements depend on the configured backend:

- `tar`
- `bash`
- `split` when archive splitting is enabled
- `gpg` when encryption is enabled
- `cp` for `local-linux-cp`
- `rsync` for `local-linux-rsync` and `ssh-linux-rsync`
- SSH access plus `scp`, `sftp`, or `rsync` for remote SSH backends

Windows `local-windows` requirements:

- `robocopy`
- `tar.exe`
- PowerShell when archive splitting is enabled
- Gpg4win when encryption is enabled

## Quick Start Without Docker

1. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   . .venv/bin/activate
   ```

   On Windows PowerShell:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install dependencies:

   ```bash
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

3. Create local configuration:

   ```bash
   cp .env.example .env
   ```

   On Windows PowerShell:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Start the interface:

   ```bash
   python backup.py
   ```

5. In a second terminal, start the agent:

   ```bash
   python agent.py
   ```

For a single agent pass:

```bash
AGENT_MODE=ONETIME python agent.py
```

Or with CLI options:

```bash
python agent.py --mode ONETIME --poll-interval 120
```

## Quick Start With Docker

1. Create `.env`:

   ```bash
   cp .env.example .env
   ```

2. Review `docker-compose.yml` and adjust volume mounts for your database, logs, SSH keys, scripts, GPG public key, source paths, and backup destination.

3. Build and start the agent:

   ```bash
   docker compose build
   docker compose up -d backup-agent
   ```

4. Run the interactive interface:

   ```bash
   docker compose run --rm backup-interface
   ```

The Docker agent supports Linux local paths and SSH backends. For Windows `robocopy` backups, install dependencies on the Windows host and run `python agent.py` directly.

## Configuration

Configuration is loaded from environment variables and, when present, a local `.env` file in the project root. Start from `.env.example`:

```env
LOG_LEVEL=INFO
DEFAULT_BACKUP_DIR=/app/backup
BACKUP_DISK_USED_THRESHOLD=90
AGENT_MODE=POLL
AGENT_POLL_INTERVAL_SECONDS=120
TZ=Europe/Moscow
```

Important settings:

- `LOG_LEVEL`: Python logging level. Use `INFO` for normal operation and `DEBUG` for SQL/query-level troubleshooting.
- `DEFAULT_BACKUP_DIR`: destination directory for downloaded backup archives when a task does not override it.
- `BACKUP_DISK_USED_THRESHOLD`: disk usage percentage that stops agent work when exceeded. Empty, absent, or `0` disables the guard.
- `AGENT_MODE`: `POLL` for a long-running worker or `ONETIME` for one pass.
- `AGENT_POLL_INTERVAL_SECONDS`: delay between polling cycles in `POLL` mode.
- `TZ`: timezone used by the interface and cron scheduling. Job timestamps are stored in SQLite as UTC.

Runtime files:

- SQLite database: `db/db.db`.
- Agent logs: `logs/agent.log`.
- Interface logs: `logs/interface.log`.
- Default local backup output: `backup/`.

## Example Workflows

### Local Linux Directory Backup

1. Create a host with `backend_copy=tar` and `backend_connect=local-linux-cp` or `local-linux-rsync`.
2. Create a task with `include=/srv/app-data`.
3. Optionally set `exclude=/srv/app-data/cache;/srv/app-data/tmp`.
4. Create a one-time job or add a cron expression such as `0 2 * * *`.
5. Run `python agent.py` or keep the Docker agent running.

### Remote Linux Backup Over SSH

1. Add an SSH key record that points to a readable private key.
2. Create a host with `backend_copy=tar` and `backend_connect=ssh-linux-rsync`, `ssh-linux-scp`, or `ssh-linux-sftp`.
3. Enter the remote host, user, port, SSH key, and optional backend flags.
4. Create a task with remote include paths.
5. Run the agent. The archive is created on the remote host, downloaded to the configured backup directory, and then removed from the remote temporary path after successful download.

### Windows Local Backup

1. Run the project directly on the Windows host.
2. Create a host with `backend_copy=robocopy-tar` and `backend_connect=local-windows`.
3. Create a task with a Windows include path such as `C:\Data`.
4. Run `python agent.py`. `robocopy` stages files, `tar.exe` creates the archive, and the archive is copied into the configured backup directory.

### Encrypted And Split Archives

1. Add a task and enable encryption.
2. Set `gpg_key` to a GPG public key file path available to the agent.
3. Enable splitting and set the part size in MB.
4. The agent creates `.tar.gz.gpg.partNNN` files and downloads each part.

## Tests

Install dependencies, then run:

```bash
python -m unittest discover -s tests
```

The test suite uses the standard library `unittest` runner. Some smoke tests are Windows-only and are skipped automatically on non-Windows systems or when required host tools are missing.

No separate lint or type-check command is currently configured.

## Security Notes

- Treat this project as a local automation tool. It runs shell commands, SSH commands, `robocopy`, `tar`, `gpg`, and user-configured pre/post scripts.
- Only trusted users should be able to edit `.env`, SQLite data, scripts, SSH key paths, GPG key paths, Docker volume mounts, and task definitions.
- Keep private SSH keys outside the repository. Mount or reference them with least-privilege file permissions.
- The SSH connector uses batch mode and `StrictHostKeyChecking=accept-new`. Review this behavior before using the tool in environments with strict host key pinning requirements.
- GPG encryption uses a configured public key file. Validate that the public key belongs to the intended recipient before relying on encrypted archives.
- The tool does not provide secret management, role-based access control, backup immutability, malware scanning, remote attestation, or restore verification workflows.
- Test restores regularly. A successful backup job only means the archive was created and downloaded according to the configured workflow.

## Operational Limitations

- SQLite is local state, not a distributed job queue.
- The agent processes one due job at a time.
- Remote temporary files are cleaned up after successful download; failed jobs may leave temporary files for investigation or manual cleanup.
- Cron scheduling is best suited for simple periodic jobs and is evaluated by the running agent.
- Windows support depends on host-provided `robocopy`, `tar.exe`, PowerShell, and optional Gpg4win.
- Docker support is Linux-oriented and does not provide Windows `robocopy` execution.

## Roadmap

- Add restore workflow documentation and restore smoke tests.
- Add optional linting and formatting commands.
- Add structured configuration examples for common backends.
- Add more CI coverage for Windows and Linux command construction.
- Add backup verification metadata such as checksums and manifest files.
- Improve English localization of the interactive console messages.

## Contributing

Contributions are welcome when they keep the project practical and maintainable. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening an issue or pull request.

Good first contribution areas include tests, documentation, setup improvements, security hardening, and small backend fixes with regression coverage.

## License

AgentBackup is released under the MIT License. See [LICENSE](LICENSE).
