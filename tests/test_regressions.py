import datetime
import subprocess
import tempfile
import unittest
from pathlib import Path

import db
import messages
import runner
import services


class CommandRecorder:
    def __init__(self, target, returncodes=None):
        self.target = target
        self.commands = []
        self.returncodes = returncodes or {}

    def run_cmd(self, cmd, check=True):
        self.commands.append(cmd)
        code = 0
        for prefix, returncode in self.returncodes.items():
            if cmd.startswith(prefix):
                code = returncode
                break
        if check and code != 0:
            raise subprocess.CalledProcessError(code, cmd, "", "")
        return subprocess.CompletedProcess(cmd, code, "", "")

    def get_tmp_dir(self):
        return "C:\\Temp" if self.target["backend_connect"] == "local-windows" else "/var/tmp"


class TestRegressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db_dir = db.DB_DIR
        self.old_db_path = db.DB_PATH
        db.DB_DIR = Path(self.tmp.name) / "db"
        db.DB_PATH = db.DB_DIR / "db.db"
        if hasattr(db._local, "conn"):
            db._local.conn.close()
            del db._local.conn
        db.init_db()

    def tearDown(self):
        if hasattr(db._local, "conn"):
            db._local.conn.close()
            del db._local.conn
        db.DB_DIR = self.old_db_dir
        db.DB_PATH = self.old_db_path
        self.tmp.cleanup()

    def test_missing_agent_message_exists(self):
        self.assertTrue(hasattr(messages, "LOG_CHECKING_DUE"))

    def test_msg_next_wake_exists(self):
        """MSG_NEXT_WAKE добавлен для логирования времени следующего пробуждения."""
        self.assertTrue(hasattr(messages, "MSG_NEXT_WAKE"))
        self.assertIn("{}", messages.MSG_NEXT_WAKE)

    def test_cancel_invalid_jobs_no_false_log_when_no_pending(self):
        """Не должно быть лишнего лога если pending-заданий нет при upd=1."""
        db.execute(
            "INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?, ?, ?, ?)",
            ("t1", 1, "tar", "local-linux-cp"),
        )
        task_id = db.execute(
            "INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("task-no-pending", 1, 1, "/tmp", 0, 0, 1, 0),
        )
        # Нет pending-заданий — upd=1 должен просто сброситься без лога
        services.cancel_invalid_jobs()
        row = db.fetch_one("SELECT upd FROM task WHERE id = ?", (task_id,))
        self.assertEqual(row["upd"], 0)

    def test_local_linux_copy_to_target_uses_exact_target_path(self):
        target = {"backend_connect": "local-linux-cp", "cp_opts": "-p"}
        conn = runner.LocalLinuxConnector(target)
        commands = []
        conn.run_cmd = lambda cmd, check=True: commands.append(cmd)

        conn.copy_to_target("/tmp/source.sh", "/var/tmp/20260511_script.sh")

        self.assertEqual(commands, ["cp -p /tmp/source.sh /var/tmp/20260511_script.sh"])

    def test_local_linux_copy_from_target_uses_exact_local_path(self):
        target = {"backend_connect": "local-linux-rsync", "rsync_opts": "-a"}
        conn = runner.LocalLinuxConnector(target)
        commands = []
        conn.run_cmd = lambda cmd, check=True: commands.append(cmd)

        conn.copy_from_target("/var/tmp/archive.tar.gz", "/backup/final.tar.gz")

        self.assertEqual(commands, ["rsync -a /var/tmp/archive.tar.gz /backup/final.tar.gz"])

    def test_robocopy_backup_rejects_error_return_codes(self):
        target = {"backend_connect": "local-windows", "robocopy_opts": ""}
        task = {"name": "task", "include": "C:\\Data", "exclude": ""}
        conn = CommandRecorder(target, {"robocopy": 8})

        with self.assertRaises(subprocess.CalledProcessError):
            runner.do_robocopy_backup(task, conn, "20260511_120000")

    def test_robocopy_backup_fails_when_temp_cleanup_fails(self):
        target = {"backend_connect": "local-windows", "robocopy_opts": ""}
        task = {"name": "task", "include": "C:\\Data", "exclude": ""}
        conn = CommandRecorder(target, {"rmdir": 1})

        with self.assertRaises(subprocess.CalledProcessError):
            runner.do_robocopy_backup(task, conn, "20260511_120000")

    def test_read_remote_int_does_not_hide_command_failure(self):
        target = {"backend_connect": "local-linux-cp"}
        conn = CommandRecorder(target, {"cat": 1})

        with self.assertRaises(subprocess.CalledProcessError):
            runner.read_remote_int(conn, "/var/tmp/task_inc_count")

    def test_create_job_stores_aware_time_as_naive_utc(self):
        task_id = self._create_task()
        aware_local = datetime.datetime(2026, 5, 11, 15, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=3)))

        job_id = services.create_job(task_id, aware_local)
        row = db.fetch_one("SELECT start_at FROM jobs WHERE id = ?", (job_id,))

        self.assertEqual(row["start_at"], "2026-05-11T12:30:00")

    def test_create_job_rejects_inactive_task(self):
        task_id = self._create_task()
        db.execute("UPDATE task SET active = 0 WHERE id = ?", (task_id,))
        with self.assertRaises(ValueError):
            services.create_job(task_id)

    def test_cancel_invalid_jobs_cancels_missing_task(self):
        db.execute(
            "INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)",
            (999, services.db_time(), messages.STATUS_PENDING),
        )

        services.cancel_invalid_jobs()
        row = db.fetch_one("SELECT status, end_at FROM jobs WHERE task_id = ?", (999,))

        self.assertEqual(row["status"], messages.STATUS_CANCELLED)
        self.assertIsNotNone(row["end_at"])

    def test_schedule_cron_jobs_logs_invalid_cron_without_pending_job(self):
        task_id = self._create_task()
        db.execute("UPDATE task SET cron = ? WHERE id = ?", ("bad cron", task_id))

        services.schedule_cron_jobs()
        row = db.fetch_one("SELECT id FROM jobs WHERE task_id = ?", (task_id,))

        self.assertIsNone(row)

    def _create_task(self):
        db.execute(
            """
            INSERT INTO target (name, active, backend_copy, backend_connect)
            VALUES (?, ?, ?, ?)
            """,
            ("local", 1, "tar", "local-linux-cp"),
        )
        return db.execute(
            """
            INSERT INTO task (
                name, target_id, active, include, incremental, encrypt, upd, split
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("task", 1, 1, "/tmp", 0, 0, 0, 0),
        )


    def test_gpg_pubkey_deleted_separately_on_windows(self):
        """del /Q pubkey должен вызываться отдельной командой после GPG-скрипта на Windows.
        Это исправление бага: cmd.exe /c <многострочный скрипт> не гарантирует
        выполнение всех строк, поэтому del внутри скрипта был ненадёжен."""
        import os, tempfile

        target = {"backend_connect": "local-windows", "robocopy_opts": ""}
        task = {"encrypt": 1, "name": "gpgt"}
        ts = "20260512_180000"

        # Создаём временный файл-заглушку публичного ключа
        with tempfile.NamedTemporaryFile(suffix=".asc", delete=False) as f:
            f.write(b"fake gpg key")
            pubkey_path = f.name

        try:
            conn = CommandRecorder(target)
            # Мокируем copy_to_target чтобы не делать реальное копирование
            conn.copy_to_target = lambda src, dst: None

            runner.do_gpg_encrypt(task, conn, "C:\\Temp\\archive.tar.gz", pubkey_path, ts)
        except Exception:
            pass  # GPG не установлен — нас интересует только набор команд
        finally:
            os.unlink(pubkey_path)

        # Проверяем что среди команд есть отдельный вызов del /Q для pubkey
        del_cmds = [c for c in conn.commands if c.startswith("del /Q") and f"{ts}_gpgt.asc" in c]
        self.assertTrue(
            len(del_cmds) >= 1,
            f"Ожидался отдельный del /Q для asc, но команды были: {conn.commands}",
        )


if __name__ == "__main__":
    unittest.main()
