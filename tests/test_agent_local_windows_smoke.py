import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import agent
import db
import messages
import services


@unittest.skipUnless(os.name == "nt", "local-windows smoke test runs only on Windows")
@unittest.skipUnless(shutil.which("robocopy") and shutil.which("tar"), "robocopy and tar are required")
class TestAgentLocalWindowsSmoke(unittest.TestCase):
    def setUp(self):
        self.workspace = Path(__file__).resolve().parents[1]
        self.tmpdir = tempfile.TemporaryDirectory(dir=self.workspace)
        self.tmp = Path(self.tmpdir.name)
        self.old_db_dir = db.DB_DIR
        self.old_db_path = db.DB_PATH
        self.old_temp = os.environ.get("TEMP")
        db.DB_DIR = self.tmp / "db"
        db.DB_PATH = db.DB_DIR / "db.db"
        os.environ["TEMP"] = str(self.tmp / "remote-temp")
        Path(os.environ["TEMP"]).mkdir()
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
        if self.old_temp is None:
            os.environ.pop("TEMP", None)
        else:
            os.environ["TEMP"] = self.old_temp
        self.tmpdir.cleanup()

    def test_agent_process_job_marks_success_and_downloads_archive(self):
        source = self.tmp / "source"
        backup_dir = self.tmp / "backup"
        source.mkdir()
        (source / "agent-data.txt").write_text("agent smoke data", encoding="utf-8")

        target_id = db.execute(
            """
            INSERT INTO target (name, active, backend_copy, backend_connect, robocopy_opts)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("win-local", 1, "robocopy-tar", "local-windows", ""),
        )
        task_id = db.execute(
            """
            INSERT INTO task (
                name, target_id, active, include, incremental, encrypt, upd, split, backup_dir
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("agent_smoke", target_id, 1, str(source), 0, 0, 0, 0, str(backup_dir)),
        )
        job_id = services.create_job(task_id)
        job = db.fetch_one("SELECT * FROM jobs WHERE id = ?", (job_id,))

        agent.process_job(dict(job))
        saved_job = db.fetch_one("SELECT status, end_at FROM jobs WHERE id = ?", (job_id,))
        archives = list(backup_dir.glob("*.tar.gz"))

        self.assertEqual(saved_job["status"], messages.STATUS_SUCCESS)
        self.assertIsNotNone(saved_job["end_at"])
        self.assertEqual(len(archives), 1)
        listing = subprocess.check_output(["tar", "-tzf", str(archives[0])], text=True)
        self.assertIn("agent-data.txt", listing)


if __name__ == "__main__":
    unittest.main()
