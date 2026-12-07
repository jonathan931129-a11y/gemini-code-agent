from __future__ import annotations

import os
import threading
import time
import tkinter as tk_mod
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk
from google import genai

from .agent import CodingAgent, _ai_evaluate_models, discover_and_test_aux_models
from .config import AUX_PROVIDERS, AgentConfig

DEFAULT_MODELS = ["gemini-4-hydrogen", "gemini-3.5-flash-lite", "gemini-3.5-flash"]
DEFAULT_FAST_MODELS = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-4-hydrogen"]


def discover_and_test_models(api_key: str) -> tuple[list[str], dict[str, dict], str]:
    client = genai.Client(api_key=api_key)
    candidates: list[str] = []
    for m in client.models.list():
        name = (getattr(m, "name", "") or "").replace("models/", "")
        actions = getattr(m, "supported_actions", None) or getattr(m, "supported_generation_methods", None) or []
        if "gemini" in name.lower() and (not actions or "generateContent" in actions):
            if not any(skip in name.lower() for skip in ("embedding", "imagen", "veo", "tts", "audio", "robotics")):
                candidates.append(name)

    candidates.sort(key=lambda s: ("hydrogen" not in s, "4" not in s, "3.5" not in s, s))
    latencies: dict[str, int] = {}
    for model_id in candidates[:8]:
        try:
            t0 = time.perf_counter()
            client.models.generate_content(model=model_id, contents="OK")
            latencies[model_id] = int((time.perf_counter() - t0) * 1000)
        except Exception:
            continue
    if not latencies:
        return [], {}, "Ningún modelo respondió. Verifica tu API key."

    fastest = min(latencies, key=lambda k: latencies[k])
    profiles = _ai_evaluate_models(
        latencies,
        lambda p: client.models.generate_content(model=fastest, contents=p).text or "",
    )
    working = sorted(latencies.keys(), key=lambda m: (profiles[m]["codigo"] + profiles[m]["datos_bi"], -latencies[m]), reverse=True)
    best_light = min((m for m in working if profiles[m]["tier"] == "LIGERO"), key=lambda m: latencies[m], default=fastest)
    best_heavy = working[0]
    msg = f"{len(working)} activos | Ligero: {best_light} ({latencies[best_light]}ms) | Pesado: {best_heavy}"
    return working, profiles, msg


