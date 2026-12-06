from __future__ import annotations

import json
import os
import platform
import py_compile
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Callable

from .config import AgentConfig, get_source_dir


class ToolKit:
    def __init__(self, config: AgentConfig, confirm_fn: Callable[[str], bool] | None = None):
        self.config = config
        self.confirm_fn = confirm_fn or (lambda msg: True)
        self.reload_requested = False

    def _ask_confirmation(self, action_summary: str) -> bool:
        if self.config.auto_approve:
            return True
        return self.confirm_fn(action_summary)

    def list_directory(self, path: str = ".") -> str:
        target = Path(path).expanduser().resolve()
        if not target.is_dir():
            return f"Error: '{target}' no es un directorio."
        entries = []
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            prefix = "[DIR] " if item.is_dir() else "[FILE]"
            entries.append(f"{prefix} {item.name}")
        return "\n".join(entries) if entries else "(directorio vacío)"

    def read_file(self, path: str, start_line: int = 1, end_line: int = 400) -> str:
        target = Path(path).expanduser().resolve()
        if not target.is_file():
            return f"Error: el archivo '{target}' no existe."
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        start, end = max(1, start_line), min(len(lines), end_line)
        return "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))

    def write_file(self, path: str, content: str) -> str:
        target = Path(path).expanduser().resolve()
        if not self._ask_confirmation(f"Escribir archivo en {target}"):
            return "Acción cancelada por el usuario."
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Archivo guardado: {target}"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        target = Path(path).expanduser().resolve()
        if not target.is_file():
            return f"Error: el archivo '{target}' no existe."
        original = target.read_text(encoding="utf-8")
        if original.count(old_text) != 1:
            return "Error: 'old_text' debe aparecer exactamente una vez."
        if not self._ask_confirmation(f"Editar {target}"):
            return "Acción cancelada por el usuario."
        target.write_text(original.replace(old_text, new_text, 1), encoding="utf-8")
        return f"Archivo actualizado: {target}"

    def search_code(self, pattern: str, directory: str = ".") -> str:
        root = Path(directory).expanduser().resolve()
        regex = re.compile(pattern, re.IGNORECASE)
        matches = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}]
            for fname in filenames:
                fpath = Path(dirpath) / fname
                try:
                    for idx, line in enumerate(fpath.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                        if regex.search(line):
                            matches.append(f"{fpath}:{idx}: {line.strip()[:140]}")
                            if len(matches) >= 50:
                                return "\n".join(matches)
                except OSError:
                    continue
        return "\n".join(matches) if matches else "Sin coincidencias."

    def run_shell(self, command: str, cwd: str = ".", timeout: int = 120) -> str:
        work_dir = Path(cwd).expanduser().resolve()
        if not self._ask_confirmation(f"Ejecutar en {work_dir}:\n{command}"):
            return "Comando cancelado por el usuario."
        proc = subprocess.run(command, shell=True, cwd=str(work_dir), capture_output=True, text=True, timeout=timeout)
        return f"Exit: {proc.returncode}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}".strip()

    def github_sync(self, action: str, repo_name: str = "", branch: str = "main", commit_message: str = "") -> str:
        user = self.config.github_user
        if action == "list_repos":
            req = urllib.request.Request(
                f"https://api.github.com/users/{user}/repos?sort=updated&per_page=20",
                headers={"User-Agent": "gemini-code-agent"},
            )
            if self.config.github_token:
                req.add_header("Authorization", f"Bearer {self.config.github_token}")
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return "\n".join(f"- {r['name']} ({r.get('language') or 'N/A'}) -> {r['html_url']}" for r in data)
        if action == "clone" and repo_name:
            return self.run_shell(f"git clone https://github.com/{user}/{repo_name}.git")
        if action == "pull":
            return self.run_shell(f"git pull origin {branch}")
        if action == "push":
            msg = commit_message or "Actualización automática desde gemini-code"
            return self.run_shell(f'git add -A && git commit -m "{msg}" && git push origin {branch}')
        return self.run_shell("git status -sb")

    def register_device(self, alias: str, device_type: str, target: str, description: str = "", port: int = 22) -> str:
        devices = self.config.load_devices()
        devices[alias] = {"type": device_type.lower(), "target": target, "port": port, "description": description}
        self.config.save_devices(devices)
        return f"Dispositivo '{alias}' guardado ({device_type}: {target})."

    def list_devices(self) -> str:
        registered = self.config.load_devices()
        lines = ["=== Dispositivos Registrados ==="]
        for alias, info in registered.items():
            lines.append(f"- {alias}: [{info['type']}] {info['target']} ({info.get('description', '')})")
        if not registered:
            lines.append("(ninguno registrado)")
        adb_check = subprocess.run("adb devices", shell=True, capture_output=True, text=True)
        lines.append("\nADB:\n" + (adb_check.stdout.strip() if adb_check.returncode == 0 else "no disponible"))
        return "\n".join(lines)

    def program_remote_device(self, alias: str, command: str, local_file_to_push: str = "", remote_path: str = "") -> str:
        devices = self.config.load_devices()
        if alias not in devices:
            return f"Error: dispositivo '{alias}' no registrado."
        dev = devices[alias]
        dtype, target, port = dev["type"], dev["target"], dev.get("port", 22)
        if not self._ask_confirmation(f"Programar '{alias}' ({dtype} -> {target}):\n{command}"):
            return "Cancelado por el usuario."
        if dtype == "ssh":
            if local_file_to_push and remote_path:
                subprocess.run(f'scp -P {port} "{local_file_to_push}" "{target}:{remote_path}"', shell=True, check=False)
            proc = subprocess.run(f'ssh -p {port} "{target}" "{command}"', shell=True, capture_output=True, text=True, timeout=120)
            return f"SSH Exit: {proc.returncode}\n{proc.stdout}\n{proc.stderr}".strip()
        if dtype == "adb":
            if local_file_to_push and remote_path:
                subprocess.run(f'adb -s "{target}" push "{local_file_to_push}" "{remote_path}"', shell=True, check=False)
            proc = subprocess.run(f'adb -s "{target}" shell "{command}"', shell=True, capture_output=True, text=True, timeout=120)
            return f"ADB Exit: {proc.returncode}\n{proc.stdout}\n{proc.stderr}".strip()
        proc = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=180)
        return f"Exit: {proc.returncode}\n{proc.stdout}\n{proc.stderr}".strip()

    def inspect_self_source(self, filename: str = "") -> str:
        src_dir = get_source_dir()
        if not filename:
            return f"Directorio fuente: {src_dir}\nArchivos: " + ", ".join(p.name for p in sorted(src_dir.glob("*.py")))
        target = (src_dir / filename).resolve()
        if not target.is_file() or src_dir not in target.parents:
            return f"Error: archivo '{filename}' no válido."
        return self.read_file(str(target), 1, 600)

    def reprogram_self(self, filename: str, old_text: str, new_text: str) -> str:
        src_dir = get_source_dir()
        target = (src_dir / filename).resolve()
        if not target.is_file() or src_dir not in target.parents:
            return f"Error: '{filename}' no pertenece al código fuente."
        original = target.read_text(encoding="utf-8")
        if original.count(old_text) != 1:
            return "Error: 'old_text' debe coincidir exactamente una vez."
        if not self._ask_confirmation(f"AUTORREPROGRAMACIÓN: Modificar {target.name}"):
            return "Cancelado por el usuario."
        target.write_text(original.replace(old_text, new_text, 1), encoding="utf-8")
        try:
            py_compile.compile(str(target), doraise=True)
        except py_compile.PyCompileError as exc:
            target.write_text(original, encoding="utf-8")
            return f"Error de sintaxis; revertido: {exc}"
        self.reload_requested = True
        return f"'{target.name}' autorreprogramado y verificado."

    def get_callable_tools(self) -> list[Callable]:
        return [
            self.list_directory, self.read_file, self.write_file, self.edit_file,
            self.search_code, self.run_shell, self.github_sync,
            self.register_device, self.list_devices, self.program_remote_device,
            self.inspect_self_source, self.reprogram_self,
        ]
