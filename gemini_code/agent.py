from __future__ import annotations

import os
import sys
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm

from google import genai
from google.genai import types

from .config import AgentConfig
from .tools import ToolKit

SYSTEM_PROMPT = """Eres gemini-code, un agente de ingeniería de software autónomo en terminal y escritorio (estilo Claude Code).
Tienes capacidades reales sobre:
1. El dispositivo actual (leer, escribir, editar, buscar archivos y ejecutar comandos de terminal).
2. El GitHub del usuario (listar repositorios, clonar, hacer pull/push y compilar proyectos).
3. Otros dispositivos conectados (vía SSH/SCP, ADB para Android o puertos USB/Serial para microcontroladores como ESP32/Arduino).
4. Autorreprogramación: puedes inspeccionar y modificar tu propio código fuente (gemini_code/*.py), validando sintaxis antes de guardar.

Reglas de trabajo:
- Antes de modificar código o ejecutar comandos complejos, inspecciona los archivos relevantes.
- Verifica tus cambios ejecutando pruebas o compilación cuando sea posible.
- Responde de forma clara, directa y técnica en el idioma del usuario.
"""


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

    def _create_chat(self):
        return self.client.chats.create(
            model=self.config.model,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                tools=self.toolkit.get_callable_tools(),
                temperature=0.2,
            ),
        )

    def ask(self, prompt: str) -> str:
        with self.console.status("[bold cyan]Pensando y ejecutando herramientas...[/bold cyan]"):
            response = self.chat.send_message(prompt)
        return response.text or "(Sin respuesta de texto)"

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
