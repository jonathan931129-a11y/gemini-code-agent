"""Script para compilar gemini-code en un único ejecutable GUI (.exe en Windows)."""

import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "run_app.py"
    web_ui_dir = root / "gemini_code" / "web_ui"
    add_data = f"{web_ui_dir}{os.pathsep}gemini_code/web_ui"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--name",
        "gemini-code",
        "--add-data",
        add_data,
        "--hidden-import",
        "webview",
        "--hidden-import",
        "gemini_code.gui",
        "--hidden-import",
        "gemini_code.agent",
        "--hidden-import",
        "gemini_code.builtin_skills",
        "--hidden-import",
        "gemini_code.external_skills",
        "--hidden-import",
        "gemini_code.tools",
        "--hidden-import",
        "gemini_code.config",
        "--clean",
        "--noconfirm",
        str(entry),
    ]
    print("Ejecutando:", " ".join(cmd))
    return subprocess.run(cmd, cwd=str(root)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
