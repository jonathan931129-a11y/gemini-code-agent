from __future__ import annotations

import http.server
import json
import socketserver
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Any

from .agent import CodingAgent, discover_and_test_aux_models
from .config import AUX_PROVIDERS, AgentConfig


def _get_web_ui_dir() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cand = base / "gemini_code" / "web_ui"
    if cand.is_dir():
        return cand
    return Path(__file__).resolve().parent / "web_ui"


class WebBridge:
    """Puente JS <-> Python para la interfaz moderna en PyWebView o navegador local."""

    def __init__(self, config: AgentConfig | None = None):
        self.config = config or AgentConfig.load()
        self.agent = CodingAgent(self.config)
        self.agent.toolkit.auto_approve = True
        self._window: Any = None

    def get_state(self) -> dict[str, Any]:
        stats = self.agent.tracker.get_stats(self.config.tpm_limit)
        stats.update(
            {
                "table_count": self.agent.get_table_count(),
                "cooldowns": self.agent.get_cooldown_status(),
                "activity": self.agent.get_activity(),
                "skills_count": len(self.agent.skill_catalog) + len(getattr(self.agent, "external_skills", [])),
                "base_skills_count": len(self.agent.skill_catalog),
                "external_skills_count": len(getattr(self.agent, "external_skills", [])),
                "skills": [{"name": n, "description": d} for n, d in self.agent.skill_catalog],
                "external_skills": [{"name": s["name"], "description": s["description"], "category": s.get("category", "Externa"), "source": s.get("source", "")} for s in getattr(self.agent, "external_skills", [])],
                "presets": self.config.load_agent_presets(),
                "thinking_level": self.config.thinking_level,
                "api_key": self.config.api_key,
                "aux_provider": self.config.aux_provider,
                "aux_api_key": self.config.aux_api_key,
                "aux_base_url": self.config.aux_base_url,
                "aux_model": self.config.aux_model,
                "providers": AUX_PROVIDERS,
            }
        )
        return stats

    def send_prompt(self, prompt: str, complexity: str = "auto") -> dict[str, Any]:
        try:
            reply = self.agent.ask(prompt, force_complexity=complexity)
            st = self.get_state()
            return {"reply": reply, "model": st.get("model", ""), "route": st.get("route", ""), "activity": st.get("activity", {}), "state": st}
        except Exception as exc:
            return {"error": str(exc), "state": self.get_state()}

    def reset_chat(self) -> dict[str, Any]:
        self.agent.reset_chat()
        return self.get_state()

    def set_thinking(self, level: str) -> dict[str, Any]:
        self.agent.set_thinking_level(level)
        self.config.save()
        return self.get_state()

    def save_and_probe_tokens(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.config.api_key = str(payload.get("api_key", "")).strip()
        self.config.aux_provider = str(payload.get("aux_provider", "nvidia_nim")).strip()
        self.config.aux_api_key = str(payload.get("aux_api_key", "")).strip()
        self.config.aux_base_url = str(payload.get("aux_base_url", "")).strip()
        self.config.aux_model = str(payload.get("aux_model", "")).strip()
        self.config.save()
        self.agent = CodingAgent(self.config)
        self.agent.toolkit.auto_approve = True

        msg = "Configuración guardada."
        if payload.get("probe") and self.config.aux_provider != "none" and self.config.aux_base_url:
            try:
                working, profiles, summary = discover_and_test_aux_models(
                    self.config.aux_base_url,
                    self.config.aux_api_key,
                )
                saved = self.config.load_model_profiles()
                saved["aux"] = profiles
                self.config.save_model_profiles(saved)
                if working:
                    self.config.aux_model = working[0]
                    self.config.save()
                msg = summary
            except Exception as exc:
                msg = f"Guardado, pero falló la prueba automática: {exc}"
        return {"message": msg, "state": self.get_state()}

    def save_preset(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        presets = self.config.load_agent_presets()
        presets.append(
            {
                "name": str(payload.get("name", "Agente")).strip(),
                "complexity": str(payload.get("complexity", "auto")),
                "prompt": str(payload.get("prompt", "")).strip(),
            }
        )
        self.config.save_agent_presets(presets)
        return presets

    def install_plugin(self, kind: str, package: str) -> dict[str, Any]:
        args = json.dumps({"action": f"install_{kind}", "package": package}, ensure_ascii=False)
        out = self.agent.toolkit.run_skill("plugin_manager", args)
        return {"output": out, "state": self.get_state()}

    def install_external_skill(self, source: str) -> dict[str, Any]:
        from .external_skills import ensure_external_skills, install_external_skill
        out = install_external_skill(source)
        self.agent.external_skills = ensure_external_skills()
        return {"output": out, "state": self.get_state()}

    def pick_file(self) -> str:
        if self._window is not None:
            try:
                import webview
                res = self._window.create_file_dialog(webview.OPEN_DIALOG)
                if res:
                    return str(res[0])
            except Exception:
                pass
        return ""


class GeminiCodeGUI:
    """Lanza la interfaz web moderna en ventana nativa PyWebView (con respaldo HTTP local)."""

    def __init__(self, config: AgentConfig | None = None):
        self.bridge = WebBridge(config=config)
        self.web_dir = _get_web_ui_dir()

    def run(self) -> None:
        index_path = self.web_dir / "index.html"
        try:
            import webview

            win = webview.create_window(
                "Gemini Code · Mesa de IAs",
                url=index_path.as_uri(),
                js_api=self.bridge,
                width=1260,
                height=840,
                background_color="#0e1015",
            )
            self.bridge._window = win
            webview.start()
        except Exception:
            self._run_local_http_fallback()

    def _run_local_http_fallback(self) -> None:
        bridge = self.bridge
        web_dir = str(self.web_dir)

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=web_dir, **kwargs)

            def log_message(self, format, *args):
                return

            def do_POST(self):
                method = self.path.removeprefix("/api/")
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                args = body.get("args", [])
                fn = getattr(bridge, method, None)
                out = fn(*args) if callable(fn) else {"error": f"Método desconocido: {method}"}
                data = json.dumps(out, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as httpd:
            port = httpd.server_address[1]
            threading.Timer(0.4, lambda: webbrowser.open(f"http://127.0.0.1:{port}/index.html")).start()
            httpd.serve_forever()


def launch_gui(config: AgentConfig | None = None) -> None:
    GeminiCodeGUI(config=config).run()
