import subprocess
import sys
import os

def main():
    print("Генерация документации API...")
    modules = ["db.py", "services.py", "runner.py", "validators.py", "messages.py", "config.py"]
    
    try:
        import pdoc
    except ImportError:
        print("Ошибка: pdoc не установлен. Установите его: pip install pdoc")
        sys.exit(1)
        
    cmd = ["pdoc", "-o", "docs/api"] + modules
    print(f"Выполнение: {' '.join(cmd)}")
    
    try:
        subprocess.run(cmd, check=True)
        print("\n✅ Документация успешно создана в docs/api/")
        print("Откройте docs/api/index.html в браузере.")
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Ошибка при генерации: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
