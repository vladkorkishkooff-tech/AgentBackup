import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import runner


@unittest.skipUnless(os.name == "nt", "local-windows smoke test runs only on Windows")
@unittest.skipUnless(shutil.which("robocopy") and shutil.which("tar"), "robocopy and tar are required")
class TestLocalWindowsSmoke(unittest.TestCase):
    def test_real_robocopy_tar_backup_creates_readable_archive(self):
        workspace = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(dir=workspace) as tmp_name:
            tmp = Path(tmp_name)
            source = tmp / "source"
            remote_tmp = tmp / "remote-temp"
            backup_dir = tmp / "backup"
            source.mkdir()
            remote_tmp.mkdir()
            (source / "data.txt").write_text("backup smoke data", encoding="utf-8")

            old_temp = os.environ.get("TEMP")
            os.environ["TEMP"] = str(remote_tmp)
            try:
                result = runner.run_backup_job(
                    task={
                        "name": "smoke",
                        "include": str(source),
                        "exclude": "",
                        "incremental": 0,
                        "encrypt": 0,
                        "split": 0,
                    },
                    target={
                        "backend_copy": "robocopy-tar",
                        "backend_connect": "local-windows",
                        "robocopy_opts": "",
                    },
                    pre_script=None,
                    post_script=None,
                    gpg_pubkey_path="",
                    backup_dir=str(backup_dir),
                )
            finally:
                if old_temp is None:
                    os.environ.pop("TEMP", None)
                else:
                    os.environ["TEMP"] = old_temp

            archive = Path(result)
            self.assertTrue(archive.exists(), archive)
            self.assertEqual(archive.parent, backup_dir)
            listing = subprocess.check_output(["tar", "-tzf", str(archive)], text=True)
            self.assertIn("data.txt", listing)


if __name__ == "__main__":
    unittest.main()
