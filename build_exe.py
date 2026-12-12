"""Script para compilar gemini-code sin falsos positivos de antivirus (--onedir + --noupx + metadatos Windows)."""

import os
import subprocess
import sys
from pathlib import Path


def _write_windows_version_file(path: Path) -> None:
    content = """VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Gemini Code Studio'),
        StringStruct('FileDescription', 'Gemini Code AI & Power BI Desktop Assistant'),
        StringStruct('FileVersion', '1.0.0.0'),
        StringStruct('InternalName', 'gemini-code'),
        StringStruct('OriginalFilename', 'gemini-code.exe'),
        StringStruct('ProductName', 'Gemini Code'),
        StringStruct('ProductVersion', '1.0.0.0')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    path.write_text(content, encoding="utf-8")


def main() -> int:
    root = Path(__file__).resolve().parent
    entry = root / "run_app.py"
    web_ui_dir = root / "gemini_code" / "web_ui"
    add_data = f"{web_ui_dir}{os.pathsep}gemini_code/web_ui"

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--noupx",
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
        "--collect-all",
        "pbixray",
        "--hidden-import",
        "openpyxl",
        "--hidden-import",
        "pptx",
        "--hidden-import",
        "docx",
        "--hidden-import",
        "pypdf",
        "--clean",
        "--noconfirm",
    ]
    if sys.platform.startswith("win"):
        ver_file = root / "version_info.txt"
        _write_windows_version_file(ver_file)
        cmd.extend(["--version-file", str(ver_file)])
    cmd.append(str(entry))

    print("Ejecutando:", " ".join(cmd))
    return subprocess.run(cmd, cwd=str(root)).returncode


if __name__ == "__main__":
    raise SystemExit(main())