class AgentBuilderDialog(ctk.CTkToplevel):
    """Constructor rápido para programar y lanzar agentes con tareas fáciles o complejas."""

    def __init__(self, parent: ctk.CTk, config: AgentConfig, on_run: Callable[[str, str], None]):
        super().__init__(parent)
        self.config = config
        self.on_run = on_run
        self.title("Programar Agente Rápido / Complejo")
        self.geometry("520x460")
        self.configure(fg_color="#131314")
        self.grab_set()

        box = ctk.CTkFrame(self, fg_color="#1E1F20", corner_radius=12)
        box.pack(fill="both", expand=True, padx=14, pady=14)

        ctk.CTkLabel(box, text="Programar o Ejecutar Agente", font=ctk.CTkFont(size=18, weight="bold"), text_color="#A8C7FA").pack(anchor="w", padx=14, pady=(12, 6))

        presets = self.config.load_agent_presets()
        names = list(presets.keys()) or ["Nuevo Agente"]
        ctk.CTkLabel(box, text="Agentes guardados", anchor="w").pack(fill="x", padx=14)
        self.preset_menu = ctk.CTkOptionMenu(box, values=names, command=self._on_pick_preset)
        self.preset_menu.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(box, text="Nombre del Agente", anchor="w").pack(fill="x", padx=14)
        self.name_entry = ctk.CTkEntry(box, placeholder_text="Ej. Auditor DAX / Limpiador Descargas")
        self.name_entry.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(box, text="Complejidad (auto, facil -> modelo ligero, compleja -> modelo pesado)", anchor="w").pack(fill="x", padx=14)
        self.comp_menu = ctk.CTkOptionMenu(box, values=["auto", "facil", "compleja"])
        self.comp_menu.pack(fill="x", padx=14, pady=(4, 8))

        ctk.CTkLabel(box, text="Instrucción / Tarea del Agente", anchor="w").pack(fill="x", padx=14)
        self.goal_box = ctk.CTkTextbox(box, height=110, fg_color="#131314", border_width=1, border_color="#37393B")
        self.goal_box.pack(fill="both", expand=True, padx=14, pady=(4, 10))

        btns = ctk.CTkFrame(box, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 12))
        btns.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(btns, text="Guardar", fg_color="#333537", command=self._save_only).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkButton(btns, text="Guardar y Ejecutar Ahora", fg_color="#1A73E8", font=ctk.CTkFont(weight="bold"), command=self._save_and_run).grid(row=0, column=1, sticky="ew", padx=(6, 0))

        if presets:
            self._on_pick_preset(names[0])

    def _on_pick_preset(self, name: str) -> None:
        presets = self.config.load_agent_presets()
        info = presets.get(name, {})
        self.name_entry.delete(0, "end")
        self.name_entry.insert(0, name)
        self.comp_menu.set(info.get("complexity", "auto"))
        self.goal_box.delete("1.0", "end")
        self.goal_box.insert("1.0", info.get("goal", ""))

    def _save_only(self) -> tuple[str, str]:
        name = self.name_entry.get().strip() or "Agente Rápido"
        goal = self.goal_box.get("1.0", "end").strip()
        comp = self.comp_menu.get()
        if goal:
            presets = self.config.load_agent_presets()
            presets[name] = {"goal": goal, "complexity": comp}
            self.config.save_agent_presets(presets)
        return goal, comp

    def _save_and_run(self) -> None:
        goal, comp = self._save_only()
        if not goal:
            messagebox.showerror("Falta tarea", "Escribe la instrucción del agente.", parent=self)
            return
        self.destroy()
        self.on_run(goal, comp)


