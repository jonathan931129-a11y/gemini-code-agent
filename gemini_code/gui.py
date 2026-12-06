from __future__ import annotations

import os
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk

from .agent import CodingAgent
from .config import AgentConfig


class TokenSetupDialog(ctk.CTkToplevel):
    def __init__(self, parent: ctk.CTk, config: AgentConfig, on_saved: Callable[[], None]):
        super().__init__(parent)
        self.config = config
        self.on_saved = on_saved
        self.title("Configuración inicial de Tokens - gemini-code")
        self.geometry("520x470")
        self.resizable(False, False)
        self.grab_set()

        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="both", expand=True, padx=18, pady=18)

        ctk.CTkLabel(frame, text="Configura tus Tokens", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=18, pady=(16, 4))
        ctk.CTkLabel(frame, text="Se guardan en ~/.gemini-code/.env para no volver a pedirlos.", font=ctk.CTkFont(size=12), text_color="#A0A8B8").pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkLabel(frame, text="Gemini API Key (obligatoria) *", anchor="w").pack(fill="x", padx=18)
        self.api_entry = ctk.CTkEntry(frame, placeholder_text="AIzaSy...", show="*")
        self.api_entry.pack(fill="x", padx=18, pady=(4, 12))
        if config.api_key:
            self.api_entry.insert(0, config.api_key)

        ctk.CTkLabel(frame, text="Usuario de GitHub", anchor="w").pack(fill="x", padx=18)
        self.gh_user_entry = ctk.CTkEntry(frame)
        self.gh_user_entry.pack(fill="x", padx=18, pady=(4, 12))
        self.gh_user_entry.insert(0, config.github_user or "jonathan931129-a11y")

        ctk.CTkLabel(frame, text="GitHub Token (opcional, para repos privados)", anchor="w").pack(fill="x", padx=18)
        self.gh_token_entry = ctk.CTkEntry(frame, placeholder_text="ghp_...", show="*")
        self.gh_token_entry.pack(fill="x", padx=18, pady=(4, 12))
        if config.github_token:
            self.gh_token_entry.insert(0, config.github_token)

        ctk.CTkLabel(frame, text="Modelo Gemini", anchor="w").pack(fill="x", padx=18)
        self.model_menu = ctk.CTkOptionMenu(frame, values=["gemini-2.5-pro", "gemini-2.5-flash"])
        self.model_menu.pack(fill="x", padx=18, pady=(4, 18))
        self.model_menu.set(config.model or "gemini-2.5-pro")

        ctk.CTkButton(frame, text="Guardar y comenzar", height=40, font=ctk.CTkFont(size=14, weight="bold"), command=self._save).pack(fill="x", padx=18, pady=(4, 16))

    def _save(self) -> None:
        api_key = self.api_entry.get().strip()
        if not api_key:
            messagebox.showerror("Falta API Key", "Debes ingresar tu GEMINI_API_KEY.", parent=self)
            return
        self.config.save_credentials(api_key, self.gh_user_entry.get().strip(), self.gh_token_entry.get().strip(), self.model_menu.get())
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
        self.title("gemini-code · Agente Multi-Dispositivo")
        self.geometry("1100x720")
        self._build_layout()
        if not self.config.api_key:
            self.after(150, self.open_token_setup)
        else:
            self._init_agent()

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=250, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(sidebar, text="gemini-code", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w", padx=18, pady=(20, 2))
        ctk.CTkLabel(sidebar, text=f"GitHub: {self.config.github_user}", font=ctk.CTkFont(size=12), text_color="#9AA4B2").pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkButton(sidebar, text="Configurar Tokens", command=self.open_token_setup).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Cambiar Carpeta", command=self.pick_workspace).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Mis Repos GitHub", command=lambda: self.send_quick_prompt("Lista mis repositorios en GitHub.")).pack(fill="x", padx=16, pady=5)
        ctk.CTkButton(sidebar, text="Detectar Dispositivos", command=lambda: self.send_quick_prompt("Lista dispositivos registrados y conectados.")).pack(fill="x", padx=16, pady=5)

        self.auto_var = ctk.BooleanVar(value=self.config.auto_approve)
        ctk.CTkSwitch(sidebar, text="Auto-aprobar", variable=self.auto_var, command=lambda: setattr(self.config, "auto_approve", self.auto_var.get())).pack(anchor="w", padx=18, pady=(18, 6))

        main_area = ctk.CTkFrame(self, fg_color="transparent")
        main_area.grid(row=0, column=1, sticky="nsew", padx=14, pady=14)
        main_area.grid_rowconfigure(1, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        topbar = ctk.CTkFrame(main_area, height=44, corner_radius=10)
        topbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.status_label = ctk.CTkLabel(topbar, text="Listo", font=ctk.CTkFont(size=13))
        self.status_label.pack(side="left", padx=14, pady=8)

        self.chat_feed = ctk.CTkScrollableFrame(main_area, corner_radius=10)
        self.chat_feed.grid(row=1, column=0, sticky="nsew")

        input_frame = ctk.CTkFrame(main_area, corner_radius=10)
        input_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        input_frame.grid_columnconfigure(0, weight=1)

        self.input_box = ctk.CTkTextbox(input_frame, height=74, wrap="word")
        self.input_box.grid(row=0, column=0, sticky="ew", padx=(10, 8), pady=10)
        self.input_box.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(input_frame, text="Enviar", width=110, height=44, command=self.on_send)
        self.send_btn.grid(row=0, column=1, padx=(0, 10), pady=10)

    def open_token_setup(self) -> None:
        TokenSetupDialog(self, self.config, on_saved=self._init_agent)

    def pick_workspace(self) -> None:
        folder = filedialog.askdirectory(initialdir=str(self.config.workspace_dir))
        if folder:
            os.chdir(folder)
            self._append_message("Sistema", f"Carpeta cambiada a: {folder}", is_user=False)

    def _init_agent(self) -> None:
        self.agent = CodingAgent(config=self.config)
        self.agent.toolkit.confirm_fn = self._confirm_from_worker
        self.status_label.configure(text=f"Conectado · {self.config.model}")
        self._append_message("gemini-code", "¡Listo! Credenciales guardadas. Ya puedes programar este equipo, otros dispositivos y autorreprogramarme.", is_user=False)

    def _confirm_from_worker(self, summary: str) -> bool:
        decision = {"ok": False}
        event = threading.Event()
        self.after(0, lambda: (decision.__setitem__("ok", messagebox.askyesno("Confirmar acción", summary, parent=self)), event.set()))
        event.wait()
        return decision["ok"]

    def _append_message(self, sender: str, text: str, is_user: bool) -> None:
        card = ctk.CTkFrame(self.chat_feed, fg_color="#1F3A5F" if is_user else "#23272F", corner_radius=10)
        card.pack(fill="x", padx=8, pady=6)
        ctk.CTkLabel(card, text=sender, font=ctk.CTkFont(size=12, weight="bold"), text_color="#93C5FD" if is_user else "#86EFAC").pack(anchor="w", padx=12, pady=(8, 2))
        ctk.CTkLabel(card, text=text, font=ctk.CTkFont(size=13), justify="left", wraplength=740).pack(anchor="w", padx=12, pady=(0, 10))
        self.after(50, lambda: self.chat_feed._parent_canvas.yview_moveto(1.0))

    def _on_enter_pressed(self, event: tk.Event) -> str | None:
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
        self.status_label.configure(text="Ejecutando...")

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
        self.status_label.configure(text=f"Listo · {self.config.model}")


def launch_gui(config: AgentConfig) -> None:
    GeminiCodeGUI(config=config).mainloop()
