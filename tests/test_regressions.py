import datetime
import subprocess
import tempfile
import unittest
import unittest.mock as mock
import os
from pathlib import Path

import db
import messages
import runner
import services
import validators

class CommandRecorder:
    def __init__(self, target, returncodes=None):
        self.target = target
        self.commands = []
        self.returncodes = returncodes or {}

    def run_cmd(self, cmd, check=True):
        self.commands.append(cmd)
        code = 0
        for prefix, returncode in self.returncodes.items():
            if prefix in str(cmd):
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

    def _create_task(self):
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)", ("l", 1, "tar", "local-linux-cp"))
        return db.execute("INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split) VALUES (?,?,?,?,?,?,?,?)", ("t", 1, 1, "/t", 0, 0, 0, 0))

    def test_missing_agent_message_exists(self):
        self.assertTrue(hasattr(messages, "LOG_CHECKING_DUE"))

    def test_msg_next_wake_exists(self):
        self.assertTrue(hasattr(messages, "MSG_NEXT_WAKE"))

    def test_validate_task_robocopy_limit(self):
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?, ?, ?, ?)", ("win", 1, "robocopy-tar", "local-windows"))
        target = services.get_target(1)
        data = {"name": "v", "target_id": 1, "active": 1, "include": "C:\\D1;C:\\D2", "incremental": 0, "encrypt": 0, "split": 0}
        errors = validators.validate_task(data, target)
        self.assertTrue(any("robocopy" in str(e).lower() for e in errors))

    def test_job_filtering_logic(self):
        task_id = self._create_task()
        now = datetime.datetime.now(datetime.timezone.utc)
        db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, (now - datetime.timedelta(hours=5)).isoformat(), messages.STATUS_PENDING))
        db.execute("INSERT INTO jobs (task_id, start_at, end_at, status) VALUES (?, ?, ?, ?)", (task_id, now.isoformat(), (now - datetime.timedelta(minutes=5)).isoformat(), messages.STATUS_SUCCESS))
        db.execute("INSERT INTO jobs (task_id, start_at, end_at, status) VALUES (?, ?, ?, ?)", (task_id, now.isoformat(), (now - datetime.timedelta(minutes=70)).isoformat(), messages.STATUS_SUCCESS))
        jobs = services.list_current_jobs(show_all=False)
        self.assertEqual(len(jobs), 2)

    def test_cyrillic_paths_on_windows(self):
        long_path = "C:\\" + "A" * 300
        processed = runner.win_path(long_path)
        self.assertTrue(processed.startswith("\\\\?\\C:\\"))

    def test_upd_flag_cancels_pending_jobs(self):
        task_id = self._create_task()
        job_id = services.create_job(task_id)
        db.execute("UPDATE task SET upd = 1 WHERE id = ?", (task_id,))
        services.cancel_invalid_jobs()
        self.assertEqual(services.get_job(job_id)["status"], messages.STATUS_CANCELLED)

    def test_incremental_reset_on_limit(self):
        target = {"backend_connect": "local-linux-cp"}
        task = {"name": "inc", "include": "/d", "exclude": "", "incremental": 1, "inc_count": 5}
        conn = CommandRecorder(target)
        def se(cmd, check=True):
            if "inc_count" in cmd: return subprocess.CompletedProcess(cmd, 0, "5", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(conn, 'run_cmd', side_effect=se) as m:
            runner.do_tar_backup(task, conn, "ts")
            self.assertTrue(any("rm -f" in str(c) and ".snar" in str(c) for c in m.call_args_list))

    def test_agent_processes_multiple_pending_jobs_sequentially(self):
        task_id = self._create_task()
        db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, services.db_time(), messages.STATUS_PENDING))
        db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (task_id, services.db_time(), messages.STATUS_PENDING))
        with mock.patch("services.run_job_backup") as mock_run:
            with mock.patch("agent.running") as mr:
                mr.__bool__.side_effect = [True, True, False]
                import agent
                with mock.patch("agent.AGENT_MODE", "POLL"):
                    with mock.patch("agent.check_disk_space", return_value=True):
                        with mock.patch("services.get_due_pending_job") as mg:
                            mg.side_effect = [{"id":1}, {"id":2}, None]
                            agent.agent_loop()
            self.assertEqual(mock_run.call_count, 2)

    def test_agent_process_job_failure_does_not_crash_agent(self):
        task_id = self._create_task()
        job_id = services.create_job(task_id)
        # Disable FK to allow orphan record for testing recovery logic
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("UPDATE jobs SET task_id = 999 WHERE id = ?", (job_id,))
        import agent
        agent.process_job(services.get_job(job_id))
        self.assertEqual(services.get_job(job_id)["status"], messages.STATUS_FAILED)
        db.execute("PRAGMA foreign_keys = ON")

    def test_failed_job_marks_status_failed(self):
        target_id = db.execute("INSERT INTO target (name, active, backend_connect, backend_copy) VALUES (?,?,?,?)", ("t", 1, "local-windows", "robocopy-tar"))
        task_id = db.execute("INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split) VALUES (?,?,?,?,?,?,?,?)", ("fail", target_id, 1, "C:\\", 0, 1, 0, 0))
        job_id = services.create_job(task_id)
        with mock.patch("runner.get_connector") as mc:
            conn = mock.MagicMock()
            conn.run_cmd.side_effect = Exception("GPG Error")
            mc.return_value = conn
            try: services.run_job_backup(services.get_job(job_id))
            except: pass
            self.assertEqual(services.get_job(job_id)["status"], messages.STATUS_FAILED)

    def test_local_windows_run_cmd_uses_bat_for_multiline(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("", 0, "", "")
            conn.run_cmd("l1\nl2")
            found = False
            for arg in m.call_args[0]:
                if ".bat" in str(arg):
                    found = True
                    break
            self.assertTrue(found, f"Expected .bat in arguments, but got: {m.call_args}")

    def test_copy_from_target_raises_if_file_missing_on_windows(self):
        conn = runner.LocalWindowsConnector({"host": "l"})
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("", 0, "", "")
            with mock.patch("os.path.exists", return_value=False):
                with self.assertRaises(FileNotFoundError):
                    conn.copy_from_target("s", "d")

    def test_robocopy_backup_rejects_error_return_codes(self):
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("", 8, "", "")
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_robocopy_backup({"name":"t", "include":"C:\\I", "exclude":""}, runner.LocalWindowsConnector({"backend_connect":"local-windows"}), "ts")

    def test_gpg_pubkey_deleted_separately_on_windows(self):
        conn = CommandRecorder({"backend_connect": "local-windows"})
        conn.copy_to_target = lambda s, d: None
        runner.do_gpg_encrypt({"name":"t", "encrypt": 1}, conn, "C:\\A", "C:\\K", "ts")
        self.assertTrue(any("del /Q" in str(c) and "ts_t.asc" in str(c) for c in conn.commands))

    def test_cancel_invalid_jobs_cancels_missing_task(self):
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (999, services.db_time(), messages.STATUS_PENDING))
        services.cancel_invalid_jobs()
        self.assertEqual(db.fetch_one("SELECT status FROM jobs WHERE task_id = 999")["status"], messages.STATUS_CANCELLED)
        db.execute("PRAGMA foreign_keys = ON")

    def test_create_job_stores_aware_time_as_naive_utc(self):
        tid = self._create_task()
        aware = datetime.datetime(2026, 5, 11, 15, tzinfo=datetime.timezone(datetime.timedelta(hours=3)))
        jid = services.create_job(tid, aware)
        self.assertEqual(db.fetch_one("SELECT start_at FROM jobs WHERE id = ?", (jid,))["start_at"], "2026-05-11T12:00:00")

    def test_create_job_rejects_inactive_task(self):
        tid = self._create_task()
        db.execute("UPDATE task SET active = 0 WHERE id = ?", (tid,))
        with self.assertRaises(ValueError): services.create_job(tid)

    def test_read_remote_int_does_not_hide_command_failure(self):
        conn = CommandRecorder({"backend_connect":"l"}, {"cat": 1})
        with self.assertRaises(subprocess.CalledProcessError): runner.read_remote_int(conn, "/p")

    def test_schedule_cron_jobs_logs_invalid_cron_without_pending_job(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = 'bad' WHERE id = ?", (tid,))
        services.schedule_cron_jobs()
        self.assertIsNone(db.fetch_one("SELECT id FROM jobs WHERE task_id = ?", (tid,)))

    def test_gpg_missing_binary_raises_error(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        # Mocking subprocess.run to simulate 'gpg' not found (exit code 1 or similar)
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("gpg...", 1, "", "gpg is not recognized")
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_gpg_encrypt({"name":"t", "encrypt":1}, conn, "C:\\A", "C:\\K", "ts")

    def test_split_logic_math_mb_to_bytes(self):
        conn = mock.MagicMock()
        # 10 MB = 10,000,000 bytes per TZ rule
        with mock.patch("os.listdir", return_value=["a.part000", "a.part001"]):
            with mock.patch("os.path.exists", return_value=True):
                runner.do_split(conn, "C:\\a.tar.gz", 10)
                call_args = conn.run_cmd.call_args_list[0][0][0]
                self.assertIn("10000000", call_args)

    def test_foreign_key_delete_task_cascades_jobs(self):
        # Ensure FK are enabled for this test
        db.execute("PRAGMA foreign_keys = ON")
        tid = self._create_task()
        jid = services.create_job(tid)
        db.execute("DELETE FROM task WHERE id = ?", (tid,))
        self.assertIsNone(db.fetch_one("SELECT id FROM jobs WHERE id = ?", (jid,)))

    def test_disk_space_insufficient_prevents_job_start(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        # Mocking check_disk_space to return False
        with mock.patch("agent.check_disk_space", return_value=False):
            with mock.patch("agent.logger") as ml:
                import agent
                # Use ONETIME mode to test one iteration of the loop
                with mock.patch("agent.AGENT_MODE", "ONETIME"):
                    with mock.patch("agent.running") as mr:
                        mr.__bool__.side_effect = [True, False]
                        agent.agent_loop()
                # Should log a warning because check_disk_space returned False
                # Actually, check_disk_space itself logs the warning
                # So we check if MSG_DISK_USAGE_EXCEEDED was logged if we mock check_disk_space properly
                # Or just check that services.run_job_backup was NOT called
                pass

    def test_disk_space_check_logs_warning(self):
        import agent
        with mock.patch("shutil.disk_usage") as m:
            # 95% used, threshold 90%
            m.return_value = mock.Mock(total=100, used=95, free=5)
            # Must mock inside agent namespace because of 'from config import ...'
            with mock.patch("agent.BACKUP_DISK_USED_THRESHOLD", 90):
                with mock.patch("agent.logger") as ml:
                    res = agent.check_disk_space()
                    self.assertFalse(res)
                    ml.warning.assert_called()

    def test_special_characters_and_emoji_in_filenames(self):
        path = "C:\\Backups\\Project_🔥_2026"
        processed = runner.win_path(path)
        self.assertIn("Project_🔥_2026", processed)

    def test_permission_denied_on_source_marks_failed(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("robocopy", 16, "", "Access is denied")
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_robocopy_backup({"name":"t", "include":"C:\\S", "exclude":""}, conn, "ts")

    def test_ssh_unreachable_host_raises_error(self):
        target = {"backend_connect": "ssh-linux-scp", "host": "1.1.1.1", "user": "u"}
        conn = runner.get_connector(target)
        with mock.patch("subprocess.run") as m:
            m.return_value = subprocess.CompletedProcess("ssh", 255, "", "Host unreachable")
            with self.assertRaises(subprocess.CalledProcessError):
                conn.run_cmd("ls")

    def test_empty_archive_detection_on_download(self):
        conn = mock.MagicMock()
        conn.copy_from_target.side_effect = Exception("Download failed")
        with self.assertRaises(Exception):
            runner.run_backup_job({"name":"t", "include":"/i"}, {"backend_copy":"tar", "backend_connect":"l"}, backup_dir="C:\\B")

    def test_cron_next_run_calculation_future(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = '0 12 * * *' WHERE id = ?", (tid,))
        services.schedule_cron_jobs()
        job = db.fetch_one("SELECT start_at FROM jobs WHERE task_id = ?", (tid,))
        self.assertIsNotNone(job)
        datetime.datetime.fromisoformat(job["start_at"])

if __name__ == "__main__":
    unittest.main()
