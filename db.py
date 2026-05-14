import sqlite3
import threading
import logging
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_DIR = BASE_DIR / "db"
DB_PATH = DB_DIR / "db.db"

_local = threading.local()

def _get_logger():
    # SQL вызывается и интерфейсом, и агентом. Берем активный логгер приложения,
    # чтобы DEBUG-запросы попадали в правильный файл логов.
    for base_name in ("backup", "agent"):
        base_logger = logging.getLogger(base_name)
        if base_logger.handlers:
            return logging.getLogger(f"{base_name}.db")
    return logging.getLogger("db")

def get_connection():
    if not hasattr(_local, "conn"):
        DB_DIR.mkdir(exist_ok=True)
        _local.conn = sqlite3.connect(DB_PATH)
        _local.conn.row_factory = sqlite3.Row
        _local.conn.execute("PRAGMA journal_mode=WAL;")
    return _local.conn

def init_db():
    conn = get_connection()
    cursor = conn.cursor()
    
    # Task table first
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS "task" (
        "id" INTEGER NOT NULL UNIQUE,
        "name" TEXT NOT NULL UNIQUE,
        "description" TEXT,
        "target_id" INTEGER NOT NULL,
        "active" BOOLEAN NOT NULL,
        "pre_script_id" INTEGER,
        "post_script_id" INTEGER,
        "cron" TEXT,
        "include" TEXT NOT NULL,
        "exclude" TEXT,
        "incremental" BOOLEAN NOT NULL,
        "inc_count" INTEGER,
        "encrypt" BOOLEAN NOT NULL,
        "gpg_key" TEXT,
        "upd" BOOLEAN NOT NULL,
        "backup_dir" TEXT,
        "split" BOOLEAN NOT NULL,
        "split_size_mb10" INTEGER,
        PRIMARY KEY("id")
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS "jobs" (
        "id" INTEGER NOT NULL UNIQUE,
        "task_id" INTEGER NOT NULL,
        "start_at" TIMESTAMP NOT NULL,
        "status" TEXT NOT NULL CHECK("status" IN ('pending', 'processing', 'success', 'failed', 'cancelled')),
        "end_at" TIMESTAMP,
        PRIMARY KEY("id")
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS "target" (
        "id" INTEGER NOT NULL UNIQUE,
        "name" TEXT NOT NULL UNIQUE,
        "description" TEXT,
        "host" TEXT,
        "user" TEXT,
        "port" INTEGER CHECK("port" IS NULL OR ("port" > 0 AND "port" <= 65535)),
        "ssh_key_id" INTEGER,
        "active" BOOLEAN NOT NULL,
        "backend_copy" TEXT NOT NULL CHECK("backend_copy" IN ('tar', 'robocopy-tar')),
        "backend_connect" TEXT NOT NULL CHECK("backend_connect" IN ('local-windows','local-linux-cp','local-linux-rsync','ssh-linux-scp','ssh-linux-sftp','ssh-linux-rsync')),
        "ssh_opts" TEXT,
        "rsync_opts" TEXT,
        "sftp_opts" TEXT,
        "scp_opts" TEXT,
        "cp_opts" TEXT,
        "robocopy_opts" TEXT,
        PRIMARY KEY("id")
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS "script" (
        "id" INTEGER NOT NULL UNIQUE,
        "name" TEXT NOT NULL UNIQUE,
        "description" TEXT,
        "path" TEXT NOT NULL,
        PRIMARY KEY("id")
    );
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS "ssh_key" (
        "id" INTEGER NOT NULL UNIQUE,
        "name" TEXT NOT NULL UNIQUE,
        "description" TEXT,
        "path" TEXT NOT NULL,
        PRIMARY KEY("id")
    );
    """)
    
    conn.commit()

def fetch_all(query: str, params: tuple = ()):
    conn = get_connection()
    cursor = conn.cursor()
    logger = _get_logger()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL FETCH_ALL] {query} | PARAMS: {params}")
    cursor.execute(query, params)
    res = cursor.fetchall()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL FETCH_ALL] Returned {len(res)} rows")
        logger.debug(f"[SQL FETCH_ALL] Results: {[dict(row) for row in res]}")
    return res

def fetch_one(query: str, params: tuple = ()):
    conn = get_connection()
    cursor = conn.cursor()
    logger = _get_logger()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL FETCH_ONE] {query} | PARAMS: {params}")
    cursor.execute(query, params)
    res = cursor.fetchone()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL FETCH_ONE] Returned {'1 row' if res else 'None'}")
        logger.debug(f"[SQL FETCH_ONE] Result: {dict(res) if res else None}")
    return res

def execute(query: str, params: tuple = ()) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    logger = _get_logger()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL EXECUTE] {query} | PARAMS: {params}")
    cursor.execute(query, params)
    conn.commit()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL EXECUTE] Last row ID: {cursor.lastrowid}")
    return cursor.lastrowid

def execute_rowcount(query: str, params: tuple = ()) -> int:
    conn = get_connection()
    cursor = conn.cursor()
    logger = _get_logger()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL EXECUTE_ROWCOUNT] {query} | PARAMS: {params}")
    cursor.execute(query, params)
    conn.commit()
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(f"[SQL EXECUTE_ROWCOUNT] Affected rows: {cursor.rowcount}")
    return cursor.rowcount
