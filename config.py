import os
import logging
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).resolve().parent

# Environment configurations
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
DEFAULT_BACKUP_DIR = os.getenv("DEFAULT_BACKUP_DIR", "backup")
BACKUP_DISK_USED_THRESHOLD = int(os.getenv("BACKUP_DISK_USED_THRESHOLD", "90"))
AGENT_MODE = os.getenv("AGENT_MODE", "POLL").upper()
AGENT_POLL_INTERVAL_SECONDS = int(os.getenv("AGENT_POLL_INTERVAL_SECONDS", "120"))
TZ = os.getenv("TZ", "UTC")

# Setup logging
def setup_logging(name: str, log_file: str):
    logger = logging.getLogger(name)
    logger.setLevel(LOG_LEVEL)
    logger.propagate = False

    if logger.handlers:
        return logger
    
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # Console handler
    ch = logging.StreamHandler()
    ch.setFormatter(formatter)
    logger.addHandler(ch)
    
    # File handler
    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(exist_ok=True)
    fh = logging.FileHandler(log_dir / log_file, encoding="utf-8")
    fh.setFormatter(formatter)
    logger.addHandler(fh)
    
    return logger
