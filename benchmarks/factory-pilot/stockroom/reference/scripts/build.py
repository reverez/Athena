"""Build dist/stockroom.pyz with the standard library zipapp module (offline, no dependencies)."""
import os
import shutil
import sys
import tempfile
import zipapp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET = os.path.join(ROOT, "dist", "stockroom.pyz")


def main():
    with tempfile.TemporaryDirectory() as staging:
        shutil.copytree(os.path.join(ROOT, "stockroom"), os.path.join(staging, "stockroom"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        with open(os.path.join(staging, "__main__.py"), "w", encoding="utf-8") as f:
            f.write("import sys\nfrom stockroom.cli import main\nsys.exit(main())\n")
        os.makedirs(os.path.dirname(TARGET), exist_ok=True)
        zipapp.create_archive(staging, TARGET)
    print(f"built {os.path.relpath(TARGET, ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
