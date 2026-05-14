import unittest
import os
import shutil
import tempfile
import sys
from unittest.mock import MagicMock

# Добавляем корневую директорию проекта в пути поиска модулей
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from runner import do_split

class TestSplitVerification(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.archive = os.path.join(self.test_dir, "test.tar.gz")
        with open(self.archive, "wb") as f:
            f.write(b"0" * 1024)

    def tearDown(self):
        shutil.rmtree(self.test_dir)

    def test_linux_split_finds_all_parts_dynamic(self):
        """Проверка, что do_split находит все части через ls (симуляция Linux/SSH)"""
        parts_prefix = self.archive + ".part"
        # Симулируем 5 частей
        expected_parts = [f"{parts_prefix}{i:03}" for i in range(5)]

        mock_conn = MagicMock()
        mock_conn.target = {"backend_connect": "ssh-linux-rsync"}
        # Симулируем вывод ls -1 (каждый файл на новой строке)
        mock_conn.run_cmd.return_value.stdout = "\n".join(expected_parts)

        # Вызываем do_split
        actual_parts = do_split(mock_conn, self.archive, 1)

        # Проверяем количество и пути
        self.assertEqual(len(actual_parts), 5, "Должно быть найдено ровно 5 частей")
        self.assertEqual(actual_parts, sorted(expected_parts), "Пути частей должны совпадать и быть отсортированы")

        # Проверяем, что была вызвана правильная команда поиска
        # shlex.quote добавит кавычки, поэтому проверяем содержание
        commands = [call.args[0] for call in mock_conn.run_cmd.call_args_list]
        self.assertTrue(any("ls -1" in cmd and ".part" in cmd for cmd in commands))

if __name__ == "__main__":
    unittest.main()
