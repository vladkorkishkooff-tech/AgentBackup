import os
import sys
import logging
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).resolve().parent

def _strip_inline_comment(value: str) -> str:
    in_single = False
    in_double = False
    result = []
    for char in value:
        if char == "'" and not in_double:
            in_single = not in_single
        elif char == '"' and not in_single:
            in_double = not in_double
        elif char == "#" and not in_single and not in_double:
            break
        result.append(char)
    return "".join(result).strip()

def _load_env_file():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = _strip_inline_comment(value).strip('"').strip("'")
            if key:
                os.environ.setdefault(key, value)

_load_env_file()

# Environment configurations
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
DEFAULT_BACKUP_DIR = os.getenv("DEFAULT_BACKUP_DIR", str(BASE_DIR / "backup"))
_raw_disk = os.getenv("BACKUP_DISK_USED_THRESHOLD")
if _raw_disk is None or str(_raw_disk).strip() == "":
    BACKUP_DISK_USED_THRESHOLD = 0
else:
    BACKUP_DISK_USED_THRESHOLD = int(str(_raw_disk).strip())
AGENT_MODE = os.getenv("AGENT_MODE", "POLL").upper()
AGENT_POLL_INTERVAL_SECONDS = int(os.getenv("AGENT_POLL_INTERVAL_SECONDS", "120"))
TZ = os.getenv("TZ", "UTC")

# Setup logging
def setup_logging(name: str, log_file: str):
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass

    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)
    logger.propagate = False

    if logger.handlers:
        return logger

    formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")

    ch = logging.StreamHandler(stream=sys.stdout)
    ch.setFormatter(formatter)
    logger.addHandler(ch)

    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    fh = logging.FileHandler(log_dir / log_file, encoding="utf-8")
    fh.setFormatter(formatter)
    logger.addHandler(fh)

    return logger
