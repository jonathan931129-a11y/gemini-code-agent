from __future__ import annotations

import csv
import html
import json
import os
import platform
import py_compile
import re
import shutil
import sqlite3
import subprocess
import sys
import urllib.request
import webbrowser
import zipfile
from pathlib import Path
from typing import Callable

from .config import AgentConfig, get_app_home, get_skills_dir, get_source_dir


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
        try:
            target = Path(path).expanduser().resolve()
            if not target.is_dir():
                return f"Error: '{target}' no es un directorio."
            entries = []
            for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                prefix = "[DIR] " if item.is_dir() else "[FILE]"
                size = f" ({item.stat().st_size} B)" if item.is_file() else ""
                entries.append(f"{prefix} {item.name}{size}")
            return "\n".join(entries[:200]) if entries else "(directorio vacío)"
        except Exception as exc:
            return f"Error listando directorio: {exc}"

    def find_files(self, pattern: str = "*", directory: str = ".") -> str:
        try:
            root = Path(directory).expanduser().resolve()
            if not root.exists():
                return f"Error: '{root}' no existe."
            found = []
            for p in root.rglob(pattern):
                if any(part in {".git", "node_modules", "__pycache__", ".venv"} for part in p.parts):
                    continue
                found.append(str(p))
                if len(found) >= 100:
                    break
            return "\n".join(found) if found else "No se encontraron archivos con ese patrón."
        except Exception as exc:
            return f"Error buscando archivos: {exc}"

    def read_file(self, path: str, start_line: int = 1, end_line: int = 500) -> str:
        try:
            target = Path(path).expanduser().resolve()
            if not target.is_file():
                return f"Error: el archivo '{target}' no existe."
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            start, end = max(1, start_line), min(len(lines), end_line)
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(start, end + 1))
            return f"Archivo: {target} (líneas {start}-{end} de {len(lines)})\n{body[:12000]}"
        except Exception as exc:
            return f"Error leyendo archivo: {exc}"

    def write_file(self, path: str, content: str) -> str:
        try:
            target = Path(path).expanduser().resolve()
            if not self._ask_confirmation(f"Escribir archivo en {target} ({len(content)} caracteres)"):
                return "Acción cancelada por el usuario."
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return f"Archivo guardado: {target}"
        except Exception as exc:
            return f"Error escribiendo archivo: {exc}"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        try:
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
        except Exception as exc:
            return f"Error editando archivo: {exc}"

    def file_ops(self, action: str, path: str, destination: str = "") -> str:
        try:
            src = Path(path).expanduser().resolve()
            if not self._ask_confirmation(f"Operación '{action}' sobre {src} -> {destination}"):
                return "Operación cancelada por el usuario."
            if action == "mkdir":
                src.mkdir(parents=True, exist_ok=True)
                return f"Carpeta creada: {src}"
            if action == "copy" and destination:
                dst = Path(destination).expanduser().resolve()
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)
                return f"Copiado a: {dst}"
            if action == "move" and destination:
                dst = Path(destination).expanduser().resolve()
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                return f"Movido a: {dst}"
            if action == "delete":
                if src.is_dir():
                    shutil.rmtree(src)
                elif src.exists():
                    src.unlink()
                return f"Eliminado: {src}"
            return f"Acción inválida o falta destino: {action}"
        except Exception as exc:
            return f"Error en file_ops: {exc}"

    def search_code(self, pattern: str, directory: str = ".") -> str:
        try:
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
        except Exception as exc:
            return f"Error buscando código: {exc}"

    def inspect_dataset(self, path: str, sample_rows: int = 5) -> str:
        try:
            target = Path(path).expanduser().resolve()
            if not target.is_file():
                return f"Error: '{target}' no existe."
            ext = target.suffix.lower()
            if ext == ".csv":
                with target.open("r", encoding="utf-8", errors="replace", newline="") as f:
                    reader = csv.reader(f)
                    rows = []
                    total = 0
                    for i, row in enumerate(reader):
                        total += 1
                        if i <= sample_rows:
                            rows.append(row)
                header = rows[0] if rows else []
                preview = "\n".join(str(r) for r in rows[1:])
                return f"CSV: {target.name} (~{total} filas)\nColumnas ({len(header)}): {header}\nMuestra:\n{preview}"
            if ext in {".db", ".sqlite", ".sqlite3"}:
                with sqlite3.connect(str(target)) as conn:
                    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                    out = [f"SQLite: {target.name} | Tablas: {tables}"]
                    for t in tables[:15]:
                        cols = [c[1] for c in conn.execute(f'PRAGMA table_info("{t}")').fetchall()]
                        cnt = conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                        out.append(f"  - {t} ({cnt} filas): {cols}")
                return "\n".join(out)
            if ext == ".json":
                data = json.loads(target.read_text(encoding="utf-8", errors="replace"))
                if isinstance(data, list):
                    keys = list(data[0].keys()) if data and isinstance(data[0], dict) else []
                    return f"JSON Lista ({len(data)} elementos) | Claves: {keys}\nMuestra: {str(data[:sample_rows])[:2000]}"
                if isinstance(data, dict):
                    return f"JSON Objeto | Claves principales: {list(data.keys())[:30]}\nMuestra: {str(data)[:2000]}"
            if ext == ".xlsx":
                with zipfile.ZipFile(target, "r") as zf:
                    sheets = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet")]
                return f"Excel (.xlsx): {target.name} | Hojas detectadas: {len(sheets)}. Usa run_python para análisis profundo."
            return f"Formato '{ext}' no perfilado directamente; usa read_file o run_python."
        except Exception as exc:
            return f"Error inspeccionando dataset: {exc}"

    def inspect_pbix(self, path: str) -> str:
        target = Path(path).expanduser().resolve()
        if not target.is_file() or target.suffix.lower() != ".pbix":
            return f"Error: '{target}' no es un archivo .pbix válido."
        summary: list[str] = [f"=== Análisis PBIX: {target.name} ==="]
        try:
            with zipfile.ZipFile(target, "r") as zf:
                names = zf.namelist()
                summary.append("Componentes internos: " + ", ".join(names[:25]))
                if "Report/Layout" in names:
                    raw_layout = zf.read("Report/Layout").decode("utf-16-le", errors="ignore")
                    layout = json.loads(raw_layout)
                    sections = layout.get("sections", [])
                    summary.append(f"Páginas del informe: {len(sections)}")
                    for sec in sections[:15]:
                        vc = len(sec.get("visualContainers", []))
                        summary.append(f"  - Página '{sec.get('displayName', 'Sin nombre')}': {vc} visuales")
                if "DataModelSchema" in names:
                    raw_schema = zf.read("DataModelSchema").decode("utf-16-le", errors="ignore")
                    schema = json.loads(raw_schema)
                    model = schema.get("model", {})
                    tables = model.get("tables", [])
                    rels = model.get("relationships", [])
                    summary.append(f"Tablas en el modelo: {len(tables)} | Relaciones: {len(rels)}")
                    for t in tables[:25]:
                        cols = len(t.get("columns", []))
                        measures = t.get("measures", [])
                        summary.append(f"  * Tabla '{t.get('name')}': {cols} columnas, {len(measures)} medidas")
                        for m in measures[:10]:
                            expr = (m.get("expression") or "").replace("\n", " ")[:120]
                            summary.append(f"      - DAX [{m.get('name')}]: {expr}")
                elif "DataModel" in names:
                    summary.append("Nota: el modelo usa formato binario DataModel (ABF); exporta el esquema con Tabular Editor o pbi-tools para editar DAX.")
        except Exception as exc:
            summary.append(f"Error inspeccionando PBIX: {exc}")
        return "\n".join(summary)

    def system_diagnostics(self) -> str:
        tools_to_check = ["python", "python3", "git", "node", "npm", "pwsh", "powershell", "docker", "adb"]
        found = {t: shutil.which(t) or "no encontrado" for t in tools_to_check}
        usage = shutil.disk_usage(Path.cwd())
        free_gb = round(usage.free / (1024**3), 2)
        return json.dumps(
            {
                "os": f"{platform.system()} {platform.release()} ({platform.machine()})",
                "cwd": str(Path.cwd()),
                "free_disk_gb": free_gb,
                "frozen_exe": bool(getattr(sys, "frozen", False)),
                "tools": found,
            },
            indent=2,
            ensure_ascii=False,
        )

    def run_shell(self, command: str, cwd: str = ".", timeout: int = 120) -> str:
        try:
            work_dir = Path(cwd).expanduser().resolve()
            if not self._ask_confirmation(f"Ejecutar en consola ({work_dir}):\n{command}"):
                return "Comando cancelado por el usuario."
            proc = subprocess.run(command, shell=True, cwd=str(work_dir), capture_output=True, text=True, timeout=timeout)
            return f"Exit: {proc.returncode}\nSTDOUT:\n{(proc.stdout or '')[:6000]}\nSTDERR:\n{(proc.stderr or '')[:3000]}".strip()
        except Exception as exc:
            return f"Error ejecutando consola: {exc}"

    def run_powershell(self, script: str, cwd: str = ".", timeout: int = 120) -> str:
        try:
            work_dir = Path(cwd).expanduser().resolve()
            if not self._ask_confirmation(f"Ejecutar PowerShell en {work_dir}:\n{script}"):
                return "PowerShell cancelado por el usuario."
            exe = "powershell" if platform.system() == "Windows" else "pwsh"
            proc = subprocess.run(
                [exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
                cwd=str(work_dir),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return f"PS Exit: {proc.returncode}\nSTDOUT:\n{(proc.stdout or '')[:6000]}\nSTDERR:\n{(proc.stderr or '')[:3000]}".strip()
        except Exception as exc:
            return f"Error ejecutando PowerShell: {exc}"

    def run_python(self, code: str, cwd: str = ".", timeout: int = 120) -> str:
        try:
            work_dir = Path(cwd).expanduser().resolve()
            if not self._ask_confirmation(f"Ejecutar Python en {work_dir}:\n{code[:400]}"):
                return "Ejecución Python cancelada por el usuario."
            if getattr(sys, "frozen", False):
                py_exe = shutil.which("python") or shutil.which("python3")
                cmd = [py_exe, "-c", code] if py_exe else [sys.executable, "--exec-py", code]
            else:
                cmd = [sys.executable, "-c", code]
            proc = subprocess.run(cmd, cwd=str(work_dir), capture_output=True, text=True, timeout=timeout)
            return f"Py Exit: {proc.returncode}\nSTDOUT:\n{(proc.stdout or '')[:6000]}\nSTDERR:\n{(proc.stderr or '')[:3000]}".strip()
        except Exception as exc:
            return f"Error ejecutando Python: {exc}"

    def web_fetch(self, url: str) -> str:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 gemini-code-agent"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            cleaned = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S | re.I)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            cleaned = re.sub(r"\s+", " ", html.unescape(cleaned)).strip()
            return cleaned[:8000]
        except Exception as exc:
            return f"Error accediendo a {url}: {exc}"

    def open_in_browser(self, url: str) -> str:
        if not self._ask_confirmation(f"Abrir en navegador: {url}"):
            return "Cancelado por el usuario."
        webbrowser.open(url)
        return f"URL abierta en el navegador: {url}"

    def github_sync(self, action: str, repo_name: str = "", branch: str = "main", commit_message: str = "") -> str:
        try:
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
            if action == "create_repo" and repo_name:
                if not self.config.github_token:
                    return "Error: configura GITHUB_TOKEN para crear repositorios desde la API."
                if not self._ask_confirmation(f"Crear repositorio en GitHub: {user}/{repo_name}"):
                    return "Cancelado por el usuario."
                payload = json.dumps({"name": repo_name, "private": False, "auto_init": True}).encode("utf-8")
                req = urllib.request.Request(
                    "https://api.github.com/user/repos",
                    data=payload,
                    headers={
                        "User-Agent": "gemini-code-agent",
                        "Authorization": f"Bearer {self.config.github_token}",
                        "Accept": "application/vnd.github+json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return f"Repositorio creado: {data.get('html_url')}"
            if action == "clone" and repo_name:
                return self.run_shell(f"git clone https://github.com/{user}/{repo_name}.git")
            if action == "pull":
                return self.run_shell(f"git pull origin {branch}")
            if action == "push":
                msg = commit_message or "Actualización desde gemini-code"
                return self.run_shell(f'git add -A && git commit -m "{msg}" && git push origin {branch}')
            return self.run_shell("git status -sb")
        except Exception as exc:
            return f"Error en github_sync: {exc}"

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
        try:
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
        except Exception as exc:
            return f"Error programando dispositivo: {exc}"

    def memory_note(self, action: str, note: str = "") -> str:
        mem_file = get_app_home() / "memory.md"
        if action == "read":
            return mem_file.read_text(encoding="utf-8") if mem_file.exists() else "(sin memoria guardada aún)"
        if action == "clear":
            mem_file.write_text("", encoding="utf-8")
            return "Memoria limpiada."
        if action == "append" and note.strip():
            prev = mem_file.read_text(encoding="utf-8") if mem_file.exists() else ""
            mem_file.write_text(prev + f"- {note.strip()}\n", encoding="utf-8")
            return "Nota guardada en memoria persistente."
        return "Acción válida: read | append | clear"

    def create_skill(self, skill_name: str, python_code: str) -> str:
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", skill_name)
        target = get_skills_dir() / f"{safe_name}.py"
        if not self._ask_confirmation(f"Guardar nueva habilidad '{safe_name}' en {target}"):
            return "Cancelado por el usuario."
        target.write_text(python_code, encoding="utf-8")
        try:
            py_compile.compile(str(target), doraise=True)
        except py_compile.PyCompileError as exc:
            target.unlink(missing_ok=True)
            return f"Error de sintaxis en la habilidad: {exc}"
        return f"Habilidad '{safe_name}' creada y verificada en {target}."

    def list_skills(self) -> str:
        files = sorted(get_skills_dir().glob("*.py"))
        return "\n".join(f"- {f.stem} ({f})" for f in files) if files else "(sin habilidades personalizadas aún)"

    def run_skill(self, skill_name: str, args_json: str = "{}") -> str:
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", skill_name)
        target = get_skills_dir() / f"{safe_name}.py"
        if not target.is_file():
            return f"Error: habilidad '{safe_name}' no encontrada."
        if not self._ask_confirmation(f"Ejecutar habilidad '{safe_name}'"):
            return "Cancelado por el usuario."
        code = target.read_text(encoding="utf-8")
        wrapper = f"import json, sys\nARGS = json.loads({args_json!r})\n" + code
        return self.run_python(wrapper)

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
            self.list_directory,
            self.find_files,
            self.read_file,
            self.write_file,
            self.edit_file,
            self.file_ops,
            self.search_code,
            self.inspect_dataset,
            self.inspect_pbix,
            self.system_diagnostics,
            self.run_shell,
            self.run_powershell,
            self.run_python,
            self.web_fetch,
            self.open_in_browser,
            self.github_sync,
            self.register_device,
            self.list_devices,
            self.program_remote_device,
            self.memory_note,
            self.create_skill,
            self.list_skills,
            self.run_skill,
            self.inspect_self_source,
            self.reprogram_self,
        ]
