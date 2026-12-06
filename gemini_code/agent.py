from __future__ import annotations

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm

from google import genai
from google.genai import types

from .config import AgentConfig, get_app_home
from .tools import ToolKit

BASE_SYSTEM_PROMPT = """Eres gemini-code, un agente autónomo senior de desarrollo de software, depuración y análisis de datos que opera directamente sobre el PC del usuario.

Ciclo obligatorio de trabajo (Planifica -> Ejecuta -> Verifica -> Corrige):
1. INSPECCIONA primero: usa list_directory, find_files, inspect_dataset, inspect_pbix o system_diagnostics antes de asumir nada.
2. PLANIFICA con precisión: divide tareas complejas en pasos concretos.
3. EJECUTA Y VERIFICA: tras escribir o editar código, ejecútalo con run_python, run_powershell o run_shell para comprobar que funciona sin errores. Si falla, lee el traceback, corrige y vuelve a probar.
4. EXPÁNTE: si necesitas una capacidad repetitiva nueva (ej. procesar un formato especial), créala con create_skill y ejecútala con run_skill.
5. AHORRA TOKENS: lee solo los rangos de líneas necesarios, usa inspect_dataset antes de procesar datos masivos y responde en español con resultados concretos y accionables.
"""


def extract_response_text(response: types.GenerateContentResponse) -> str:
    if getattr(response, "text", None):
        return response.text.strip()
    parts_text: list[str] = []
    for cand in getattr(response, "candidates", None) or []:
        content = getattr(cand, "content", None)
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "thought", False):
                continue
            txt = getattr(part, "text", None)
            if txt:
                parts_text.append(txt)
    if parts_text:
        return "\n".join(parts_text).strip()
    return "Tarea ejecutada, pero el modelo no devolvió texto adicional."


class CodingAgent:
    def __init__(self, config: AgentConfig, console: Console | None = None):
        self.config = config
        self.console = console or Console()
        self.toolkit = ToolKit(config=config, confirm_fn=self._confirm_action)
        self.client = genai.Client(api_key=config.api_key)
        self.chat = self._create_chat()

    def _confirm_action(self, summary: str) -> bool:
        self.console.print(Panel(summary, title="Confirmación requerida", border_style="yellow"))
        return Confirm.ask("¿Permitir esta acción?", default=True, console=self.console)

    def _build_system_instruction(self) -> str:
        mem_file = get_app_home() / "memory.md"
        if mem_file.exists():
            mem = mem_file.read_text(encoding="utf-8").strip()
            if mem:
                return BASE_SYSTEM_PROMPT + "\nMemoria persistente del entorno del usuario:\n" + mem[:3000]
        return BASE_SYSTEM_PROMPT

    def _create_chat(self):
        level = (self.config.thinking_level or "MEDIUM").upper()
        if level not in {"LOW", "MEDIUM", "HIGH"}:
            level = "MEDIUM"
        cfg = types.GenerateContentConfig(
            system_instruction=self._build_system_instruction(),
            tools=self.toolkit.get_callable_tools(),
            thinking_config=types.ThinkingConfig(thinking_level=level),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                maximum_remote_calls=50,
            ),
        )
        return self.client.chats.create(model=self.config.model, config=cfg)

    def set_thinking_level(self, level: str) -> None:
        self.config.thinking_level = level.upper()
        self.chat = self._create_chat()

    def ask(self, prompt: str) -> str:
        with self.console.status("[bold cyan]Planificando y ejecutando...[/bold cyan]"):
            response = self.chat.send_message(prompt)
        return extract_response_text(response)

    def run_interactive(self) -> None:
        self.console.print(Panel(f"gemini-code activo | Modelo: {self.config.model}", border_style="green"))
        while True:
            try:
                user_input = self.console.input("\ntú > ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not user_input or user_input in {"/exit", "/quit"}:
                if user_input in {"/exit", "/quit"}:
                    break
                continue
            try:
                self.console.print(Markdown(self.ask(user_input)))
            except Exception as exc:
                self.console.print(f"[red]Error:[/red] {exc}")
