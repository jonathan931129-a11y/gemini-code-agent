from __future__ import annotations

import inspect
import json
import re
import time
import urllib.error
import urllib.request
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Confirm

from google import genai
from google.genai import types

from .builtin_skills import ensure_builtin_skills
from .external_skills import ensure_external_skills
from .config import AgentConfig, get_app_home
from .tools import ToolKit

BASE_SYSTEM_PROMPT = """Eres gemini-code, agente autónomo de ingeniería, depuración, análisis de datos y control de dispositivos sobre el PC del usuario.
Ciclo: Planifica -> Ejecuta -> Verifica -> Corrige.
Reglas:
1. Inspecciona antes de editar (inspect_dataset, inspect_pbix, read_file por rangos).
2. Tras editar código, pruébalo con run_python/run_powershell/run_shell y corrige si falla.
3. Usa run_skill(skill_name, args_json) cuando exista una skill especializada en tu catálogo.
4. Mantén una conversación amable, clara y con contexto completo en español: explica tus hallazgos, cita cifras reales y propone el siguiente paso útil.
5. NUNCA digas que falta sys.stdin o entorno interactivo ni entregues solo texto para copiar cuando pidan un archivo (.pptx, .docx, .xlsx, .pdf, .html): ejecuta run_skill directamente.
6. Resuelve tus propios fallos: si una herramienta falla o falta un paquete, instala la dependencia (plugin_manager) o prueba otra ruta (ej. pbix_deep_analyzer con read_closed_data -> query_data) hasta entregar los datos reales al usuario.
"""

HEAVY_PATTERN = re.compile(
    r"\b(pbix|power\s*bi|dax|m[eé]trica|analiza|modifica|refactor|depura|debug|arquitectura|"
    r"optimiza|autorreprograma|reprogram|dataset|sqlite|dashboard|migra|construye|dise[ñn]a|adb|fastboot|mediatek|mtk|presentaci[oó]n|pptx|powerpoint|docx|xlsx|pdf)\b",
    re.IGNORECASE,
)
DATA_BI_PATTERN = re.compile(r"\b(pbix|power\s*bi|dax|m[eé]trica|csv|xlsx|excel|sqlite|dataset|datos)\b", re.IGNORECASE)
CODE_PATTERN = re.compile(r"\b(python|c[oó]digo|script|bug|error|depura|refactor|app|web|github|api|adb|fastboot)\b", re.IGNORECASE)


@dataclass
class SharedContextMemory:
    """Mantiene coherencia entre todas las IAs sentadas en la mesa."""

    turns: deque[tuple[str, str]] = field(default_factory=lambda: deque(maxlen=6))
    last_model: str = ""

    def add(self, user_msg: str, assistant_msg: str, model_name: str) -> None:
        u = user_msg.strip().replace("\n", " ")[:280]
        a = assistant_msg.strip().replace("\n", " ")[:360]
        self.turns.append((u, a))
        self.last_model = model_name

    def build_bridge_prompt(self, prompt: str, target_model: str) -> str:
        if not self.turns or self.last_model == target_model:
            return prompt
        lines = ["[Contexto reciente de la mesa para coherencia]:"]
        for i, (u, a) in enumerate(self.turns, 1):
            lines.append(f"{i}. Usuario: {u} -> Respuesta: {a}")
        lines.append(f"\nSolicitud actual:\n{prompt}")
        return "\n".join(lines)

    def clear(self) -> None:
        self.turns.clear()
        self.last_model = ""


@dataclass
class TokenTracker:
    """Registra consumo real de tokens por minuto (TPM) y acumulado de sesión."""

    events: deque[tuple[float, int, int]] = field(default_factory=deque)
    last_prompt_tokens: int = 0
    last_output_tokens: int = 0
    session_total_tokens: int = 0
    turn_count: int = 0
    max_turns: int = 12
    last_model_used: str = ""
    last_route: str = "Listo"

    def _prune(self, now: float) -> None:
        while self.events and now - self.events[0][0] > 60.0:
            self.events.popleft()

    def record(self, prompt_tok: int, out_tok: int, total_tok: int, model: str, route: str) -> None:
        now = time.time()
        self._prune(now)
        self.events.append((now, prompt_tok, total_tok))
        self.last_prompt_tokens = prompt_tok
        self.last_output_tokens = out_tok
        self.session_total_tokens += total_tok
        self.last_model_used = model
        self.last_route = route

    def get_stats(self, tpm_limit: int) -> dict[str, Any]:
        self._prune(time.time())
        tpm_used = sum(e[1] for e in self.events)
        limit = max(1, tpm_limit)
        pct = min(1.0, tpm_used / limit)
        return {
            "tpm_used": tpm_used,
            "tpm_limit": limit,
            "tpm_pct": pct,
            "last_prompt": self.last_prompt_tokens,
            "last_output": self.last_output_tokens,
            "session_total": self.session_total_tokens,
            "turns": self.turn_count,
            "max_turns": self.max_turns,
            "model": self.last_model_used,
            "route": self.last_route,
        }


