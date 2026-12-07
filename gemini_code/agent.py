from __future__ import annotations

import json
import re
import time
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

from .config import AgentConfig, get_app_home
from .tools import ToolKit

BASE_SYSTEM_PROMPT = """Eres gemini-code, agente de ingeniería, depuración y análisis de datos sobre el PC del usuario.
Ciclo: Planifica -> Ejecuta -> Verifica -> Corrige.
Reglas:
1. Inspecciona antes de editar (inspect_dataset, inspect_pbix, read_file por rangos).
2. Tras editar código, pruébalo con run_python/run_powershell/run_shell y corrige si falla.
3. Sé conciso en tus respuestas en español para ahorrar tokens.
"""

HEAVY_PATTERN = re.compile(
    r"\b(pbix|power\s*bi|dax|m[eé]trica|analiza|modifica|refactor|depura|debug|arquitectura|"
    r"optimiza|autorreprograma|reprogram|dataset|sqlite|dashboard|migra|construye|dise[ñn]a)\b",
    re.IGNORECASE,
)
DATA_BI_PATTERN = re.compile(r"\b(pbix|power\s*bi|dax|m[eé]trica|csv|xlsx|excel|sqlite|dataset|datos)\b", re.IGNORECASE)
CODE_PATTERN = re.compile(r"\b(python|c[oó]digo|script|bug|error|depura|refactor|app|web|github|api)\b", re.IGNORECASE)


@dataclass
class SharedContextMemory:
    """Mantiene coherencia entre diferentes modelos (Flash, Hydrogen, NIM, Groq, Ollama)."""

    turns: deque[tuple[str, str]] = field(default_factory=lambda: deque(maxlen=6))
    last_tier: str = ""

    def add(self, user_msg: str, assistant_msg: str, tier: str) -> None:
        u = user_msg.strip().replace("\n", " ")[:280]
        a = assistant_msg.strip().replace("\n", " ")[:360]
        self.turns.append((u, a))
        self.last_tier = tier

    def build_bridge_prompt(self, prompt: str, target_tier: str) -> str:
        if not self.turns or (self.last_tier == target_tier and target_tier != "aux"):
            return prompt
        lines = ["[Contexto reciente del chat para coherencia]:"]
        for i, (u, a) in enumerate(self.turns, 1):
            lines.append(f"{i}. Usuario: {u} -> Respuesta: {a}")
        lines.append(f"\nSolicitud actual:\n{prompt}")
        return "\n".join(lines)

    def clear(self) -> None:
        self.turns.clear()
        self.last_tier = ""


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


def call_aux_model(config: AgentConfig, system_msg: str, user_msg: str, max_tokens: int = 1024, model_override: str = "") -> str:
    """Llama a un segundo modelo compatible con OpenAI (NVIDIA NIM, Groq, OpenRouter, Mistral, Cerebras u Ollama)."""
    url = config.aux_base_url.rstrip("/") + "/chat/completions"
    payload = json.dumps(
        {
            "model": model_override or config.aux_model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.1,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "gemini-code-agent"}
    if config.aux_api_key:
        headers["Authorization"] = f"Bearer {config.aux_api_key}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"].strip()


def _heuristic_profile(model_id: str, latency_ms: int) -> dict[str, Any]:
    low = model_id.lower()
    is_light = any(k in low for k in ("lite", "flash", "mini", "8b", "7b", "3b", "4b", "9b", "nano", "haiku"))
    is_coder = any(k in low for k in ("coder", "codestral", "deepseek", "hydrogen", "qwen", "70b", "32b", "pro"))
    return {
        "tier": "LIGERO" if (is_light and "hydrogen" not in low) else "PESADO",
        "latency_ms": latency_ms,
        "rapida": 9 if is_light else 6,
        "codigo": 9 if is_coder else 7,
        "datos_bi": 9 if ("hydrogen" in low or "70b" in low or "32b" in low or "pro" in low) else 6,
    }


