import datetime
import subprocess
import tempfile
import unittest
import unittest.mock as mock
import os
from pathlib import Path

import db
import backup
import messages
import runner
import services
import validators

class CommandRecorder:
    def __init__(self, target, returncodes=None):
        self.target = target
        self.commands = []
        self.returncodes = returncodes or {}

    def run_cmd(self, cmd, check=True, success_codes=None):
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

    def copy_to_target(self, local_path, remote_path):
        self.commands.append(f"COPY {local_path} {remote_path}")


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

    # ==================== Существующие тесты (адаптированы под Popen) ====================

    def test_missing_agent_message_exists(self):
        self.assertTrue(hasattr(messages, "LOG_CHECKING_DUE"))

    def test_msg_next_wake_exists(self):
        self.assertTrue(hasattr(messages, "MSG_NEXT_WAKE"))

    def test_positive_int_input_uses_default_on_blank(self):
        self.assertEqual(backup.parse_positive_int_input("", default=5), 5)
        self.assertEqual(backup.parse_positive_int_input("   ", default=1000), 1000)
        self.assertEqual(backup.parse_positive_int_input("7", default=5), 7)
        self.assertEqual(backup.parse_positive_int_input("bad", default=5), "bad")

    def test_table_window_slices_wide_rows(self):
        lines = backup.build_table_lines(["id", "wide"], [[1, "abcdefghijklmnopqrstuvwxyz" * 3]])

        visible, offset, total_width, viewport_width = backup.table_window(lines, scroll_offset=10, viewport_width=20)

        self.assertEqual(offset, 10)
        self.assertEqual(viewport_width, 40)
        self.assertGreater(total_width, 40)
        self.assertTrue(all(len(line) <= 40 for line in visible))

    def test_table_scroll_choice_changes_offset(self):
        state = {"offset": 40, "step": 20, "can_left": True, "can_right": True}

        self.assertEqual(backup.apply_table_scroll_choice("<", state), 20)
        self.assertEqual(backup.apply_table_scroll_choice(">", state), 60)
        self.assertIsNone(backup.apply_table_scroll_choice("1", state))

    def test_add_task_blank_increment_and_split_defaults_are_saved(self):
        target_id = services.create_target({
            "name": "local",
            "active": 1,
            "backend_copy": "tar",
            "backend_connect": "local-linux-cp",
        })
        inputs = iter([
            "task-defaults",
            "",
            str(target_id),
            "",
            "",
            "/tmp/source",
            "",
            "y",
            "",
            "n",
            "",
            "y",
            "",
            "y",
        ])

        with mock.patch("builtins.input", side_effect=lambda _prompt="": next(inputs)), \
             mock.patch.object(backup, "wait_enter", return_value=None):
            backup.add_task()

        task = services.get_task(1)
        self.assertEqual(task["inc_count"], 5)
        self.assertEqual(task["split_size_mb10"], 1000)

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

    @unittest.skipUnless(os.name == "nt", "Windows only test")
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

    def test_agent_onetime_processes_all_due_pending_jobs(self):
        task_id = self._create_task()
        job1 = services.create_job(task_id)
        job2 = services.create_job(task_id)
        import agent
        processed = []
        def finish_job(job):
            processed.append(job["id"])
            db.execute(
                "UPDATE jobs SET status = ?, end_at = ? WHERE id = ?",
                (messages.STATUS_SUCCESS, services.db_time(), job["id"]),
            )
        with mock.patch("agent.AGENT_MODE", "ONETIME"):
            with mock.patch("agent.check_disk_space", return_value=True):
                with mock.patch("agent.process_job", side_effect=finish_job):
                    agent.agent_loop()
        self.assertEqual(processed, [job1, job2])

    def test_agent_rejects_non_positive_poll_interval(self):
        import agent
        with self.assertRaises(SystemExit):
            agent.configure_from_args(["--mode", "ONETIME", "--poll-interval", "0"])

    def test_agent_process_job_failure_does_not_crash_agent(self):
        task_id = self._create_task()
        job_id = services.create_job(task_id)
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

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_local_windows_run_cmd_uses_bat_for_multiline(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        with mock.patch("subprocess.Popen", return_value=proc_mock) as m:
            conn.run_cmd("l1\nl2")
            found = False
            for call_obj in m.call_args_list:
                args, _ = call_obj
                if ".bat" in str(args[0]):
                    found = True
                    break
            self.assertTrue(found, f"Expected .bat in arguments, but got: {m.call_args_list}")

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_copy_from_target_raises_if_file_missing_on_windows(self):
        conn = runner.LocalWindowsConnector({"host": "l"})
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            with mock.patch("os.path.exists", return_value=False):
                with self.assertRaises(FileNotFoundError):
                    conn.copy_from_target("s", "d")

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_robocopy_backup_rejects_error_return_codes(self):
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 8
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_robocopy_backup({"name":"t", "include":"C:\\I", "exclude":""}, runner.LocalWindowsConnector({"backend_connect":"local-windows"}), "ts")

    def test_robocopy_backup_does_not_create_windows_temp_dir_on_linux(self):
        if os.name == "nt":
            self.skipTest("Проверка актуальна только для Linux/Docker окружения")
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        with tempfile.TemporaryDirectory() as tmp:
            previous_cwd = os.getcwd()
            try:
                os.chdir(tmp)
                with mock.patch.object(conn, "run_cmd", side_effect=FileNotFoundError("robocopy")):
                    with self.assertRaises(FileNotFoundError):
                        runner.do_robocopy_backup({"name": "t", "include": "C:\\I", "exclude": ""}, conn, "ts")
                self.assertFalse((Path(tmp) / "C:\\Windows\\Temp").exists())
            finally:
                os.chdir(previous_cwd)

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_robocopy_backup_uses_xf_for_file_exclude(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        commands = []
        def fake_run(cmd, **kwargs):
            commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            excl = src / "skip.txt"
            excl.write_text("skip", encoding="utf-8")
            with mock.patch.object(conn, "run_cmd", side_effect=fake_run):
                runner.do_robocopy_backup({"name":"t", "include":str(src), "exclude":str(excl)}, conn, "ts")
        self.assertTrue(any("/XF" in cmd and "skip.txt" in cmd for cmd in commands))

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_gpg_pubkey_deleted_separately_on_windows(self):
        conn = CommandRecorder({"backend_connect": "local-windows"})
        runner.do_gpg_encrypt({"name":"t", "encrypt": 1}, conn, "C:\\A", "C:\\K", "ts")
        self.assertTrue(any("del /Q" in str(c) and "ts_t.asc" in str(c) for c in conn.commands))

    @unittest.skipUnless(os.name == "nt", "Windows only test")
    def test_gpg_encrypt_uses_explicit_output_and_verifies_windows(self):
        conn = CommandRecorder({"backend_connect": "local-windows"})
        result = runner.do_gpg_encrypt({"name":"t", "encrypt": 1}, conn, "C:\\Temp\\a.tar.gz", "C:\\K", "ts")
        self.assertEqual(result, "C:\\Temp\\a.tar.gz.gpg")
        self.assertTrue(any(" --output " in str(c) and "a.tar.gz.gpg" in str(c) for c in conn.commands))
        self.assertTrue(any(str(c).startswith("if not exist") and "a.tar.gz.gpg" in str(c) for c in conn.commands))

    def test_gpg_encrypt_uses_explicit_output_and_verifies_linux(self):
        conn = CommandRecorder({"backend_connect": "local-linux-cp"})
        result = runner.do_gpg_encrypt({"name":"t", "encrypt": 1}, conn, "/tmp/a.tar.gz", "/k", "ts")
        self.assertEqual(result, "/tmp/a.tar.gz.gpg")
        self.assertTrue(any("--output /tmp/a.tar.gz.gpg" in str(c) for c in conn.commands))
        self.assertTrue(any(str(c) == "test -f /tmp/a.tar.gz.gpg" for c in conn.commands))

    def test_relative_backup_dir_resolves_to_project_backup_dir(self):
        target_id = db.execute(
            "INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)",
            ("rel", 1, "tar", "local-linux-cp"),
        )
        src = Path(self.tmp.name) / "src"
        src.mkdir()
        task_id = db.execute(
            "INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split, backup_dir) VALUES (?,?,?,?,?,?,?,?,?)",
            ("rel_task", target_id, 1, str(src), 0, 0, 0, 0, "backup"),
        )
        job_id = services.create_job(task_id)
        with mock.patch("runner.run_backup_job", return_value="ok") as run:
            services.run_job_backup(services.get_job(job_id))
        self.assertEqual(run.call_args.kwargs["backup_dir"], str(services.BASE_DIR / "backup"))

    def test_cancel_invalid_jobs_cancels_missing_task(self):
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?, ?, ?)", (999, services.db_time(), messages.STATUS_PENDING))
        services.cancel_invalid_jobs()
        self.assertEqual(db.fetch_one("SELECT status FROM jobs WHERE task_id = ?", (999,))["status"], messages.STATUS_CANCELLED)
        db.execute("PRAGMA foreign_keys = ON")

    def test_create_job_stores_aware_time_as_naive_utc(self):
        tid = self._create_task()
        aware = datetime.datetime(2026, 5, 11, 15, tzinfo=datetime.timezone(datetime.timedelta(hours=3)))
        jid = services.create_job(tid, aware)
        self.assertEqual(db.fetch_one("SELECT start_at FROM jobs WHERE id = ?", (jid,))["start_at"], "2026-05-11T12:00:00")

    def test_db_time_converts_naive_local_time_to_utc(self):
        # Принудительно устанавливаем TZ для теста, чтобы не зависеть от окружения
        with mock.patch("services.TZ", "Europe/Moscow"):
            local_dt = datetime.datetime(2026, 5, 11, 15, 0, 0)
            self.assertEqual(services.db_time(local_dt), "2026-05-11T12:00:00")

    def test_create_job_rejects_inactive_task(self):
        tid = self._create_task()
        db.execute("UPDATE task SET active = 0 WHERE id = ?", (tid,))
        with self.assertRaises(ValueError): services.create_job(tid)

    def test_run_job_backup_skips_already_claimed_job(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        db.execute("UPDATE jobs SET status = ? WHERE id = ?", (messages.STATUS_PROCESSING, jid))
        with mock.patch("runner.run_backup_job") as run:
            services.run_job_backup(services.get_job(jid))
        run.assert_not_called()

    def test_read_remote_int_does_not_hide_command_failure(self):
        conn = CommandRecorder({"backend_connect":"l"}, {"cat": 1})
        with self.assertRaises(subprocess.CalledProcessError): runner.read_remote_int(conn, "/p")

    def test_read_remote_int_missing_counter_starts_at_zero(self):
        conn = CommandRecorder({"backend_connect": "l"})
        def missing(cmd, check=True, success_codes=None):
            return subprocess.CompletedProcess(cmd, 1, "", "cat: /p: No such file or directory")
        with mock.patch.object(conn, "run_cmd", side_effect=missing):
            self.assertEqual(runner.read_remote_int(conn, "/p"), 0)

    def test_schedule_cron_jobs_logs_invalid_cron_without_pending_job(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = 'bad' WHERE id = ?", (tid,))
        services.schedule_cron_jobs()
        self.assertIsNone(db.fetch_one("SELECT id FROM jobs WHERE task_id = ?", (tid,)))

    def test_gpg_missing_binary_raises_error(self):
        conn = runner.LocalWindowsConnector({"backend_connect": "local-windows"})
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "gpg is not recognized")
        proc_mock.returncode = 1
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_gpg_encrypt({"name":"t", "encrypt":1}, conn, "C:\\A", "C:\\K", "ts")

    def test_split_logic_math_mb_to_bytes(self):
        conn = CommandRecorder({"backend_connect": "local-linux-cp"})
        def fake_run(cmd, check=True, success_codes=None):
            conn.commands.append(cmd)
            if str(cmd).startswith("ls -1"):
                return subprocess.CompletedProcess(cmd, 0, "/tmp/a.tar.gz.part000\n/tmp/a.tar.gz.part001\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(conn, "run_cmd", side_effect=fake_run):
            runner.do_split(conn, "/tmp/a.tar.gz", 10)
        self.assertTrue(any("10000000" in cmd for cmd in conn.commands))

    def test_split_raises_and_keeps_source_when_no_parts_created_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "a.tar.gz"
            archive.write_bytes(b"archive")
            conn = CommandRecorder({"backend_connect": "local-windows"})
            with mock.patch.object(conn, "get_tmp_dir", return_value=tmp):
                with self.assertRaises(RuntimeError):
                    runner.do_split(conn, str(archive), 1)
            self.assertTrue(archive.exists())
            self.assertFalse(any(str(cmd).lower().startswith("del") and str(archive) in str(cmd) for cmd in conn.commands))

    def test_split_raises_when_linux_parts_list_empty(self):
        conn = CommandRecorder({"backend_connect": "local-linux-cp"})
        def fake_run(cmd, check=True, success_codes=None):
            conn.commands.append(cmd)
            if str(cmd).startswith("ls -1"):
                return subprocess.CompletedProcess(cmd, 0, "", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(conn, "run_cmd", side_effect=fake_run):
            with self.assertRaises(RuntimeError):
                runner.do_split(conn, "/tmp/a.tar.gz", 1)
        self.assertFalse(any(str(cmd).startswith("rm -f /tmp/a.tar.gz") for cmd in conn.commands))

    def test_tar_backup_strips_semicolon_separated_paths(self):
        conn = CommandRecorder({"backend_connect": "local-linux-cp"})
        runner.do_tar_backup(
            {"name": "strip_paths", "include": "/a; /b", "exclude": "/x; /y", "incremental": 0},
            conn,
            "ts",
        )
        tar_cmd = next(cmd for cmd in conn.commands if "tar --absolute-names" in cmd)
        self.assertIn("/a /b", tar_cmd)
        self.assertIn("--exclude=/x --exclude=/y", tar_cmd)
        self.assertNotIn("' /b'", tar_cmd)
        self.assertNotIn("' /y'", tar_cmd)

    def test_incremental_state_rolls_back_when_download_fails(self):
        class FailingDownloadConn(CommandRecorder):
            def copy_from_target(self, _remote, _local):
                raise RuntimeError("download failed")

        conn = FailingDownloadConn({"backend_connect": "local-linux-cp"})
        with tempfile.TemporaryDirectory() as backup_dir:
            with mock.patch("runner.get_connector", return_value=conn):
                with self.assertRaises(RuntimeError):
                    runner.run_backup_job(
                        task={
                            "name": "inc_task",
                            "include": "/src",
                            "exclude": "",
                            "incremental": 1,
                            "inc_count": 5,
                            "encrypt": 0,
                            "split": 0,
                        },
                        target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                        backup_dir=backup_dir,
                    )
        self.assertTrue(any("echo 1 > /var/tmp/inc_task_inc_count" in cmd for cmd in conn.commands))
        self.assertTrue(any("mv -f" in cmd and "inc_task_inc_count.bak" in cmd for cmd in conn.commands))

    def test_schema_does_not_use_sqlite_foreign_keys(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        db.execute("DELETE FROM task WHERE id = ?", (tid,))
        self.assertIsNotNone(db.fetch_one("SELECT id FROM jobs WHERE id = ?", (jid,)))

    def test_disk_space_insufficient_prevents_job_start(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        with mock.patch("agent.check_disk_space", return_value=False):
            with mock.patch("agent.logger") as ml:
                import agent
                with mock.patch("agent.AGENT_MODE", "ONETIME"):
                    with mock.patch("agent.running") as mr:
                        mr.__bool__.side_effect = [True, False]
                        agent.agent_loop()

    def test_disk_space_check_logs_warning(self):
        import agent
        with mock.patch("shutil.disk_usage") as m:
            m.return_value = mock.Mock(total=100, used=95, free=5)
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
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "Access is denied")
        proc_mock.returncode = 16
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            with self.assertRaises(subprocess.CalledProcessError):
                runner.do_robocopy_backup({"name":"t", "include":"C:\\S", "exclude":""}, conn, "ts")

    def test_ssh_unreachable_host_raises_error(self):
        target = {"backend_connect": "ssh-linux-scp", "host": "1.1.1.1", "user": "u"}
        conn = runner.get_connector(target)
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "Host unreachable")
        proc_mock.returncode = 255
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            with self.assertRaises(subprocess.CalledProcessError):
                conn.run_cmd("ls")

    def test_empty_archive_detection_on_download(self):
        mock_conn = mock.MagicMock()
        mock_conn.copy_from_target.side_effect = Exception("Download failed")
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        with mock.patch("runner.get_connector", return_value=mock_conn):
            with self.assertRaises(Exception):
                runner.run_backup_job(
                    {"name":"t", "include":"/i"},
                    {"backend_copy":"tar", "backend_connect":"local-linux-cp"},
                    backup_dir="/tmp/b"
                )

    def test_cron_next_run_calculation_future(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = '0 12 * * *' WHERE id = ?", (tid,))
        services.schedule_cron_jobs()
        job = db.fetch_one("SELECT start_at FROM jobs WHERE task_id = ?", (tid,))
        self.assertIsNotNone(job)
        datetime.datetime.fromisoformat(job["start_at"])

    # ==================== НОВЫЕ ТЕСТЫ ====================

    # --- validators: validate_target ---

    def test_validate_target_missing_name(self):
        errors = validators.validate_target({})
        self.assertTrue(any("name" in e.lower() for e in errors))

    def test_validate_target_missing_backend_copy(self):
        errors = validators.validate_target({"name": "h1"})
        self.assertTrue(any("backend_copy" in e.lower() for e in errors))

    def test_validate_target_missing_backend_connect(self):
        errors = validators.validate_target({"name": "h1", "backend_copy": "tar"})
        self.assertTrue(any("backend_connect" in e.lower() for e in errors))

    def test_validate_target_missing_active(self):
        errors = validators.validate_target({"name": "h1", "backend_copy": "tar", "backend_connect": "local-linux-cp"})
        self.assertTrue(any("active" in e.lower() for e in errors))

    def test_validate_target_invalid_backend_values(self):
        errors = validators.validate_target({"name": "h1", "active": 1, "backend_copy": "bad", "backend_connect": "bad"})
        self.assertTrue(any("backend_copy" in e for e in errors))
        self.assertTrue(any("backend_connect" in e for e in errors))

    def test_validate_tar_with_local_windows_rejected(self):
        errors = validators.validate_target({"name":"h","backend_copy":"tar","backend_connect":"local-windows"})
        self.assertTrue(any("tar" in e.lower() or "допустимы" in e.lower() for e in errors))

    def test_validate_robocopy_tar_with_ssh_rejected(self):
        errors = validators.validate_target({"name":"h","backend_copy":"robocopy-tar","backend_connect":"ssh-linux-scp"})
        self.assertTrue(any("robocopy" in e.lower() or "допустимо" in e.lower() for e in errors))

    def test_validate_ssh_target_requires_host_user_port(self):
        errors = validators.validate_target({"name":"h","backend_copy":"tar","backend_connect":"ssh-linux-scp"})
        self.assertTrue(any("host" in e.lower() for e in errors))
        self.assertTrue(any("user" in e.lower() for e in errors))
        self.assertTrue(any("port" in e.lower() for e in errors))

    def test_validate_local_target_no_host_required(self):
        errors = validators.validate_target({"name":"h","backend_copy":"tar","backend_connect":"local-linux-cp"})
        host_errors = [e for e in errors if "host" in e.lower()]
        self.assertEqual(len(host_errors), 0)

    def test_validate_target_invalid_port(self):
        errors = validators.validate_target({"name":"h","backend_copy":"tar","backend_connect":"ssh-linux-scp","host":"x","user":"u","port":70000})
        self.assertTrue(any("порт" in e.lower() for e in errors))

    def test_validate_target_valid_port(self):
        errors = validators.validate_target({"name":"h","backend_copy":"tar","backend_connect":"ssh-linux-scp","host":"x","user":"u","port":22})
        port_errors = [e for e in errors if "порт" in e.lower()]
        self.assertEqual(len(port_errors), 0)

    # --- validators: validate_task ---

    def test_validate_task_missing_name(self):
        errors = validators.validate_task({"target_id":1,"include":"/x"})
        self.assertTrue(any("name" in e.lower() for e in errors))

    def test_validate_task_rejects_unsafe_archive_name(self):
        errors = validators.validate_task({
            "name": "bad/name",
            "target_id": 1,
            "include": "/x",
            "active": 1,
            "incremental": 0,
            "encrypt": 0,
            "split": 0,
        })
        self.assertTrue(any("безопасным именем файла" in e for e in errors))

    def test_safe_task_name_preserves_dash_and_underscore_for_incremental_state(self):
        self.assertEqual(runner.safe_task_name("site-prod"), "site-prod")
        self.assertEqual(runner.safe_task_name("site_prod"), "site_prod")
        self.assertEqual(runner.safe_task_name("site prod"), "site prod")

    def test_validate_task_missing_target_id(self):
        errors = validators.validate_task({"name":"t","include":"/x"})
        self.assertTrue(any("target_id" in e.lower() for e in errors))

    def test_validate_task_missing_include(self):
        errors = validators.validate_task({"name":"t","target_id":1})
        self.assertTrue(any("include" in e.lower() for e in errors))

    def test_validate_task_invalid_cron_4_fields(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","cron":"* * * *"})
        self.assertTrue(any("5 полей" in e for e in errors))

    def test_validate_task_invalid_cron_6_fields(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","cron":"* * * * * *"})
        self.assertTrue(any("5 полей" in e for e in errors))

    def test_validate_task_invalid_cron_bad_syntax(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","cron":"bad-cron"})
        self.assertTrue(any("cron" in e.lower() for e in errors))

    def test_validate_task_valid_cron(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","cron":"0 12 * * *"})
        cron_errors = [e for e in errors if "cron" in e.lower()]
        self.assertEqual(len(cron_errors), 0)

    def test_validate_task_empty_cron(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","cron":""})
        cron_errors = [e for e in errors if "cron" in e.lower()]
        self.assertEqual(len(cron_errors), 0)

    def test_validate_task_encrypt_without_gpg_key(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","encrypt":True})
        self.assertTrue(any("gpg" in e.lower() for e in errors))

    def test_validate_task_encrypt_with_empty_gpg_key(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/x","encrypt":True,"gpg_key":""})
        self.assertTrue(any("gpg" in e.lower() for e in errors))

    def test_validate_task_robocopy_tar_multi_include(self):
        target_row = {"backend_copy":"robocopy-tar","backend_connect":"local-windows"}
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d1;/d2","backend_copy":"robocopy-tar"},target_row)
        self.assertTrue(any("include" in e.lower() for e in errors))

    def test_validate_task_robocopy_tar_multi_exclude(self):
        target_row = {"backend_copy":"robocopy-tar","backend_connect":"local-windows"}
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d","exclude":"/e1;/e2","backend_copy":"robocopy-tar"},target_row)
        self.assertTrue(any("exclude" in e.lower() for e in errors))

    def test_validate_task_local_windows_incremental_rejected(self):
        target_row = {"backend_copy":"robocopy-tar","backend_connect":"local-windows"}
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d","incremental":True},target_row)
        self.assertTrue(any("incremental" in e.lower() or "inc" in e.lower() for e in errors))

    def test_validate_task_requires_incremental_count(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d","active":1,"incremental":1,"encrypt":0,"split":0})
        self.assertTrue(any("инкрем" in e.lower() for e in errors))

    def test_validate_task_requires_split_size(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d","active":1,"incremental":0,"encrypt":0,"split":1})
        self.assertTrue(any("split" in e.lower() or "размер" in e.lower() for e in errors))

    def test_validate_task_requires_boolean_fields(self):
        errors = validators.validate_task({"name":"t","target_id":1,"include":"/d"})
        self.assertTrue(any("active" in e for e in errors))

    def test_add_task_invalid_numeric_input_goes_to_validation(self):
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)", ("win", 1, "tar", "local-linux-cp"))
        import backup
        backup.clear_screen = lambda: None
        inputs = iter(["bad_task", "", "1", "", "", "/tmp", "", "y", "abc", "n", "", "n", ""])
        printed = []
        with mock.patch("builtins.input", side_effect=lambda prompt="": next(inputs)):
            with mock.patch("builtins.print", side_effect=lambda *args, **kwargs: printed.append(" ".join(str(a) for a in args))):
                backup.add_task()
        self.assertTrue(any("Количество инкрементов" in line for line in printed))

    # --- validators: validate_cron ---

    def test_validate_cron_empty(self):
        self.assertTrue(validators.validate_cron(""))

    def test_validate_cron_none(self):
        self.assertTrue(validators.validate_cron(None))

    def test_validate_cron_4_fields_invalid(self):
        self.assertFalse(validators.validate_cron("* * * *"))

    def test_validate_cron_6_fields_invalid(self):
        self.assertFalse(validators.validate_cron("* * * * * *"))

    def test_validate_cron_valid(self):
        self.assertTrue(validators.validate_cron("0 12 * * *"))

    def test_validate_cron_invalid_syntax(self):
        self.assertFalse(validators.validate_cron("bad"))

    # --- validators: validate_ssh_key / validate_script ---

    def test_validate_ssh_key_missing_name(self):
        errors = validators.validate_ssh_key({})
        self.assertTrue(any("name" in e.lower() for e in errors))

    def test_validate_ssh_key_missing_path(self):
        errors = validators.validate_ssh_key({"name":"k"})
        self.assertTrue(any("path" in e.lower() for e in errors))

    def test_validate_ssh_key_nonexistent_path(self):
        errors = validators.validate_ssh_key({"name":"k","path":"/no/such/file"})
        self.assertTrue(any("не найден" in e for e in errors))

    def test_validate_script_missing_name(self):
        errors = validators.validate_script({})
        self.assertTrue(any("name" in e.lower() for e in errors))

    def test_validate_script_missing_path(self):
        errors = validators.validate_script({"name":"s"})
        self.assertTrue(any("path" in e.lower() for e in errors))

    def test_validate_script_nonexistent_path(self):
        errors = validators.validate_script({"name":"s","path":"/no/such/file"})
        self.assertTrue(any("не найден" in e for e in errors))

    # --- services: create_script / create_ssh_key (path not checked at service level) ---

    def test_create_script_nonexistent_path(self):
        with self.assertRaises(ValueError):
            services.create_script("s", "desc", "/no/such/file")

    def test_create_ssh_key_nonexistent_path(self):
        with self.assertRaises(ValueError):
            services.create_ssh_key("k", "desc", "/no/such/key")

    # --- services: tasks ---

    def test_services_delete_task_with_active_jobs(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        db.execute("UPDATE jobs SET status = ? WHERE id = ?", (messages.STATUS_PROCESSING, jid))
        with self.assertRaises(ValueError):
            services.delete_task(tid)

    def test_services_cancel_job(self):
        tid = self._create_task()
        jid = services.create_job(tid)
        services.cancel_job(jid)
        job = services.get_job(jid)
        self.assertEqual(job["status"], messages.STATUS_CANCELLED)

    # --- services: targets ---

    def test_services_delete_target_with_tasks(self):
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)", ("del-t", 1, "tar", "local-linux-cp"))
        target_id = db.fetch_one("SELECT id FROM target WHERE name = ?", ("del-t",))["id"]
        db.execute("INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split) VALUES (?,?,?,?,?,?,?,?)", ("t", target_id, 1, "/x", 0, 0, 0, 0))
        with self.assertRaises(ValueError):
            services.delete_target(target_id)

    def test_services_get_nonexistent_target(self):
        t = services.get_target(99999)
        self.assertIsNone(t)

    def test_services_list_targets(self):
        targets = services.list_targets()
        self.assertIsInstance(targets, list)

    def test_update_target_rejects_id_change(self):
        target_id = db.execute(
            "INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)",
            ("immutable_id", 1, "tar", "local-linux-cp"),
        )
        with self.assertRaises(ValueError):
            services.update_target(target_id, {"id": target_id + 10, "name": "changed"})
        self.assertIsNotNone(services.get_target(target_id))
        self.assertIsNone(services.get_target(target_id + 10))

    def test_create_target_clears_connection_fields_for_local_backend(self):
        target_id = services.create_target({
            "name": "local_clean",
            "description": "",
            "active": 1,
            "backend_copy": "tar",
            "backend_connect": "local-linux-cp",
            "host": "should-not-stay",
            "user": "u",
            "port": 22,
            "ssh_key_id": None,
            "ssh_opts": "",
            "rsync_opts": "",
            "sftp_opts": "",
            "scp_opts": "",
            "cp_opts": "",
            "robocopy_opts": "",
        })
        target = services.get_target(target_id)
        self.assertIsNone(target["host"])
        self.assertIsNone(target["user"])
        self.assertIsNone(target["port"])
        self.assertIsNone(target["ssh_key_id"])

    # --- services: cron ---

    def test_schedule_cron_creates_job_for_valid_cron(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = '0 6 * * 1' WHERE id = ?", (tid,))
        before = len(db.fetch_all("SELECT id FROM jobs WHERE task_id = ?", (tid,)))
        services.schedule_cron_jobs()
        after = len(db.fetch_all("SELECT id FROM jobs WHERE task_id = ?", (tid,)))
        self.assertGreater(after, before)

    def test_schedule_cron_stores_local_cron_as_utc_once(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = '0 12 * * *' WHERE id = ?", (tid,))
        fixed_local = datetime.datetime(
            2026, 5, 11, 10, 30, tzinfo=datetime.timezone(datetime.timedelta(hours=3), "Europe/Moscow")
        )
        with mock.patch("services.local_now", return_value=fixed_local):
            services.schedule_cron_jobs()
        row = db.fetch_one("SELECT start_at FROM jobs WHERE task_id = ?", (tid,))
        self.assertEqual(row["start_at"], "2026-05-11T09:00:00")

    def test_create_cron_job_if_absent_is_atomic_for_existing_pending(self):
        tid = self._create_task()
        start = datetime.datetime(2026, 5, 11, 12, tzinfo=datetime.timezone.utc)
        self.assertTrue(services.create_cron_job_if_absent(tid, start))
        self.assertFalse(services.create_cron_job_if_absent(tid, start))
        count = db.fetch_one("SELECT COUNT(*) AS c FROM jobs WHERE task_id = ?", (tid,))["c"]
        self.assertEqual(count, 1)

    def test_schedule_cron_no_duplicate_jobs(self):
        tid = self._create_task()
        db.execute("UPDATE task SET cron = '0 6 * * 1' WHERE id = ?", (tid,))
        services.schedule_cron_jobs()
        count1 = db.fetch_one("SELECT COUNT(*) as c FROM jobs WHERE task_id = ?", (tid,))["c"]
        services.schedule_cron_jobs()
        count2 = db.fetch_one("SELECT COUNT(*) as c FROM jobs WHERE task_id = ?", (tid,))["c"]
        self.assertEqual(count1, count2)

    # --- services: keys & scripts ---

    def test_delete_ssh_key_in_use(self):
        db.execute("INSERT INTO ssh_key (name, description, path) VALUES (?,?,?)", ("k1", "desc", "/tmp/k"))
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect, ssh_key_id) VALUES (?,?,?,?,?)",
                    ("h1", 1, "tar", "local-linux-cp", 2))
        with self.assertRaises(ValueError):
            services.delete_ssh_key(2)

    def test_run_job_nonexistent_task(self):
        db.execute("PRAGMA foreign_keys = OFF")
        job_id = db.execute("INSERT INTO jobs (task_id, start_at, status) VALUES (?,?,?)", (99999, "2026-01-01T00:00:00", messages.STATUS_PENDING))
        db.execute("PRAGMA foreign_keys = ON")
        job = db.fetch_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
        import agent
        agent.process_job(dict(job))
        result = db.fetch_one("SELECT status FROM jobs WHERE id = ?", (job_id,))
        self.assertEqual(result["status"], messages.STATUS_FAILED)

    # --- runner: tar ---

    def test_do_tar_basic(self):
        task = {"name": "basic_tar", "include": "/tmp", "exclude": "", "incremental": 0, "encrypt": 0, "split": 0}
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        with mock.patch("subprocess.Popen", return_value=proc_mock):
            result = runner.do_tar_backup(task, mock_conn, "ts123")
            self.assertIn("ts123", result)
            self.assertTrue(result.endswith(".tar.gz"))
            tar_cmd = str(mock_conn.run_cmd.call_args_list[0])
            self.assertIn("bash -lc", tar_cmd)
            self.assertIn("tar --absolute-names", tar_cmd)

    def test_do_tar_incremental_not_reset(self):
        """inc_count=5, текущее=2 — сброса НЕ происходит"""
        task = {"name": "inc_tar", "include": "/tmp", "exclude": "", "incremental": 1, "inc_count": 5}
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        def mock_run(cmd, **kwargs):
            p = mock.MagicMock()
            if "inc_count" in cmd:
                p.stdout = "2"
                p.communicate.return_value = ("2", "")
            else:
                p.communicate.return_value = ("", "")
            p.returncode = 0
            return p
        with mock.patch.object(mock_conn, 'run_cmd', side_effect=mock_run):
            runner.do_tar_backup(task, mock_conn, "ts456")
            # НЕ должно быть rm -f для .snar
            calls = [str(c) for c in mock_conn.run_cmd.call_args_list]
            snar_deletes = [c for c in calls if "rm -f" in c and ".snar" in c]
            self.assertEqual(len(snar_deletes), 0)

    def test_do_tar_incremental_reset(self):
        """inc_count=2, текущее=2 — сброс (.snar удаляется)"""
        task = {"name": "inc_tar_reset", "include": "/tmp", "exclude": "", "incremental": 1, "inc_count": 2}
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        def mock_run(cmd, **kwargs):
            p = mock.MagicMock()
            if "inc_count" in cmd:
                p.stdout = "2"
                p.communicate.return_value = ("2", "")
            else:
                p.communicate.return_value = ("", "")
            p.returncode = 0
            return p
        with mock.patch.object(mock_conn, 'run_cmd', side_effect=mock_run):
            runner.do_tar_backup(task, mock_conn, "ts789")
            calls = [str(c) for c in mock_conn.run_cmd.call_args_list]
            snar_deletes = [c for c in calls if "rm -f" in c and ".snar" in c]
            self.assertGreater(len(snar_deletes), 0)

    # --- runner: split ---

    def test_do_split_zero_size(self):
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        with mock.patch("subprocess.Popen") as mock_popen:
            proc_inst = mock.MagicMock()
            proc_inst.communicate.return_value = ("", "")
            proc_inst.returncode = 0
            mock_popen.return_value = proc_inst
            result = runner.do_split(mock_conn, "/tmp/test.tar.gz", 0)
            self.assertEqual(len(result), 0)

    # --- runner: get_connector ---

    def test_get_connector_all_types(self):
        for bc in ["local-linux-cp", "local-linux-rsync", "local-windows",
                    "ssh-linux-scp", "ssh-linux-sftp", "ssh-linux-rsync"]:
            target = {"backend_connect": bc, "host": "1.1.1.1", "user": "u", "port": 22}
            conn = runner.get_connector(target)
            self.assertIsNotNone(conn)

    def test_get_connector_unknown_raises(self):
        with self.assertRaises(ValueError):
            runner.get_connector({"backend_connect": "unknown-type"})

    def test_ssh_rsync_transport_includes_ssh_opts(self):
        conn = runner.SSHRsyncConnector({
            "backend_connect": "ssh-linux-rsync",
            "host": "h",
            "user": "u",
            "port": 2222,
            "ssh_key_path": "/k",
            "ssh_opts": "-o ProxyJump=bastion",
            "rsync_opts": "--delete",
        })
        with mock.patch("runner._run_cmd_impl") as run:
            conn.copy_to_target("/local", "/remote")
            cmd = run.call_args[0][0]
            self.assertIn("-o ProxyJump=bastion", cmd)
            self.assertIn("-o BatchMode=yes", cmd)

    def test_ssh_command_uses_windows_safe_quotes_for_remote_bash(self):
        conn = runner.SSHConnector({
            "backend_connect": "ssh-linux-scp",
            "host": "192.168.88.13",
            "user": "root",
            "port": 2222,
            "ssh_key_path": r"D:\git repositories\backup-tool\id_rsa",
        })
        remote = "bash -lc 'tar --absolute-names -czpf /var/tmp/a.tar.gz /root'"
        with mock.patch("runner.os.name", "nt"):
            with mock.patch("runner._run_cmd_impl") as run:
                conn.run_cmd(remote)
        cmd = run.call_args[0][0]
        self.assertIn(r'-i "D:\git repositories\backup-tool\id_rsa"', cmd)
        self.assertIn('root@192.168.88.13 "bash -lc', cmd)
        self.assertNotIn("root@192.168.88.13 'bash -lc", cmd)

    def test_sftp_batch_logs_pid(self):
        conn = runner.SSHSFTPConnector({
            "backend_connect": "ssh-linux-sftp",
            "host": "h",
            "user": "u",
            "port": 22,
            "ssh_key_path": "/k",
        })
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        proc_mock.pid = 54321
        with self.assertLogs("agent.runner", level="INFO") as cm:
            with mock.patch("subprocess.Popen", return_value=proc_mock):
                conn._run_sftp_batch("put /a /b")
        self.assertIn("PID: 54321", "\n".join(cm.output))

    def test_execute_script_uses_script_name_without_double_extension(self):
        conn = CommandRecorder({"backend_connect": "local-linux-cp"})
        conn.copy_to_target = lambda src, dst: conn.commands.append(f"COPY {dst}")
        with tempfile.NamedTemporaryFile(suffix=".sh") as f:
            runner.Connector.execute_script(conn, f.name, "pre.sh", "task", False, "20260513_120000")
        self.assertTrue(any("20260513_120000_pre.sh" in c for c in conn.commands))

    # --- runner: run_cmd logging ---

    def test_run_cmd_logs_pid_local_cp(self):
        with self.assertLogs("agent.runner", level="INFO") as cm:
            conn = runner.LocalLinuxCPConnector({"backend_connect": "local-linux-cp"})
            proc_mock = mock.MagicMock()
            proc_mock.communicate.return_value = ("", "")
            proc_mock.returncode = 0
            proc_mock.pid = 12345
            with mock.patch("subprocess.Popen", return_value=proc_mock):
                conn.run_cmd("echo test")
            log_output = "\n".join(cm.output)
            self.assertIn("PID", log_output)

    # --- db layer ---

    def test_db_init_creates_tables(self):
        tables = db.fetch_all("SELECT name FROM sqlite_master WHERE type='table'")
        table_names = [r[0] for r in tables]
        for expected in ["task", "jobs", "target", "script", "ssh_key"]:
            self.assertIn(expected, table_names)

    def test_db_schema_keeps_relations_in_service_layer(self):
        db.execute("INSERT INTO target (name, active, backend_copy, backend_connect) VALUES (?,?,?,?)", ("fk", 1, "tar", "local-linux-cp"))
        tid = db.execute("INSERT INTO task (name, target_id, active, include, incremental, encrypt, upd, split) VALUES (?,?,?,?,?,?,?,?)", ("fkt", 1, 1, "/x", 0, 0, 0, 0))
        jid = services.create_job(tid)
        db.execute("DELETE FROM task WHERE id = ?", (tid,))
        r = db.fetch_one("SELECT id FROM jobs WHERE id = ?", (jid,))
        self.assertIsNotNone(r)

    # --- run_backup_job ---

    def test_run_job_success_with_download(self):
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        proc_mock.pid = 999
        with mock.patch("runner.get_connector", return_value=mock_conn):
            with mock.patch("subprocess.Popen", return_value=proc_mock):
                import tempfile
                with tempfile.TemporaryDirectory() as backup_dir:
                    def copy_from_target(_remote, local):
                        Path(local).write_bytes(b"archive")
                    mock_conn.copy_from_target.side_effect = copy_from_target
                    result = runner.run_backup_job(
                        task={"name": "j1", "include": "/i", "encrypt": 0, "split": 0},
                        target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                        backup_dir=backup_dir
                    )
                    self.assertIsInstance(result, str)

    def test_run_backup_job_fails_if_download_does_not_create_local_file(self):
        mock_conn = mock.MagicMock()
        mock_conn.get_tmp_dir.return_value = "/var/tmp"
        proc_mock = mock.MagicMock()
        proc_mock.communicate.return_value = ("", "")
        proc_mock.returncode = 0
        proc_mock.pid = 999
        with mock.patch("runner.get_connector", return_value=mock_conn):
            with mock.patch("subprocess.Popen", return_value=proc_mock):
                with tempfile.TemporaryDirectory() as backup_dir:
                    with self.assertRaises(FileNotFoundError):
                        runner.run_backup_job(
                            task={"name": "j1", "include": "/i", "encrypt": 0, "split": 0},
                            target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                            backup_dir=backup_dir
                        )

    def test_run_backup_job_keeps_remote_parts_until_all_downloads_succeed(self):
        mock_conn = mock.MagicMock()
        parts = ["/tmp/a.tar.gz.part000", "/tmp/a.tar.gz.part001"]

        def copy_from_target(remote, local):
            if remote.endswith("part001"):
                raise RuntimeError("download failed")
            Path(local).write_bytes(b"part")

        mock_conn.copy_from_target.side_effect = copy_from_target
        with tempfile.TemporaryDirectory() as backup_dir:
            with mock.patch("runner.get_connector", return_value=mock_conn):
                with mock.patch("runner.do_tar_backup", return_value="/tmp/a.tar.gz"):
                    with mock.patch("runner.do_split", return_value=parts):
                        with self.assertRaises(RuntimeError):
                            runner.run_backup_job(
                                task={"name": "j1", "include": "/i", "encrypt": 0, "split": 1, "split_size_mb10": 1},
                                target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                                backup_dir=backup_dir,
                            )

        commands = [call.args[0] for call in mock_conn.run_cmd.call_args_list]
        self.assertFalse(any("rm -f /tmp/a.tar.gz.part000" in cmd for cmd in commands))
        self.assertFalse(any("rm -f /tmp/a.tar.gz.part001" in cmd for cmd in commands))

    def test_run_backup_job_deletes_remote_parts_after_all_downloads_succeed(self):
        mock_conn = mock.MagicMock()
        parts = ["/tmp/a.tar.gz.part000", "/tmp/a.tar.gz.part001"]

        def copy_from_target(_remote, local):
            Path(local).write_bytes(b"part")

        mock_conn.copy_from_target.side_effect = copy_from_target
        with tempfile.TemporaryDirectory() as backup_dir:
            with mock.patch("runner.get_connector", return_value=mock_conn):
                with mock.patch("runner.do_tar_backup", return_value="/tmp/a.tar.gz"):
                    with mock.patch("runner.do_split", return_value=parts):
                        result = runner.run_backup_job(
                            task={"name": "j1", "include": "/i", "encrypt": 0, "split": 1, "split_size_mb10": 1},
                            target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                            backup_dir=backup_dir,
                        )

        self.assertIn("part000", result)
        commands = [call.args[0] for call in mock_conn.run_cmd.call_args_list]
        self.assertTrue(any("rm -f /tmp/a.tar.gz.part000" in cmd for cmd in commands))
        self.assertTrue(any("rm -f /tmp/a.tar.gz.part001" in cmd for cmd in commands))

    def test_run_backup_job_deletes_remote_archive_before_post_script(self):
        mock_conn = mock.MagicMock()

        def copy_from_target(_remote, local):
            Path(local).write_bytes(b"archive")

        mock_conn.copy_from_target.side_effect = copy_from_target
        with tempfile.TemporaryDirectory() as backup_dir:
            with mock.patch("runner.get_connector", return_value=mock_conn):
                with mock.patch("runner.do_tar_backup", return_value="/tmp/a.tar.gz"):
                    runner.run_backup_job(
                        task={"name": "j1", "include": "/i", "encrypt": 0, "split": 0},
                        target={"backend_copy": "tar", "backend_connect": "local-linux-cp"},
                        post_script={"name": "after.sh", "path": "/tmp/after.sh"},
                        backup_dir=backup_dir,
                    )

        calls = mock_conn.mock_calls
        delete_idx = next(
            i for i, call in enumerate(calls)
            if call[0] == "run_cmd" and call.args and "rm -f /tmp/a.tar.gz" in call.args[0]
        )
        post_idx = next(i for i, call in enumerate(calls) if call[0] == "execute_script")
        self.assertLess(delete_idx, post_idx)

    # --- config ---

    def test_config_defaults(self):
        from config import DEFAULT_BACKUP_DIR, LOG_LEVEL, AGENT_MODE
        self.assertIsInstance(DEFAULT_BACKUP_DIR, str)
        self.assertIn(LOG_LEVEL, ["INFO", "DEBUG", "WARNING", "ERROR", "CRITICAL"])
        self.assertIsInstance(AGENT_MODE, str)

    def test_config_logging_setup(self):
        from config import setup_logging
        import logging
        logger = setup_logging("test_logger", "test.log")
        self.assertIsInstance(logger, logging.Logger)

    def test_env_inline_comment_stripping(self):
        import config
        self.assertEqual(config._strip_inline_comment("POLL # or ONETIME"), "POLL")
        self.assertEqual(config._strip_inline_comment("'value # keep' # drop"), "'value # keep'")


if __name__ == "__main__":
    unittest.main()
