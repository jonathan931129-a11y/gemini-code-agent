from __future__ import annotations

import os
import threading
import tkinter as tk_mod
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
from google import genai

from .agent import CodingAgent
from .config import AgentConfig

DEFAULT_MODELS = ["gemini-4-hydrogen", "gemini-3.5-flash-lite", "gemini-3.5-flash"]


def discover_and_test_models(api_key: str) -> tuple[list[str], str]:
    client = genai.Client(api_key=api_key)
    candidates: list[str] = []
    for m in client.models.list():
        name = (getattr(m, "name", "") or "").replace("models/", "")
        actions = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None) or []
        if "gemini" in name.lower() and (not actions or "generateContent" in actions):
            if not any(skip in name.lower() for skip in ("embedding", "imagen", "veo", "tts", "audio", "robotics")):
                candidates.append(name)

    def sort_key(s: str) -> tuple[bool, bool, bool, str]:
        return ("hydrogen" not in s, "4" not in s, "3.5" not in s, s)

    candidates.sort(key=sort_key)
    working: list[str] = []
    for model_id in candidates[:10]:
        try:
            client.models.generate_content(model=model_id, contents="OK")
            working.append(model_id)
        except Exception:
            continue

    if not working:
        return [], "Ningún modelo respondió a la prueba rápida. Verifica tu API key."
    return working, f"{len(working)} modelo(s) verificado(s) y funcionando."


