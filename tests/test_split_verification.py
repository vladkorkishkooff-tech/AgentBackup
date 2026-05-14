import sys
import os
import unittest
import tempfile
import shutil
from unittest.mock import MagicMock
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from runner import do_split

class TestSplitVerification(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.archive = os.path.join(self.test_dir, "test.tar.gz")
        with open(self.archive, "wb") as f:
            f.write(b"0" * 5000000) # 5MB

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_linux_split_finds_all_parts(self):
        """Проверка, что do_split находит все части через ls (симуляция Linux)"""
        # Создаем 5 частей вручную
        parts_prefix = self.archive + ".part"
        expected_parts = []
        for i in range(5):
            p = f"{parts_prefix}{i:03}"
            with open(p, "w") as f: f.write(str(i))
            expected_parts.append(p)

        # Мокаем коннектор
        mock_conn = MagicMock()
        mock_conn.target = {"backend_connect": "local-linux-cp"}
        # Симулируем вывод ls -1
        mock_conn.run_cmd.return_value.stdout = "\n".join(expected_parts)

        # Вызываем do_split
        # split_size_mb=1 (чтобы логика сработала, хотя мы мокаем результат)
        import shlex
        actual_parts = do_split(mock_conn, self.archive, 1)

        self.assertEqual(len(actual_parts), 5)
        self.assertEqual(actual_parts, sorted(expected_parts))
        mock_conn.run_cmd.assert_any_call(f"split -b 1000000 -a 3 {shlex.quote(self.archive)} {shlex.quote(self.archive + '.split_tmp_')}")
        mock_conn.run_cmd.assert_any_call(f"ls -1 {shlex.quote(parts_prefix)}*")

if __name__ == "__main__":
    unittest.main()
