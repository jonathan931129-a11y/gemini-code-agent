import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "run_app.py"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--name",
        "gemini-code",
        "--collect-all",
        "customtkinter",
        "--hidden-import",
        "gemini_code.gui",
        "--hidden-import",
        "gemini_code.agent",
        "--hidden-import",
        "gemini_code.tools",
        "--hidden-import",
        "gemini_code.config",
        "--clean",
        "--noconfirm",
        str(entry),
    ]
      return subprocess.run(cmd, cwd=str(root)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