class TokenSetupDialog(ctk.CTkToplevel):
    def __init__(self, parent: ctk.CTk, config: AgentConfig, on_saved: Callable[[], None]):
        super().__init__(parent)
        self.config = config
        self.on_saved = on_saved
        self.title("Configuración de Tokens y Modelo - gemini-code")
        self.geometry("540x560")
        self.resizable(False, False)
        self.grab_set()

        frame = ctk.CTkFrame(self, corner_radius=12, fg_color="#111827")
        frame.pack(fill="both", expand=True, padx=16, pady=16)

        ctk.CTkLabel(frame, text="Configura tus Tokens", font=ctk.CTkFont(size=20, weight="bold"), text_color="#38BDF8").pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(frame, text="Se guardan en ~/.gemini-code/.env para no volver a pedirlos.", font=ctk.CTkFont(size=12), text_color="#94A3B8").pack(anchor="w", padx=18, pady=(0, 12))

        ctk.CTkLabel(frame, text="Gemini API Key (obligatoria) *", anchor="w").pack(fill="x", padx=18)
        self.api_entry = ctk.CTkEntry(frame, placeholder_text="AIzaSy...", show="*")
        self.api_entry.pack(fill="x", padx=18, pady=(4, 8))
        if config.api_key:
            self.api_entry.insert(0, config.api_key)

        self.detect_btn = ctk.CTkButton(
            frame,
            text="Detectar y probar modelos disponibles",
            fg_color="#0284C7",
            hover_color="#0369A1",
            command=self._on_detect_models,
        )
        self.detect_btn.pack(fill="x", padx=18, pady=(0, 6))

        self.model_status = ctk.CTkLabel(frame, text="Pulsa el botón para probar qué modelos soporta tu API Key.", font=ctk.CTkFont(size=11), text_color="#94A3B8")
        self.model_status.pack(anchor="w", padx=18, pady=(0, 10))

        ctk.CTkLabel(frame, text="Modelo Gemini", anchor="w").pack(fill="x", padx=18)
        initial_model = config.model if config.model in DEFAULT_MODELS else DEFAULT_MODELS[0]
        self.model_menu = ctk.CTkOptionMenu(frame, values=DEFAULT_MODELS)
        self.model_menu.pack(fill="x", padx=18, pady=(4, 10))
        self.model_menu.set(initial_model)

        ctk.CTkLabel(frame, text="Nivel de Razonamiento (LOW ahorra tokens, HIGH = máxima profundidad)", anchor="w").pack(fill="x", padx=18)
        self.think_menu = ctk.CTkOptionMenu(frame, values=["LOW", "MEDIUM", "HIGH"])
        self.think_menu.pack(fill="x", padx=18, pady=(4, 10))
        self.think_menu.set(config.thinking_level or "MEDIUM")

        ctk.CTkLabel(frame, text="Usuario de GitHub", anchor="w").pack(fill="x", padx=18)
        self.gh_user_entry = ctk.CTkEntry(frame)
        self.gh_user_entry.pack(fill="x", padx=18, pady=(4, 10))
        self.gh_user_entry.insert(0, config.github_user or "jonathan931129-a11y")

        ctk.CTkLabel(frame, text="GitHub Token (opcional, para crear repos y subir apps web)", anchor="w").pack(fill="x", padx=18)
        self.gh_token_entry = ctk.CTkEntry(frame, placeholder_text="ghp_...", show="*")
        self.gh_token_entry.pack(fill="x", padx=18, pady=(4, 14))
        if config.github_token:
            self.gh_token_entry.insert(0, config.github_token)

        ctk.CTkButton(frame, text="Guardar y comenzar", height=40, fg_color="#2563EB", hover_color="#1D4ED8", font=ctk.CTkFont(size=14, weight="bold"), command=self._save).pack(fill="x", padx=18, pady=(4, 16))

    def _on_detect_models(self) -> None:
        api_key = self.api_entry.get().strip()
        if not api_key:
            messagebox.showerror("Falta API Key", "Ingresa tu GEMINI_API_KEY primero.", parent=self)
            return
        self.detect_btn.configure(state="disabled", text="Probando modelos...")
        self.model_status.configure(text="Consultando API y ejecutando prueba rápida...", text_color="#38BDF8")

        def worker() -> None:
            try:
                working, msg = discover_and_test_models(api_key)
            except Exception as exc:
                working, msg = [], f"Error consultando modelos: {exc}"
            self.after(0, lambda: self._on_models_detected(working, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_models_detected(self, working: list[str], msg: str) -> None:
        self.detect_btn.configure(state="normal", text="Detectar y probar modelos disponibles")
        if working:
            self.model_menu.configure(values=working)
            self.model_menu.set(working[0])
            self.model_status.configure(text=msg, text_color="#34D399")
        else:
            self.model_status.configure(text=msg, text_color="#F87171")

    def _save(self) -> None:
        api_key = self.api_entry.get().strip()
        if not api_key:
            messagebox.showerror("Falta API Key", "Debes ingresar tu GEMINI_API_KEY.", parent=self)
            return
        self.config.save_credentials(
            api_key,
            self.gh_user_entry.get().strip(),
            self.gh_token_entry.get().strip(),
            self.model_menu.get(),
            self.think_menu.get(),
        )
        self.destroy()
        self.on_saved()


class GeminiCodeGUI(ctk.CTk):
    def __init__(self, config: AgentConfig):
        super().__init__()
        self.config = config
        self.agent: CodingAgent | None = None
        self.is_busy = False
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color="#0F172A")
        self.title("gemini-code · Agente Autónomo Multi-Dispositivo")
        self.geometry("1160x760")
        self._build_layout()
        if not self.config.api_key:
            self.after(150, self.open_token_setup)
        else:
            self._init_agent()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=270, corner_radius=0, fg_color="#111827")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(sidebar, text="gemini-code", font=ctk.CTkFont(size=24, weight="bold"), text_color="#38BDF8").pack(anchor="w", padx=18, pady=(20, 2))
        ctk.CTkLabel(sidebar, text=f"GitHub: {self.config.github_user}", font=ctk.CTkFont(size=12), text_color="#94A3B8").pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkButton(sidebar, text="Configurar Tokens y Modelo", fg_color="#2563EB", hover_color="#1D4ED8", command=self.open_token_setup).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Cambiar Carpeta de Trabajo", fg_color="#1E293B", hover_color="#334155", command=self.pick_workspace).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Mis Repositorios GitHub", fg_color="#0891B2", hover_color="#0E7490", command=lambda: self.send_quick_prompt("Lista mis repositorios en GitHub.")).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Detectar Dispositivos", fg_color="#0891B2", hover_color="#0E7490", command=lambda: self.send_quick_prompt("Lista dispositivos registrados y conectados.")).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Analizar Archivo PBIX", fg_color="#7C3AED", hover_color="#6D28D9", command=self.pick_pbix).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Ver Mis Skills", fg_color="#1E293B", hover_color="#334155", command=lambda: self.send_quick_prompt("Lista mis habilidades personalizadas y herramientas actuales.")).pack(fill="x", padx=16, pady=5)

        self.auto_var = ctk.BooleanVar(value=self.config.auto_approve)
        ctk.CTkSwitch(
            sidebar,
            text="Auto-aprobar acciones",
            variable=self.auto_var,
            progress_color="#EF4444",
            command=self._toggle_auto,
        ).pack(anchor="w", padx=18, pady=(18, 4))

        ctk.CTkLabel(
            sidebar,
            text="Con auto-aprobar desactivado confirmarás cada comando.",
            font=ctk.CTkFont(size=10),
            text_color="#64748B",
            wraplength=230,
            justify="left",
        ).pack(anchor="w", padx=18, pady=(0, 12))

        main_area = ctk.CTkFrame(self, fg_color="transparent")
        main_area.grid(row=0, column=1, sticky="nsew", padx=16, pady=16)
        main_area.grid_rowconfigure(1, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        topbar = ctk.CTkFrame(main_area, height=48, corner_radius=10, fg_color="#1E293B")
        topbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.status_label = ctk.CTkLabel(topbar, text="Listo", font=ctk.CTkFont(size=13, weight="bold"), text_color="#E2E8F0")
        self.status_label.pack(side="left", padx=14, pady=10)

        self.think_switch = ctk.CTkSegmentedButton(
            topbar,
            values=["LOW", "MEDIUM", "HIGH"],
            command=self._on_think_change,
        )
        self.think_switch.set(self.config.thinking_level or "MEDIUM")
        self.think_switch.pack(side="right", padx=12, pady=8)

        self.chat_feed = ctk.CTkScrollableFrame(main_area, corner_radius=12, fg_color="#0B1120")
        self.chat_feed.grid(row=1, column=0, sticky="nsew")

        input_frame = ctk.CTkFrame(main_area, corner_radius=12, fg_color="#1E293B")
        input_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        input_frame.grid_columnconfigure(0, weight=1)

        self.input_box = ctk.CTkTextbox(input_frame, height=80, wrap="word", fg_color="#0F172A", border_width=1, border_color="#334155")
        self.input_box.grid(row=0, column=0, sticky="ew", padx=(12, 10), pady=10)
        self.input_box.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(input_frame, text="Enviar", width=120, height=46, fg_color="#2563EB", hover_color="#1D4ED8", font=ctk.CTkFont(size=14, weight="bold"), command=self.on_send)
        self.send_btn.grid(row=0, column=1, padx=(0, 12), pady=10)

    def _toggle_auto(self) -> None:
        val = self.auto_var.get()
        if val:
            ok = messagebox.askyesno(
                "Asumir riesgo de ejecución automática",
                "Al activar Auto-aprobar, el agente podrá leer/escribir archivos y ejecutar PowerShell o Python sin preguntar en cada paso.\n\n¿Deseas activarlo?",
                parent=self,
            )
            if not ok:
                self.auto_var.set(False)
                return
        self.config.auto_approve = val

    def _on_think_change(self, level: str) -> None:
        if self.agent:
            self.agent.set_thinking_level(level)
        self.status_label.configure(text=f"Conectado · {self.config.model} · Razonamiento {level}")

    def open_token_setup(self) -> None:
        TokenSetupDialog(self, self.config, on_saved=self._init_agent)

    def pick_workspace(self) -> None:
        folder = filedialog.askdirectory(initialdir=str(self.config.workspace_dir))
        if folder:
            os.chdir(folder)
            self._append_message("Sistema", f"Carpeta de trabajo cambiada a: {folder}", is_user=False)

    def pick_pbix(self) -> None:
        fpath = filedialog.askopenfilename(filetypes=[("Power BI", "*.pbix"), ("Todos", "*.*")])
        if fpath:
            self.send_quick_prompt(f"Inspecciona este archivo PBIX, interpreta su modelo y dame recomendaciones para optimizar su rendimiento y DAX: {fpath}")

    def _init_agent(self) -> None:
        self.agent = CodingAgent(config=self.config)
        self.agent.toolkit.confirm_fn = self._confirm_from_worker
        self.status_label.configure(text=f"Conectado · {self.config.model} · Razonamiento {self.config.thinking_level}")
        self._append_message(
            "gemini-code",
            "¡Listo! Tengo acceso a archivos del equipo, PowerShell, Python, web, análisis de .pbix, GitHub y creación de skills.",
            is_user=False,
        )

    def _confirm_from_worker(self, summary: str) -> bool:
        decision = {"ok": False}
        event = threading.Event()
        self.after(0, lambda: (decision.__setitem__("ok", messagebox.askyesno("Confirmar acción (riesgo asumido por el usuario)", summary, parent=self)), event.set()))
        event.wait()
        return decision["ok"]

    def _append_message(self, sender: str, text: str, is_user: bool) -> None:
        card = ctk.CTkFrame(
            self.chat_feed,
            fg_color="#1E3A8A" if is_user else "#1E293B",
            corner_radius=12,
            border_width=1,
            border_color="#3B82F6" if is_user else "#334155",
        )
        card.pack(fill="x", padx=10, pady=6)
        ctk.CTkLabel(card, text=sender, font=ctk.CTkFont(size=12, weight="bold"), text_color="#93C5FD" if is_user else "#38BDF8").pack(anchor="w", padx=14, pady=(8, 2))
        ctk.CTkLabel(card, text=text, font=ctk.CTkFont(size=13), text_color="#F8FAFC", justify="left", wraplength=760).pack(anchor="w", padx=14, pady=(0, 10))
        self.after(50, lambda: self.chat_feed._parent_canvas.yview_moveto(1.0))

    def _on_enter_pressed(self, event: tk_mod.Event) -> str | None:
        if not (event.state & 0x1):
            self.on_send()
            return "break"
        return None

    def send_quick_prompt(self, prompt: str) -> None:
        self.input_box.delete("1.0", "end")
        self.input_box.insert("1.0", prompt)
        self.on_send()

    def on_send(self) -> None:
        if self.is_busy or not self.agent:
            if not self.agent:
                self.open_token_setup()
            return
        prompt = self.input_box.get("1.0", "end").strip()
        if not prompt:
            return
        self.input_box.delete("1.0", "end")
        self._append_message("Tú", prompt, is_user=True)
        self.is_busy = True
        self.send_btn.configure(state="disabled")
        self.status_label.configure(text="Pensando y ejecutando herramientas...")

        def worker() -> None:
            try:
                res = self.agent.ask(prompt)  # type: ignore[union-attr]
            except Exception as exc:
                res = f"Error: {exc}"
            self.after(0, lambda: self._on_response(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_response(self, response: str) -> None:
        self._append_message("gemini-code", response, is_user=False)
        self.is_busy = False
        self.send_btn.configure(state="normal")
        self.status_label.configure(text=f"Conectado · {self.config.model} · Razonamiento {self.config.thinking_level}")


def launch_gui(config: AgentConfig) -> None:
    GeminiCodeGUI(config=config).mainloop()