def _ai_evaluate_models(
    latencies: dict[str, int],
    ask_fast_fn,
) -> dict[str, dict[str, Any]]:
    """Usa una respuesta rápida de IA para clasificar LIGERO/PESADO y calificar cada modelo por tarea."""
    profiles = {m: _heuristic_profile(m, ms) for m, ms in latencies.items()}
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
    max_to_test: int = 15,
) -> tuple[list[str], dict[str, dict[str, Any]], str]:
    """Consulta /models, prueba en paralelo midiendo latencia y califica con IA cuál es LIGERO/PESADO y mejor por tarea."""
    base = base_url.rstrip("/")
    headers = {"User-Agent": "gemini-code-agent"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    req = urllib.request.Request(f"{base}/models", headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    items = raw.get("data", []) if isinstance(raw, dict) else []
    skip_words = ("embed", "whisper", "tts", "audio", "guard", "rerank", "clip", "sdxl", "flux", "image", "vision-only")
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
            "coder" not in s.lower(),
            "qwen" not in s.lower() and "deepseek" not in s.lower(),
            "llama" not in s.lower() and "mistral" not in s.lower(),
            s.lower(),
        )
    )
    to_test = candidates[:max_to_test]

    def probe(model_id: str) -> tuple[str, int] | None:
        t0 = time.perf_counter()
        payload = json.dumps(
            {
                "model": model_id,
                "messages": [{"role": "user", "content": "OK"}],
                "max_tokens": 5,
            }
        ).encode("utf-8")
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
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(probe, m): m for m in to_test}
        for fut in as_completed(futures):
            res = fut.result()
            if res:
                latencies[res[0]] = res[1]

    if not latencies:
        return [], {}, f"Se leyeron {len(candidates)} modelos, pero ninguno respondió (verifica tu API key o cuota)."

    fastest_model = min(latencies, key=lambda k: latencies[k])

    def ask_fast(eval_prompt: str) -> str:
        payload = json.dumps(
            {
                "model": fastest_model,
                "messages": [{"role": "user", "content": eval_prompt}],
                "max_tokens": 450,
                "temperature": 0.1,
            }
        ).encode("utf-8")
        p_headers = {**headers, "Content-Type": "application/json"}
        p_req = urllib.request.Request(f"{base}/chat/completions", data=payload, headers=p_headers, method="POST")
        with urllib.request.urlopen(p_req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))["choices"][0]["message"]["content"]

    profiles = _ai_evaluate_models(latencies, ask_fast)
    working = sorted(
        latencies.keys(),
        key=lambda m: (profiles[m]["codigo"] + profiles[m]["datos_bi"], -latencies[m]),
        reverse=True,
    )
    best_light = min((m for m in working if profiles[m]["tier"] == "LIGERO"), key=lambda m: latencies[m], default=fastest_model)
    best_heavy = max(working, key=lambda m: profiles[m]["codigo"] + profiles[m]["datos_bi"])
    summary = f"{len(working)}/{len(to_test)} activos | Ligero: {best_light} ({latencies[best_light]}ms) | Pesado: {best_heavy}"
    return working, profiles, summary