class TokenSetupDialog(ctk.CTkToplevel):
    """Ventana desplazable con botón Aceptar fijo abajo para cualquier escala de pantalla."""

    def __init__(self, parent: ctk.CTk, config: AgentConfig, on_saved: Callable[[], None]):
        super().__init__(parent)
        self.config = config
        self.on_saved = on_saved
        self.title("Configuración de Modelos y API - gemini-code")
        self.geometry("600x680")
        self.minsize(500, 500)
        self.resizable(True, True)
        self.grab_set()
        self.configure(fg_color="#131314")

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        scroll = ctk.CTkScrollableFrame(self, fg_color="#1E1F20", corner_radius=12)
        scroll.grid(row=0, column=0, sticky="nsew", padx=14, pady=(14, 8))

        ctk.CTkLabel(scroll, text="Configuración de API y Modelos", font=ctk.CTkFont(size=19, weight="bold"), text_color="#A8C7FA").pack(anchor="w", padx=14, pady=(10, 4))

        ctk.CTkLabel(scroll, text="Gemini API Key *", anchor="w").pack(fill="x", padx=14, pady=(6, 0))
        self.api_entry = ctk.CTkEntry(scroll, placeholder_text="AIzaSy...", show="*")
        self.api_entry.pack(fill="x", padx=14, pady=(4, 6))
        if config.api_key:
            self.api_entry.insert(0, config.api_key)

        self.detect_btn = ctk.CTkButton(scroll, text="Detectar, probar y calificar modelos Gemini", fg_color="#0B57D0", command=self._on_detect_models)
        self.detect_btn.pack(fill="x", padx=14, pady=(0, 4))

        self.model_status = ctk.CTkLabel(scroll, text="Pulsa para verificar cuáles modelos son ligeros/pesados y calificarlos.", font=ctk.CTkFont(size=11), text_color="#9AA0A6")
        self.model_status.pack(anchor="w", padx=14, pady=(0, 8))

        ctk.CTkLabel(scroll, text="Modelo Fuerte (Tareas pesadas: Power BI, código complejo)", anchor="w").pack(fill="x", padx=14)
        self.model_menu = ctk.CTkOptionMenu(scroll, values=DEFAULT_MODELS)
        self.model_menu.pack(fill="x", padx=14, pady=(4, 8))
        self.model_menu.set(config.model if config.model in DEFAULT_MODELS else DEFAULT_MODELS[0])

        ctk.CTkLabel(scroll, text="Modelo Rápido (Tareas simples: leer carpetas, consultas rápidas)", anchor="w").pack(fill="x", padx=14)
        self.fast_model_menu = ctk.CTkOptionMenu(scroll, values=DEFAULT_FAST_MODELS)
        self.fast_model_menu.pack(fill="x", padx=14, pady=(4, 8))
        self.fast_model_menu.set(config.fast_model if config.fast_model in DEFAULT_FAST_MODELS else DEFAULT_FAST_MODELS[0])

        self.auto_route_var = ctk.BooleanVar(value=config.auto_route)
        ctk.CTkCheckBox(scroll, text="Enrutamiento automático (redirige al modelo mejor calificado)", variable=self.auto_route_var).pack(anchor="w", padx=14, pady=(2, 8))

        ctk.CTkLabel(scroll, text="Nivel de Razonamiento (Modelo Fuerte)", anchor="w").pack(fill="x", padx=14)
        self.think_menu = ctk.CTkOptionMenu(scroll, values=["LOW", "MEDIUM", "HIGH"])
        self.think_menu.pack(fill="x", padx=14, pady=(4, 8))
        self.think_menu.set(config.thinking_level or "LOW")

        ctk.CTkLabel(scroll, text="Límite TPM para barra visual (Free Tier = 250000)", anchor="w").pack(fill="x", padx=14)
        self.tpm_entry = ctk.CTkEntry(scroll, placeholder_text="250000")
        self.tpm_entry.pack(fill="x", padx=14, pady=(4, 10))
        self.tpm_entry.insert(0, str(config.tpm_limit))

        ctk.CTkLabel(scroll, text="--- 2da IA Gratuita / Local (Depurador y Control) ---", text_color="#7FCFB6", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=14, pady=(8, 4))
        self.aux_provider_menu = ctk.CTkOptionMenu(scroll, values=list(AUX_PROVIDERS.keys()), command=self._on_aux_change)
        self.aux_provider_menu.pack(fill="x", padx=14, pady=(2, 6))
        self.aux_provider_menu.set(config.aux_provider if config.aux_provider in AUX_PROVIDERS else "none")

        self.aux_url_entry = ctk.CTkEntry(scroll, placeholder_text="URL base del proveedor (se llena automático)")
        self.aux_url_entry.pack(fill="x", padx=14, pady=(2, 6))
        self.aux_url_entry.insert(0, config.aux_base_url)

        self.aux_key_entry = ctk.CTkEntry(scroll, placeholder_text="API Key gratuita (nvapi-..., gsk_..., sk-or-..., vacío en Ollama)", show="*")
        self.aux_key_entry.pack(fill="x", padx=14, pady=(2, 6))
        if config.aux_api_key:
            self.aux_key_entry.insert(0, config.aux_api_key)

        self.aux_detect_btn = ctk.CTkButton(scroll, text="Detectar, probar y calificar modelos (2da IA)", fg_color="#137333", hover_color="#188038", command=self._on_detect_aux_models)
        self.aux_detect_btn.pack(fill="x", padx=14, pady=(2, 4))

        self.aux_status = ctk.CTkLabel(scroll, text="Elige proveedor, pega tu API key y pulsa detectar.", font=ctk.CTkFont(size=11), text_color="#9AA0A6")
        self.aux_status.pack(anchor="w", padx=14, pady=(0, 6))

        ctk.CTkLabel(scroll, text="Modelo de 2da IA seleccionado", anchor="w").pack(fill="x", padx=14)
        self.aux_model_combo = ctk.CTkComboBox(scroll, values=[config.aux_model or "qwen/qwen2.5-coder-32b-instruct"])
        self.aux_model_combo.pack(fill="x", padx=14, pady=(4, 6))
        self.aux_model_combo.set(config.aux_model)

        self.compress_var = ctk.BooleanVar(value=config.use_aux_compressor)
        ctk.CTkCheckBox(scroll, text="Usar 2da IA para clasificar y depurar instrucciones antes de Gemini", variable=self.compress_var).pack(anchor="w", padx=14, pady=(2, 10))

        ctk.CTkLabel(scroll, text="Usuario GitHub y Token (opcional)", anchor="w").pack(fill="x", padx=14)
        self.gh_user_entry = ctk.CTkEntry(scroll)
        self.gh_user_entry.pack(fill="x", padx=14, pady=(4, 6))
        self.gh_user_entry.insert(0, config.github_user or "jonathan931129-a11y")

        self.gh_token_entry = ctk.CTkEntry(scroll, placeholder_text="ghp_...", show="*")
        self.gh_token_entry.pack(fill="x", padx=14, pady=(2, 10))
        if config.github_token:
            self.gh_token_entry.insert(0, config.github_token)

        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=1, column=0, sticky="ew", padx=14, pady=(4, 14))
        footer.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(footer, text="Cancelar", height=40, fg_color="#333537", command=self.destroy).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkButton(footer, text="Aceptar y Guardar", height=40, fg_color="#1A73E8", hover_color="#1558B0", font=ctk.CTkFont(size=14, weight="bold"), command=self._save).grid(row=0, column=1, sticky="ew", padx=(6, 0))

    def _on_aux_change(self, val: str) -> None:
        preset = AUX_PROVIDERS.get(val, {})
        url = preset.get("base_url", "")
        model = preset.get("default_model", "")
        self.aux_url_entry.delete(0, "end")
        if url:
            self.aux_url_entry.insert(0, url)
        if model:
            self.aux_model_combo.configure(values=[model])
            self.aux_model_combo.set(model)
        self.aux_status.configure(text=preset.get("label", val), text_color="#A8C7FA")

    def _on_detect_models(self) -> None:
        api_key = self.api_entry.get().strip()
        if not api_key:
            messagebox.showerror("Falta API Key", "Ingresa tu GEMINI_API_KEY primero.", parent=self)
            return
        self.detect_btn.configure(state="disabled", text="Probando y calificando...")
        self.model_status.configure(text="Evaluando modelos Gemini...", text_color="#A8C7FA")

        def worker() -> None:
            try:
                working, profiles, msg = discover_and_test_models(api_key)
                if profiles:
                    all_p = self.config.load_model_profiles()
                    all_p["gemini"] = profiles
                    self.config.save_model_profiles(all_p)
            except Exception as exc:
                working, profiles, msg = [], {}, f"Error: {exc}"
            self.after(0, lambda: self._on_models_detected(working, profiles, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_models_detected(self, working: list[str], profiles: dict, msg: str) -> None:
        self.detect_btn.configure(state="normal", text="Detectar, probar y calificar modelos Gemini")
        if working:
            self.model_menu.configure(values=working)
            self.model_menu.set(working[0])
            self.fast_model_menu.configure(values=working)
            light = next((m for m in working if profiles.get(m, {}).get("tier") == "LIGERO"), working[-1])
            self.fast_model_menu.set(light)
            self.model_status.configure(text=msg, text_color="#81C995")
        else:
            self.model_status.configure(text=msg, text_color="#F28B82")

    def _on_detect_aux_models(self) -> None:
        provider = self.aux_provider_menu.get()
        if provider == "none":
            messagebox.showinfo("Proveedor desactivado", "Selecciona un proveedor gratuito o local primero.", parent=self)
            return
        base_url = self.aux_url_entry.get().strip()
        api_key = self.aux_key_entry.get().strip()
        if provider != "ollama_local" and not api_key:
            messagebox.showerror("Falta API Key", f"Ingresa la API Key de {provider} primero.", parent=self)
            return

        self.aux_detect_btn.configure(state="disabled", text="Probando y calificando...")
        self.aux_status.configure(text=f"Evaluando modelos en {provider}...", text_color="#A8C7FA")

        def worker() -> None:
            try:
                working, profiles, msg = discover_and_test_aux_models(base_url, api_key)
                if profiles:
                    all_p = self.config.load_model_profiles()
                    all_p["aux"] = profiles
                    self.config.save_model_profiles(all_p)
            except Exception as exc:
                working, profiles, msg = [], {}, f"Error: {exc}"
            self.after(0, lambda: self._on_aux_detected(working, msg))

        threading.Thread(target=worker, daemon=True).start()

    def _on_aux_detected(self, working: list[str], msg: str) -> None:
        self.aux_detect_btn.configure(state="normal", text="Detectar, probar y calificar modelos (2da IA)")
        if working:
            self.aux_model_combo.configure(values=working)
            self.aux_model_combo.set(working[0])
            self.aux_status.configure(text=msg, text_color="#81C995")
        else:
            self.aux_status.configure(text=msg, text_color="#F28B82")

    def _save(self) -> None:
        api_key = self.api_entry.get().strip()
        if not api_key:
            messagebox.showerror("Falta API Key", "Debes ingresar tu GEMINI_API_KEY.", parent=self)
            return
        try:
            tpm_val = int(self.tpm_entry.get().strip() or "250000")
        except ValueError:
            tpm_val = 250000
        self.config.save_credentials(
            api_key=api_key,
            github_user=self.gh_user_entry.get().strip(),
            github_token=self.gh_token_entry.get().strip(),
            model=self.model_menu.get(),
            fast_model=self.fast_model_menu.get(),
            auto_route=self.auto_route_var.get(),
            tpm_limit=tpm_val,
            thinking_level=self.think_menu.get(),
            aux_provider=self.aux_provider_menu.get(),
            aux_api_key=self.aux_key_entry.get().strip(),
            aux_base_url=self.aux_url_entry.get().strip(),
            aux_model=self.aux_model_combo.get().strip(),
            use_aux_compressor=self.compress_var.get(),
        )
        self.destroy()
        self.on_saved()


class GeminiCodeGUI(ctk.CTk):
    def __init__(self, config: AgentConfig):
        super().__init__()
        self.config = config
        self.agent: CodingAgent | None = None
        self.is_busy = False
        self.attached_files: list[str] = []

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.configure(fg_color="#131314")
        self.title("gemini-code · Asistente Autónomo")
        self.geometry("1200x800")
        self._build_layout()

        if not self.config.api_key:
            self.after(150, self.open_token_setup)
        else:
            self._init_agent()
        self.after(5000, self._periodic_token_refresh)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color="#1E1F20")
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(sidebar, text="Gemini Code", font=ctk.CTkFont(size=22, weight="bold"), text_color="#E3E3E3").pack(anchor="w", padx=18, pady=(20, 4))
        ctk.CTkLabel(sidebar, text=f"@{self.config.github_user}", font=ctk.CTkFont(size=12), text_color="#9AA0A6").pack(anchor="w", padx=18, pady=(0, 14))

        ctk.CTkButton(sidebar, text="+ Nuevo Chat (limpiar tokens)", fg_color="#282A2C", hover_color="#37393B", corner_radius=20, command=self._new_chat).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Configurar API y Modelos", fg_color="#0B57D0", hover_color="#1A73E8", corner_radius=20, command=self.open_token_setup).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Programar Agente", fg_color="#137333", hover_color="#188038", corner_radius=20, command=self.open_agent_builder).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Carpeta de Trabajo", fg_color="#282A2C", hover_color="#37393B", corner_radius=20, command=self.pick_workspace).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Analizar PBIX / Dataset", fg_color="#282A2C", hover_color="#37393B", corner_radius=20, command=self.attach_files).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Mis Repos GitHub", fg_color="#282A2C", hover_color="#37393B", corner_radius=20, command=lambda: self.send_quick_prompt("Lista mis repositorios en GitHub.")).pack(fill="x", padx=14, pady=5)
        ctk.CTkButton(sidebar, text="Dispositivos Conectados", fg_color="#282A2C", hover_color="#37393B", corner_radius=20, command=lambda: self.send_quick_prompt("Lista dispositivos registrados y conectados.")).pack(fill="x", padx=14, pady=5)

        self.auto_var = ctk.BooleanVar(value=self.config.auto_approve)
        ctk.CTkSwitch(sidebar, text="Auto-aprobar", variable=self.auto_var, progress_color="#8AB4F8", command=self._toggle_auto).pack(anchor="w", padx=18, pady=(20, 4))

        main_area = ctk.CTkFrame(self, fg_color="transparent")
        main_area.grid(row=0, column=1, sticky="nsew", padx=20, pady=14)
        main_area.grid_rowconfigure(2, weight=1)
        main_area.grid_columnconfigure(0, weight=1)

        topbar = ctk.CTkFrame(main_area, height=40, fg_color="transparent")
        topbar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.status_label = ctk.CTkLabel(topbar, text="Listo", font=ctk.CTkFont(size=13), text_color="#C4C7C5")
        self.status_label.pack(side="left", padx=4)

        self.think_switch = ctk.CTkSegmentedButton(topbar, values=["LOW", "MEDIUM", "HIGH"], command=self._on_think_change)
        self.think_switch.set(self.config.thinking_level or "LOW")
        self.think_switch.pack(side="right", padx=4)

        token_panel = ctk.CTkFrame(main_area, corner_radius=12, fg_color="#1E1F20", border_width=1, border_color="#2D2E30")
        token_panel.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        token_panel.grid_columnconfigure((0, 1), weight=1)

        self.tpm_label = ctk.CTkLabel(token_panel, text=f"Cuota/min (TPM): 0 / {self.config.tpm_limit:,} (0%)", font=ctk.CTkFont(size=11), text_color="#C4C7C5")
        self.tpm_label.grid(row=0, column=0, sticky="w", padx=12, pady=(6, 2))
        self.tpm_bar = ctk.CTkProgressBar(token_panel, height=8, progress_color="#81C995")
        self.tpm_bar.set(0)
        self.tpm_bar.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        self.ctx_label = ctk.CTkLabel(token_panel, text="Contexto: Turno 0/12 · Sesión: 0 tok", font=ctk.CTkFont(size=11), text_color="#C4C7C5")
        self.ctx_label.grid(row=0, column=1, sticky="w", padx=12, pady=(6, 2))
        self.ctx_bar = ctk.CTkProgressBar(token_panel, height=8, progress_color="#A8C7FA")
        self.ctx_bar.set(0)
        self.ctx_bar.grid(row=1, column=1, sticky="ew", padx=12, pady=(0, 8))

        self.chat_feed = ctk.CTkScrollableFrame(main_area, corner_radius=16, fg_color="#131314")
        self.chat_feed.grid(row=2, column=0, sticky="nsew")

        self.attach_label = ctk.CTkLabel(main_area, text="", font=ctk.CTkFont(size=11), text_color="#A8C7FA")
        self.attach_label.grid(row=3, column=0, sticky="w", padx=10)

        input_frame = ctk.CTkFrame(main_area, corner_radius=24, fg_color="#1E1F20", border_width=1, border_color="#37393B")
        input_frame.grid(row=4, column=0, sticky="ew", pady=(4, 0))
        input_frame.grid_columnconfigure(1, weight=1)

        ctk.CTkButton(input_frame, text="+", width=38, height=38, corner_radius=19, fg_color="#282A2C", hover_color="#37393B", font=ctk.CTkFont(size=18, weight="bold"), command=self.attach_files).grid(row=0, column=0, padx=(10, 4), pady=10)

        self.input_box = ctk.CTkTextbox(input_frame, height=64, wrap="word", fg_color="transparent", border_width=0)
        self.input_box.grid(row=0, column=1, sticky="ew", padx=6, pady=8)
        self.input_box.bind("<Return>", self._on_enter_pressed)

        self.send_btn = ctk.CTkButton(input_frame, text="Enviar", width=96, height=38, corner_radius=19, fg_color="#A8C7FA", text_color="#062E6F", hover_color="#D3E3FD", font=ctk.CTkFont(size=13, weight="bold"), command=self.on_send)
        self.send_btn.grid(row=0, column=2, padx=(4, 10), pady=10)

    def _refresh_token_bar(self) -> None:
        if not self.agent:
            return
        st = self.agent.tracker.get_stats(self.config.tpm_limit)
        pct = st["tpm_pct"]
        color = "#81C995" if pct < 0.65 else ("#FDD663" if pct < 0.85 else "#F28B82")
        self.tpm_bar.configure(progress_color=color)
        self.tpm_bar.set(pct)
        self.tpm_label.configure(text=f"Cuota/min (TPM): {st['tpm_used']:,} / {st['tpm_limit']:,} ({int(pct * 100)}%)")

        turn_pct = min(1.0, st["turns"] / max(1, st["max_turns"]))
        self.ctx_bar.set(turn_pct)
        self.ctx_label.configure(
            text=f"Contexto: Turno {st['turns']}/{st['max_turns']} · Último: {st['last_prompt']:,} in / {st['last_output']:,} out · Sesión: {st['session_total']:,} tok"
        )

    def _periodic_token_refresh(self) -> None:
        self._refresh_token_bar()
        self.after(5000, self._periodic_token_refresh)

    def _new_chat(self) -> None:
        if self.agent:
            self.agent.reset_chat()
        for child in self.chat_feed.winfo_children():
            child.destroy()
        self.attached_files.clear()
        self.attach_label.configure(text="")
        self._refresh_token_bar()
        self._append_message("Gemini Code", "Nuevo chat iniciado (contexto limpio para ahorrar tokens).", is_user=False)

    def attach_files(self) -> None:
        paths = filedialog.askopenfilenames(title="Importar archivos para analizar o editar")
        if paths:
            self.attached_files.extend(paths)
            names = ", ".join(Path(p).name for p in self.attached_files)
            self.attach_label.configure(text=f"Adjuntos ({len(self.attached_files)}): {names}")

    def _toggle_auto(self) -> None:
        val = self.auto_var.get()
        if val:
            ok = messagebox.askyesno("Asumir riesgo", "Al activar Auto-aprobar, el agente ejecutará archivos y consola sin preguntar cada paso. ¿Continuar?", parent=self)
            if not ok:
                self.auto_var.set(False)
                return
        self.config.auto_approve = val

    def _on_think_change(self, level: str) -> None:
        if self.agent:
            self.agent.set_thinking_level(level)
        self.status_label.configure(text=f"Fuerte: {self.config.model} ({level}) | Rápido: {self.config.fast_model}")

    def open_token_setup(self) -> None:
        TokenSetupDialog(self, self.config, on_saved=self._init_agent)

    def open_agent_builder(self) -> None:
        AgentBuilderDialog(self, self.config, on_run=self._run_agent_preset)

    def _run_agent_preset(self, goal: str, complexity: str) -> None:
        self.send_quick_prompt(goal, force_complexity=complexity)

    def pick_workspace(self) -> None:
        folder = filedialog.askdirectory(initialdir=str(self.config.workspace_dir))
        if folder:
            os.chdir(folder)
            self._append_message("Sistema", f"Carpeta activa: {folder}", is_user=False)

    def _init_agent(self) -> None:
        self.agent = CodingAgent(config=self.config)
        self.agent.toolkit.confirm_fn = self._confirm_from_worker
        self.status_label.configure(text=f"Fuerte: {self.config.model} ({self.config.thinking_level}) | Rápido: {self.config.fast_model}")
        self._refresh_token_bar()
        self._append_message(
            "Gemini Code",
            "Listo. Contexto compartido activo entre modelos y enrutamiento al mejor calificado por tarea.",
            is_user=False,
        )

    def _confirm_from_worker(self, summary: str) -> bool:
        decision = {"ok": False}
        event = threading.Event()
        self.after(0, lambda: (decision.__setitem__("ok", messagebox.askyesno("Confirmar acción", summary, parent=self)), event.set()))
        event.wait()
        return decision["ok"]

    def _append_message(self, sender: str, text: str, is_user: bool) -> None:
        card = ctk.CTkFrame(
            self.chat_feed,
            fg_color="#282A2C" if is_user else "#1E1F20",
            corner_radius=16,
        )
        card.pack(fill="x", padx=12 if not is_user else 60, pady=6, anchor="e" if is_user else "w")
        ctk.CTkLabel(card, text=sender, font=ctk.CTkFont(size=11, weight="bold"), text_color="#A8C7FA" if is_user else "#7FCFB6").pack(anchor="w", padx=14, pady=(8, 2))
        ctk.CTkLabel(card, text=text, font=ctk.CTkFont(size=13), text_color="#E3E3E3", justify="left", wraplength=760).pack(anchor="w", padx=14, pady=(0, 10))
        self.after(50, lambda: self.chat_feed._parent_canvas.yview_moveto(1.0))

    def _on_enter_pressed(self, event: tk_mod.Event) -> str | None:
        if not (event.state & 0x1):
            self.on_send()
            return "break"
        return None

    def send_quick_prompt(self, prompt: str, force_complexity: str = "auto") -> None:
        self.input_box.delete("1.0", "end")
        self.input_box.insert("1.0", prompt)
        self.on_send(force_complexity=force_complexity)

    def on_send(self, force_complexity: str = "auto") -> None:
        if self.is_busy or not self.agent:
            if not self.agent:
                self.open_token_setup()
            return
        prompt = self.input_box.get("1.0", "end").strip()
        if not prompt and not self.attached_files:
            return

        if self.attached_files:
            files_str = "\n".join(f"- {p}" for p in self.attached_files)
            prompt = f"{prompt}\n\nArchivos adjuntos para inspeccionar:\n{files_str}".strip()
            self.attached_files.clear()
            self.attach_label.configure(text="")

        self.input_box.delete("1.0", "end")
        self._append_message("Tú", prompt, is_user=True)
        self.is_busy = True
        self.send_btn.configure(state="disabled")
        self.status_label.configure(text="Enrutando y ejecutando...")

        def worker() -> None:
            try:
                res = self.agent.ask(prompt, force_complexity=force_complexity)  # type: ignore[union-attr]
            except Exception as exc:
                res = f"Error: {exc}"
            self.after(0, lambda: self._on_response(res))

        threading.Thread(target=worker, daemon=True).start()

    def _on_response(self, response: str) -> None:
        header = "Gemini Code"
        if self.agent:
            st = self.agent.tracker.get_stats(self.config.tpm_limit)
            header = f"Gemini Code · {st['route']} ({st['model']})"
        self._append_message(header, response, is_user=False)
        self._refresh_token_bar()
        self.is_busy = False
        self.send_btn.configure(state="normal")
        self.status_label.configure(text=f"Fuerte: {self.config.model} ({self.config.thinking_level}) | Rápido: {self.config.fast_model}")


def launch_gui(config: AgentConfig) -> None:
    GeminiCodeGUI(config=config).mainloop()