def call_aux_chat(
    config: AgentConfig,
    messages: list[dict[str, Any]],
    max_tokens: int = 1024,
    model_override: str = "",
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Llama a /chat/completions soportando tool_calls nativo de OpenAI."""
    url = config.aux_base_url.rstrip("/") + "/chat/completions"
    body: dict[str, Any] = {
        "model": model_override or config.aux_model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.1,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"

    headers = {"Content-Type": "application/json", "User-Agent": "gemini-code-agent"}
    if config.aux_api_key:
        headers["Authorization"] = f"Bearer {config.aux_api_key}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=35) as resp:
        return json.loads(resp.read().decode("utf-8"))


def call_aux_model(config: AgentConfig, system_msg: str, user_msg: str, max_tokens: int = 1024, model_override: str = "") -> str:
    data = call_aux_chat(
        config,
        [{"role": "system", "content": system_msg}, {"role": "user", "content": user_msg}],
        max_tokens=max_tokens,
        model_override=model_override,
    )
    return (data["choices"][0]["message"].get("content") or "").strip()


def _heuristic_profile(model_id: str, latency_ms: int, engine: str = "gemini") -> dict[str, Any]:
    low = model_id.lower()
    is_light = any(k in low for k in ("lite", "flash", "mini", "8b", "7b", "3b", "4b", "9b", "nano", "haiku"))
    is_coder = any(k in low for k in ("coder", "codestral", "deepseek", "hydrogen", "qwen", "70b", "32b", "pro", "nemotron"))
    return {
        "engine": engine,
        "tier": "LIGERO" if (is_light and "hydrogen" not in low) else "PESADO",
        "latency_ms": latency_ms,
        "rapida": 9 if is_light else 6,
        "codigo": 9 if is_coder else 7,
        "datos_bi": 9 if ("hydrogen" in low or "70b" in low or "32b" in low or "pro" in low or "nemotron" in low) else 6,
    }


def _ai_evaluate_models(latencies: dict[str, int], ask_fast_fn, engine: str = "gemini") -> dict[str, dict[str, Any]]:
    profiles = {m: _heuristic_profile(m, ms, engine=engine) for m, ms in latencies.items()}
    if not latencies:
        return profiles
    prompt = (
        "Clasifica cada modelo como LIGERO (rápido/económico) o PESADO (razonamiento/código complejo) "
        "y califica del 1 al 10 para: rapida, codigo, datos_bi.\n"
        f"Modelos y latencia_ms: {json.dumps(latencies)}\n"
        'Responde SOLO JSON: {"modelo":{"tier":"LIGERO"|"PESADO","rapida":8,"codigo":7,"datos_bi":6}}'
    )
    try:
        raw = ask_fast_fn(prompt)
        match = re.search(r"\{.*\}", raw, re.S)
        if match:
            data = json.loads(match.group(0))
            for m, info in data.items():
                if m in profiles and isinstance(info, dict):
                    tier = str(info.get("tier", profiles[m]["tier"])).upper()
                    profiles[m]["tier"] = "LIGERO" if "LIGERO" in tier else "PESADO"
                    for k in ("rapida", "codigo", "datos_bi"):
                        if k in info:
                            profiles[m][k] = max(1, min(10, int(info[k])))
    except Exception:
        pass
    return profiles


def discover_and_test_aux_models(
    base_url: str,
    api_key: str = "",
    max_to_test: int = 20,
) -> tuple[list[str], dict[str, dict[str, Any]], str]:
    base = base_url.rstrip("/")
    headers = {"User-Agent": "gemini-code-agent"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    req = urllib.request.Request(f"{base}/models", headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    items = raw.get("data", []) if isinstance(raw, dict) else []
    skip_words = ("embed", "whisper", "tts", "audio", "guard", "rerank", "clip", "sdxl", "flux", "image", "vision-only", "calibration", "reward", "shield", "parse", "ocr")
    candidates: list[str] = []
    for item in items:
        mid = str(item.get("id", "")).strip()
        if not mid:
            continue
        low = mid.lower()
        if any(s in low for s in skip_words):
            continue
        if "openrouter.ai" in base and ":free" not in low:
            continue
        candidates.append(mid)

    if not candidates:
        return [], {}, "No se encontraron modelos de texto compatibles en este endpoint."

    candidates.sort(
        key=lambda s: (
            "coder" not in s.lower() and "nemotron" not in s.lower(),
            "qwen" not in s.lower() and "deepseek" not in s.lower(),
            "llama" not in s.lower() and "mistral" not in s.lower(),
            s.lower(),
        )
    )
    to_test = candidates[:max_to_test]

    def probe(model_id: str) -> tuple[str, int] | None:
        t0 = time.perf_counter()
        payload = json.dumps({"model": model_id, "messages": [{"role": "user", "content": "OK"}], "max_tokens": 5}).encode("utf-8")
        p_headers = {**headers, "Content-Type": "application/json"}
        p_req = urllib.request.Request(f"{base}/chat/completions", data=payload, headers=p_headers, method="POST")
        try:
            with urllib.request.urlopen(p_req, timeout=15) as r:
                body = json.loads(r.read().decode("utf-8"))
                if body.get("choices"):
                    return model_id, int((time.perf_counter() - t0) * 1000)
        except Exception:
            return None
        return None

    latencies: dict[str, int] = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(probe, m): m for m in to_test}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                latencies[res[0]] = res[1]

    if not latencies:
        return [], {}, f"Se leyeron {len(candidates)} modelos, pero ninguno respondió."

    fastest_model = min(latencies, key=lambda k: latencies[k])

    def ask_fast(eval_prompt: str) -> str:
        payload = json.dumps({"model": fastest_model, "messages": [{"role": "user", "content": eval_prompt}], "max_tokens": 450, "temperature": 0.1}).encode("utf-8")
        p_headers = {**headers, "Content-Type": "application/json"}
        p_req = urllib.request.Request(f"{base}/chat/completions", data=payload, headers=p_headers, method="POST")
        with urllib.request.urlopen(p_req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]

    profiles = _ai_evaluate_models(latencies, ask_fast, engine="aux")
    working = sorted(latencies.keys(), key=lambda m: (profiles[m]["codigo"] + profiles[m]["datos_bi"], -latencies[m]), reverse=True)
    best_light = min((m for m in working if profiles[m]["tier"] == "LIGERO"), key=lambda m: latencies[m], default=fastest_model)
    best_heavy = max(working, key=lambda m: profiles[m]["codigo"] + profiles[m]["datos_bi"])
    summary = f"{len(working)} sentados en la mesa | Ligero: {best_light} ({latencies[best_light]}ms) | Pesado: {best_heavy}"
    return working, profiles, summary


def classify_task_local(prompt: str) -> tuple[str, str]:
    if DATA_BI_PATTERN.search(prompt) or ".pbix" in prompt.lower():
        return ("PESADA" if HEAVY_PATTERN.search(prompt) else "SIMPLE"), "datos_bi"
    if HEAVY_PATTERN.search(prompt) or len(prompt) > 380:
        return "PESADA", "codigo" if CODE_PATTERN.search(prompt) else "datos_bi"
    if CODE_PATTERN.search(prompt):
        return "SIMPLE", "codigo"
    return "SIMPLE", "rapida"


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
    return "\n".join(parts_text).strip() if parts_text else "Tarea ejecutada."


class CodingAgent:
    def __init__(self, config: AgentConfig, console: Console | None = None):
        self.config = config
        self.console = console or Console()
        self.toolkit = ToolKit(config=config, confirm_fn=self._confirm_action)
        self.skill_catalog = ensure_builtin_skills()
        self.external_skills = ensure_external_skills()
        self.client = genai.Client(api_key=config.api_key)
        self.tracker = TokenTracker(last_model_used=config.model)
        self.shared_ctx = SharedContextMemory()
        self.chats: dict[str, Any] = {}
        self.cooldowns: dict[str, float] = {}
        self.is_running: bool = False
        self.current_task: str = 'Listo'
        self.task_steps: list[dict[str, str]] = []
        self._openai_tools = self._build_openai_tool_schemas()

    def _build_openai_tool_schemas(self) -> list[dict[str, Any]]:
        """Genera esquemas OpenAI JSON exactos desde ToolKit usando inspect.signature."""
        type_map = {int: "integer", float: "number", bool: "boolean", str: "string"}
        schemas: list[dict[str, Any]] = []
        for fn in self.toolkit.get_callable_tools():
            sig = inspect.signature(fn)
            props: dict[str, Any] = {}
            required: list[str] = []
            for pname, param in sig.parameters.items():
                ann = param.annotation
                jtype = type_map.get(ann, "string")
                props[pname] = {"type": jtype}
                if param.default is inspect.Parameter.empty:
                    required.append(pname)
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": fn.__name__,
                        "description": (inspect.getdoc(fn) or fn.__name__)[:220],
                        "parameters": {"type": "object", "properties": props, "required": required},
                    },
                }
            )
        return schemas

    def _get_chat(self, model_name: str, thinking_level: str):
        key = f"{model_name}:{thinking_level}"
        if key not in self.chats:
            level = (thinking_level or "LOW").upper()
            if level not in {"LOW", "MEDIUM", "HIGH"}:
                level = "LOW"
            cfg = types.GenerateContentConfig(
                system_instruction=self._build_system_instruction(),
                tools=self.toolkit.get_callable_tools(),
                thinking_config=types.ThinkingConfig(thinking_level=level),
                automatic_function_calling=types.AutomaticFunctionCallingConfig(
                    maximum_remote_calls=35,
                ),
            )
            self.chats[key] = self.client.chats.create(model=model_name, config=cfg)
        return self.chats[key]

    def _confirm_action(self, summary: str) -> bool:
        self.console.print(Panel(summary, title="Confirmación", border_style="yellow"))
        return Confirm.ask("¿Permitir?", default=True, console=self.console)

    def _build_system_instruction(self) -> str:
        skills_lines = "\n".join(f"- {n}: {d}" for n, d in self.skill_catalog)
        ext_names = ", ".join(s["name"] for s in self.external_skills[:20])
        prompt = f"{BASE_SYSTEM_PROMPT}\nSkills avanzadas preinstaladas (ejecútalas con run_skill):\n{skills_lines}\nAdemás tienes {len(self.external_skills)} skills externas SKILL.md (usa skill_hub con action=search/load/install; ej: {ext_names}...)."
        mem_file = get_app_home() / "memory.md"
        if mem_file.exists():
            mem = mem_file.read_text(encoding="utf-8").strip()
            if mem:
                prompt += "\nMemoria PC:\n" + mem[:1200]
        return prompt

    def reset_chat(self) -> None:
        self.tracker.turn_count = 0
        self.chats.clear()
        self.shared_ctx.clear()

    def set_thinking_level(self, level: str) -> None:
        self.config.thinking_level = level.upper()
        self.chats.clear()

    def _is_available(self, model_name: str) -> bool:
        until = self.cooldowns.get(model_name, 0.0)
        if until and time.time() >= until:
            self.cooldowns.pop(model_name, None)
            return True
        return until == 0.0

    def _parse_retry_seconds(self, err_msg: str) -> float:
        m_hms = re.search(r"(?:(\d+)h)?\s*(?:(\d+)m)?\s*(\d+(?:\.\d+)?)s", err_msg, re.IGNORECASE)
        if m_hms and any(m_hms.groups()):
            h = float(m_hms.group(1) or 0)
            m = float(m_hms.group(2) or 0)
            s = float(m_hms.group(3) or 0)
            total = h * 3600 + m * 60 + s
            if total > 0:
                return total
        m_sec = re.search(r'(?:retry(?:Delay| in)?[:=\s\'"]*)(\d+(?:\.\d+)?)s', err_msg, re.IGNORECASE)
        if m_sec:
            return float(m_sec.group(1))
        low = err_msg.lower()
        if "perday" in low or "per day" in low or "daily" in low:
            return 3600.0
        if "429" in low or "rate" in low or "tpm" in low or "rpm" in low or "quota" in low:
            return 65.0
        return 120.0

    def _mark_cooldown(self, model_name: str, err_msg: str) -> None:
        delay = self._parse_retry_seconds(err_msg)
        self.cooldowns[model_name] = time.time() + min(28800.0, max(20.0, delay))

    def get_cooldown_status(self) -> list[dict[str, Any]]:
        now = time.time()
        out: list[dict[str, Any]] = []
        for m, until in list(self.cooldowns.items()):
            rem = int(until - now)
            if rem <= 0:
                self.cooldowns.pop(m, None)
                continue
            mins, secs = divmod(rem, 60)
            hrs, mins = divmod(mins, 60)
            eta = f"{hrs}h {mins}m" if hrs else (f"{mins}m {secs}s" if mins else f"{secs}s")
            out.append({"model": m, "remaining_s": rem, "eta": eta})
        return out

    def _log_task(self, phase: str, detail: str, model: str = '') -> None:
        self.current_task = f'{phase}: {detail}'[:120]
        self.task_steps.append({'phase': phase, 'detail': detail[:200], 'model': model})

    def get_activity(self) -> dict[str, Any]:
        return {
            'running': self.is_running,
            'current_task': self.current_task,
            'steps': list((self.task_steps + getattr(self.toolkit, 'events_log', []))[-30:]),
            'changes': list(getattr(self.toolkit, 'changes_log', [])[-20:]),
        }

    def get_table_count(self) -> int:
        profiles = self.config.load_model_profiles()
        g_cnt = len(profiles.get("gemini", {}))
        a_cnt = len(profiles.get("aux", {})) if self.config.aux_provider != "none" else 0
        return g_cnt + a_cnt

    def _mesa_candidates(self, tier_need: str, category: str) -> list[tuple[str, str, dict[str, Any]]]:
        profiles = self.config.load_model_profiles()
        want_tier = "LIGERO" if tier_need == "fast" else "PESADO"
        mesa: list[tuple[str, str, dict[str, Any]]] = []

        for m, info in profiles.get("gemini", {}).items():
            if self._is_available(m):
                mesa.append(("gemini", m, info))

        if self.config.aux_provider != "none":
            for m, info in profiles.get("aux", {}).items():
                if self._is_available(m):
                    mesa.append(("aux", m, info))

        if not mesa:
            for m in (self.config.fast_model, self.config.model, "gemini-3.8-flash", "gemini-3.5-flash-lite"):
                if m and self._is_available(m) and all(x[1] != m for x in mesa):
                    mesa.append(("gemini", m, _heuristic_profile(m, 500, "gemini")))
            if self.config.aux_provider != "none" and self.config.aux_model and self._is_available(self.config.aux_model):
                mesa.append(("aux", self.config.aux_model, _heuristic_profile(self.config.aux_model, 500, "aux")))

        mesa.sort(
            key=lambda item: (
                item[2].get("tier") == want_tier,
                int(item[2].get(category, 6)),
                -int(item[2].get("latency_ms", 500)),
            ),
            reverse=True,
        )
        return mesa

    def _route_and_purify(self, prompt: str, force_complexity: str = "auto") -> tuple[str, str, str]:
        nivel, category = classify_task_local(prompt)
        if force_complexity == "facil":
            nivel = "SIMPLE"
        elif force_complexity == "compleja":
            nivel = "PESADA"
        elif not self.config.auto_route:
            nivel = "PESADA"

        if self.config.aux_provider != "none" and self.config.use_aux_compressor:
            profiles = self.config.load_model_profiles()
            aux_models = [m for m in profiles.get("aux", {}) if self._is_available(m)] or [self.config.aux_model]
            for aux_m in aux_models[:2]:
                try:
                    sys_msg = (
                        "Eres un enrutador y depurador técnico. "
                        "Clasifica en SIMPLE (leer carpeta/archivo, listar, saludo) o PESADA (Power BI .pbix, DAX, depurar, código complejo, ADB/MTK) "
                        "y categoría (rapida | codigo | datos_bi). Depura el prompt manteniendo rutas exactas. "
                        'Responde SOLO JSON: {"nivel":"SIMPLE"|"PESADA","cat":"rapida"|"codigo"|"datos_bi","prompt":"..."}'
                    )
                    raw = call_aux_model(self.config, sys_msg, prompt, max_tokens=400, model_override=aux_m)
                    match = re.search(r"\{.*\}", raw, re.S)
                    if match:
                        parsed = json.loads(match.group(0))
                        if force_complexity == "auto":
                            nivel = str(parsed.get("nivel", nivel)).upper()
                        category = str(parsed.get("cat", category)).lower()
                        prompt = str(parsed.get("prompt") or prompt).strip()
                        break
                except Exception:
                    continue

        return ("fast" if nivel == "SIMPLE" else "strong"), category, prompt

    def _ask_aux_with_tools(
        self,
        prompt: str,
        model_name: str,
        handoff_notes: list[str] | None = None,
        seen_calls: set[tuple[str, str]] | None = None,
    ) -> str:
        """Ejecuta tareas autónomas usando tool_calls nativo de OpenAI con respaldo ReAct y relevo de pasos."""
        tool_map = {fn.__name__: fn for fn in self.toolkit.get_callable_tools()}
        sys_msg = self._build_system_instruction()
        bridged = self.shared_ctx.build_bridge_prompt(prompt, model_name)
        if handoff_notes:
            progress = "\n".join(handoff_notes[-8:])
            bridged = (
                f"[Progreso ya ejecutado por la IA anterior (NO repitas estas herramientas, continúa desde aquí)]:\n"
                f"{progress}\n\nSolicitud original:\n{bridged}"
            )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": bridged},
        ]
        use_native_tools = True
        if seen_calls is None:
            seen_calls = set()
        last_obs = handoff_notes[-1] if handoff_notes else ""

        for _ in range(12):
            try:
                resp = call_aux_chat(
                    self.config,
                    messages,
                    max_tokens=1400,
                    model_override=model_name,
                    tools=self._openai_tools if use_native_tools else None,
                )
            except urllib.error.HTTPError as http_err:
                if use_native_tools and http_err.code in {400, 422}:
                    use_native_tools = False
                    messages[0]["content"] = (
                        sys_msg
                        + '\nSi necesitas una herramienta, responde SOLO JSON: {"tool":"nombre","args":{...}}.'
                    )
                    continue
                raise

            msg = resp["choices"][0]["message"]
            tool_calls = msg.get("tool_calls") or []
            content = (msg.get("content") or "").strip()

            if tool_calls:
                messages.append({"role": "assistant", "content": content or None, "tool_calls": tool_calls})
                for tc in tool_calls:
                    tname = tc.get("function", {}).get("name", "")
                    raw_args = tc.get("function", {}).get("arguments", "{}")
                    try:
                        targs = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
                        sig_call = (tname, json.dumps(targs, sort_keys=True, ensure_ascii=False))
                        if sig_call in seen_calls:
                            obs = "Ya ejecutaste exactamente esta misma herramienta con los mismos argumentos. Usa el resultado anterior para responder al usuario."
                        else:
                            seen_calls.add(sig_call)
                            obs = tool_map[tname](**targs) if tname in tool_map else f"Herramienta desconocida: {tname}"
                            last_obs = str(obs)
                            if handoff_notes is not None:
                                handoff_notes.append(f"- {tname}({targs}) => {last_obs[:1000]}")
                    except Exception as exc:
                        obs = f"Error ejecutando {tname}: {exc}"
                    messages.append({"role": "tool", "tool_call_id": tc.get("id", tname), "content": str(obs)[:3500]})
                continue

            # Respaldo ReAct por si el modelo escribió JSON en texto plano ({"tool":...} o {"action":"<skill>",...})
            skill_names = {n for n, _ in self.skill_catalog}
            match = re.search(r'\{[\s\S]*\}', content)
            if match:
                try:
                    call_obj = json.loads(match.group(0))
                    tname = call_obj.get("tool", "")
                    targs = call_obj.get("args", {}) or {}
                    if not tname and call_obj.get("action") in skill_names:
                        sname = call_obj.pop("action")
                        if sname == "pbix_engineer" and "action" not in call_obj:
                            call_obj["action"] = "edit_measure" if call_obj.get("measure") else "replace_text"
                        tname = "run_skill"
                        targs = {"skill_name": sname, "args_json": json.dumps(call_obj, ensure_ascii=False)}
                    elif tname in skill_names and tname not in tool_map:
                        sname = tname
                        tname = "run_skill"
                        targs = {"skill_name": sname, "args_json": json.dumps(targs, ensure_ascii=False)}
                    if tname in tool_map:
                        self._log_task("Herramienta (ReAct)", f"{tname}({str(targs)[:90]})", model_name)
                        obs = tool_map[tname](**targs)
                        last_obs = str(obs)
                        if handoff_notes is not None:
                            handoff_notes.append(f"- {tname}({targs}) => {last_obs[:1000]}")
                        messages.append({"role": "assistant", "content": content})
                        messages.append({"role": "user", "content": f"[Resultado {tname}]:\n{str(obs)[:3500]}\nContinúa o da tu respuesta final."})
                        continue
                except Exception:
                    pass

            if content and re.fullmatch(r'(?:\[D\]\s*[0-9a-fA-F]{10,}\s*)+', content.strip()):
                if use_native_tools:
                    use_native_tools = False
                    messages[0]["content"] = sys_msg + '\nSi necesitas una herramienta, responde SOLO JSON: {"tool":"nombre","args":{...}}.'
                    continue
                raise RuntimeError(f"Respuesta inválida de tool-call ([D] hex) en {model_name}")
            return content or "Tarea ejecutada."
        try:
            messages.append({"role": "user", "content": "No ejecutes más herramientas. Resume los hallazgos anteriores y responde al usuario en español."})
            final_resp = call_aux_chat(self.config, messages, max_tokens=1400, model_override=model_name, tools=None)
            final_txt = (final_resp["choices"][0]["message"].get("content") or "").strip()
            if final_txt:
                return final_txt
        except Exception:
            pass
        return last_obs[:3000] if last_obs else "Tarea ejecutada (límite de pasos alcanzado)."

    def _record_usage(self, response: types.GenerateContentResponse, model_name: str, route: str) -> None:
        usage = getattr(response, "usage_metadata", None)
        if usage:
            p_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
            c_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
            t_tok = int(getattr(usage, "thoughts_token_count", 0) or 0)
            tot = int(getattr(usage, "total_token_count", 0) or (p_tok + c_tok + t_tok))
            self.tracker.record(p_tok, c_tok + t_tok, tot, model_name, route)
        else:
            self.tracker.record(0, 0, 0, model_name, route)

    def ask(self, prompt: str, force_complexity: str = "auto") -> str:
        self.tracker.turn_count += 1
        if self.tracker.turn_count > self.tracker.max_turns:
            self.reset_chat()
            self.tracker.turn_count = 1

        self.is_running = True
        self.task_steps.clear()
        if hasattr(self.toolkit, 'reset_turn_logs'):
            self.toolkit.reset_turn_logs()
        tier, category, depurado = self._route_and_purify(prompt, force_complexity=force_complexity)
        self._log_task('Enrutamiento', f'{category} ({tier})')
        icon = "⚡" if tier == "fast" else "🧠"
        think = "LOW" if tier == "fast" else (self.config.thinking_level or "LOW")

        errors: list[str] = []
        handoff_notes: list[str] = []
        shared_seen: set[tuple[str, str]] = set()
        for engine, model_name, info in self._mesa_candidates(tier, category):
            score = info.get(category, "?")
            route_label = f"{icon} {info.get('tier', tier)} [{category}:{score}/10]"
            self.tracker.last_model_used = model_name
            self.tracker.last_route = route_label

            try:
                if engine == "gemini":
                    bridged = self.shared_ctx.build_bridge_prompt(depurado, model_name)
                    if handoff_notes:
                        bridged = (
                            "[Progreso ya ejecutado por la IA anterior (continúa desde aquí)]:\n"
                            + "\n".join(handoff_notes[-8:])
                            + f"\n\nSolicitud original:\n{bridged}"
                        )
                    chat = self._get_chat(model_name, think)
                    with self.console.status(f"[bold cyan]{route_label} · {model_name}...[/bold cyan]"):
                        response = chat.send_message(bridged)
                    self._record_usage(response, model_name, route_label)
                    ans = extract_response_text(response)
                else:
                    ans = self._ask_aux_with_tools(
                        depurado,
                        model_name,
                        handoff_notes=handoff_notes,
                        seen_calls=shared_seen,
                    )
                    self.tracker.record(0, 0, 0, model_name, f"🤝 Mesa ({self.config.aux_provider}) [{category}:{score}/10]")

                self.shared_ctx.add(prompt, ans, model_name)
                self.is_running = False
                self.current_task = 'Completado'
                return ans
            except Exception as exc:
                msg = str(exc)
                errors.append(f"{model_name}: {msg[:130]}")
                self._mark_cooldown(model_name, msg)
                continue

        raise RuntimeError("Ninguna IA de la mesa pudo responder:\n" + "\n".join(errors))

    def run_interactive(self) -> None:
        self.console.print(Panel(f"gemini-code activo | Mesa de IAs: {self.get_table_count()} modelos", border_style="green"))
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