def classify_task_local(prompt: str) -> tuple[str, str]:
    """Devuelve (nivel: 'SIMPLE'|'PESADA', categoria: 'rapida'|'codigo'|'datos_bi')."""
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
        self.client = genai.Client(api_key=config.api_key)
        self.tracker = TokenTracker(last_model_used=config.model)
        self.shared_ctx = SharedContextMemory()
        self.chats: dict[str, Any] = {}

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
        mem_file = get_app_home() / "memory.md"
        if mem_file.exists():
            mem = mem_file.read_text(encoding="utf-8").strip()
            if mem:
                return BASE_SYSTEM_PROMPT + "\nMemoria PC:\n" + mem[:1500]
        return BASE_SYSTEM_PROMPT

    def reset_chat(self) -> None:
        self.tracker.turn_count = 0
        self.chats.clear()
        self.shared_ctx.clear()

    def set_thinking_level(self, level: str) -> None:
        self.config.thinking_level = level.upper()
        self.chats.clear()

    def _pick_best_rated_model(self, tier_need: str, category: str, is_aux: bool = False) -> str:
        profiles = self.config.load_model_profiles()
        bucket = profiles.get("aux" if is_aux else "gemini", {})
        if not bucket:
            if is_aux:
                return self.config.aux_model
            return self.config.fast_model if tier_need == "fast" else self.config.model

        want_tier = "LIGERO" if tier_need == "fast" else "PESADO"
        filtered = [m for m, info in bucket.items() if info.get("tier") == want_tier] or list(bucket.keys())
        return max(filtered, key=lambda m: int(bucket[m].get(category, 5)))

    def _route_and_purify(self, prompt: str, force_complexity: str = "auto") -> tuple[str, str, str, str]:
        """Devuelve (tier: 'fast'|'strong', model_name, route_label, prompt_depurado)."""
        if not self.config.auto_route and force_complexity == "auto":
            return "strong", self.config.model, "Fijo (Potente)", prompt

        nivel, category = classify_task_local(prompt)
        if force_complexity == "facil":
            nivel = "SIMPLE"
        elif force_complexity == "compleja":
            nivel = "PESADA"

        if self.config.aux_provider != "none" and self.config.use_aux_compressor:
            try:
                sys_msg = (
                    "Eres un enrutador y depurador técnico. "
                    "Clasifica en SIMPLE (leer carpeta/archivo, listar, saludo) o PESADA (Power BI .pbix, DAX, depurar, código complejo) "
                    "y categoría (rapida | codigo | datos_bi). Depura el prompt manteniendo rutas exactas. "
                    'Responde SOLO JSON: {"nivel":"SIMPLE"|"PESADA","cat":"rapida"|"codigo"|"datos_bi","prompt":"..."}'
                )
                raw = call_aux_model(self.config, sys_msg, prompt, max_tokens=450)
                match = re.search(r"\{.*\}", raw, re.S)
                if match:
                    parsed = json.loads(match.group(0))
                    if force_complexity == "auto":
                        nivel = str(parsed.get("nivel", nivel)).upper()
                    category = str(parsed.get("cat", category)).lower()
                    prompt = str(parsed.get("prompt") or prompt).strip()
            except Exception:
                pass

        tier = "fast" if nivel == "SIMPLE" else "strong"
        chosen = self._pick_best_rated_model(tier, category, is_aux=False)
        icon = "⚡" if tier == "fast" else "🧠"
        label = f"{icon} {nivel.capitalize()} [{category}]"
        return tier, chosen, label, prompt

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
        if self.config.aux_provider != "none" and prompt.startswith("@local "):
            raw_q = prompt[7:]
            _, category = classify_task_local(raw_q)
            aux_m = self._pick_best_rated_model("fast", category, is_aux=True)
            bridged = self.shared_ctx.build_bridge_prompt(raw_q, "aux")
            ans = call_aux_model(self.config, "Responde como asistente técnico conciso en español.", bridged, model_override=aux_m)
            self.shared_ctx.add(raw_q, ans, "aux")
            self.tracker.record(0, 0, 0, aux_m, f"🖥️ Local/NIM [{category}]")
            return ans

        self.tracker.turn_count += 1
        if self.tracker.turn_count > self.tracker.max_turns:
            self.reset_chat()
            self.tracker.turn_count = 1

        tier, active_model, route_label, depurado = self._route_and_purify(prompt, force_complexity=force_complexity)
        bridged_prompt = self.shared_ctx.build_bridge_prompt(depurado, tier)
        think = "LOW" if tier == "fast" else (self.config.thinking_level or "LOW")
        chat = self._get_chat(active_model, think)

        for attempt in range(3):
            try:
                with self.console.status(f"[bold cyan]{route_label} · {active_model}...[/bold cyan]"):
                    response = chat.send_message(bridged_prompt)
                self._record_usage(response, active_model, route_label)
                ans = extract_response_text(response)
                self.shared_ctx.add(prompt, ans, tier)
                return ans
            except Exception as exc:
                msg = str(exc)
                if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
                    match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
                    wait_sec = min(30.0, float(match.group(1)) + 2.0) if match else 12.0
                    if attempt < 2:
                        time.sleep(wait_sec)
                        continue
                raise
        return "Límite de cuota temporal alcanzado; intenta de nuevo en unos segundos."

    def run_interactive(self) -> None:
        self.console.print(Panel(f"gemini-code activo | Fuerte: {self.config.model} | Rápido: {self.config.fast_model}", border_style="green"))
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
