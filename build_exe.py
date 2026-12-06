import subprocess, sys
from pathlib import Path

def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "gemini_code" / "cli.py"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile", "--windowed", "--name", "gemini-code",
        "--collect-all", "customtkinter", "--clean", "--noconfirm",
        str(entry),
    ]
    return subprocess.call(cmd, cwd=str(root))

if __name__ == "__main__":
    raise SystemExit(main())
