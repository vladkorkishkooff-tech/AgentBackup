# Contributing

Thank you for helping improve AgentBackup. This project is a small backup automation tool, so contributions should prioritize correctness, clear operational behavior, and maintainability.

## Development Setup

1. Fork and clone the repository.
2. Create a branch for your change.
3. Create a virtual environment:

   ```bash
   python -m venv .venv
   . .venv/bin/activate
   ```

   On Windows PowerShell:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

4. Install dependencies:

   ```bash
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

5. Create a local environment file when running the application:

   ```bash
   cp .env.example .env
   ```

## Running Tests

Run the full test suite:

```bash
python -m unittest discover -s tests
```

Some tests are Windows-only and skip automatically on other platforms.

There is currently no configured lint or type-check command. If you introduce one, document it in this file and in `README.md`.

## Coding Style

- Keep changes focused and avoid unrelated refactors.
- Prefer standard library modules unless a dependency is clearly justified.
- Preserve the existing service and runner boundaries.
- Add or update tests for behavior changes, especially command construction, scheduling, validation, and job status transitions.
- Do not commit runtime data such as `.env`, logs, SQLite databases, backup archives, GPG files, or split archive parts.
- Keep user-facing documentation in English for OSS-facing files.

## Issues

When opening an issue, include:

- Operating system and Python version.
- Backend type, for example `local-linux-rsync` or `ssh-linux-scp`.
- Whether Docker or direct Python execution was used.
- Relevant configuration details with secrets removed.
- Logs or command output when available.

Security reports should follow `SECURITY.md` instead of public issues.

## Pull Requests

Pull requests should include:

- A concise summary of the change.
- The test command run and its result.
- Linked issue numbers when applicable.
- Notes about operational impact, migrations, or new dependencies.

Documentation-only changes do not need new tests, but they should still be reviewed for accuracy against the code.
