"""Pruebas unitarias para Mesa de IAs, failover a Nemotron/NIM, calificación IA, 20 skills, WebBridge y contexto compartido."""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

if "google.genai" not in sys.modules:
    try:
        from google import genai as _genai  # noqa: F401
    except ImportError:
        google_mod = sys.modules.setdefault("google", types.ModuleType("google"))
        genai_mod = types.ModuleType("google.genai")
        genai_mod.types = types.SimpleNamespace(
            GenerateContentResponse=object,
            GenerateContentConfig=lambda **kw: kw,
            ThinkingConfig=lambda **kw: kw,
            AutomaticFunctionCallingConfig=lambda **kw: kw,
        )
        genai_mod.Client = lambda **kw: types.SimpleNamespace(chats=types.SimpleNamespace(create=lambda **c: None))
        google_mod.genai = genai_mod
        sys.modules["google.genai"] = genai_mod
        sys.modules["google.genai.types"] = genai_mod.types

from gemini_code.agent import CodingAgent, discover_and_test_aux_models
from gemini_code.builtin_skills import BUILTIN_SKILLS, ensure_builtin_skills
from gemini_code.config import AUX_PROVIDERS, AgentConfig
from gemini_code.gui import GeminiCodeGUI, WebBridge, _get_web_ui_dir, launch_gui
from gemini_code.tools import ToolKit


class _FakeResp:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestToolKit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = AgentConfig(
            api_key="test-key",
            aux_provider="nvidia_nim",
            aux_api_key="nvapi-test",
            auto_approve=True,
            devices_file=Path(self.tmp.name) / "devices.json",
            profiles_file=Path(self.tmp.name) / "profiles.json",
            agents_file=Path(self.tmp.name) / "agents.json",
        )
        self.kit = ToolKit(self.cfg)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_write_read_edit_file(self) -> None:
        fpath = Path(self.tmp.name) / "demo.py"
        res_write = self.kit.write_file(str(fpath), "x = 1\ny = 2\n")
        self.assertIn("Guardado:", res_write)
        self.assertIn("1: x = 1", self.kit.read_file(str(fpath)))
        res_edit = self.kit.edit_file(str(fpath), "y = 2", "y = 42")
        self.assertIn("Actualizado:", res_edit)
        self.assertGreaterEqual(len(self.kit.changes_log), 2)
        self.assertIn("+y = 42", self.kit.changes_log[-1]["diff"])

    def test_inspect_dataset_csv(self) -> None:
        csv_path = Path(self.tmp.name) / "ventas.csv"
        csv_path.write_text("fecha,monto\n2026-01-01,100\n2026-01-02,250\n", encoding="utf-8")
        res = self.kit.inspect_dataset(str(csv_path))
        self.assertIn("ventas.csv", res)

    def test_mesa_failover_gemini_to_nemotron_and_20_skills(self) -> None:
        self.cfg.save_model_profiles({
            "gemini": {
                "gemini-3.6-flash": {"engine": "gemini", "tier": "LIGERO", "rapida": 9, "codigo": 8, "datos_bi": 8, "latency_ms": 200},
            },
            "aux": {
                "nvidia/llama-3.1-nemotron-70b-instruct": {"engine": "aux", "tier": "PESADO", "rapida": 8, "codigo": 10, "datos_bi": 9, "latency_ms": 350},
            },
        })
        agent = CodingAgent(self.cfg)
        self.assertEqual(len(agent.skill_catalog), 38)
        self.assertEqual(len(agent.external_skills), 62)
        skill_names = {name for name, _ in agent.skill_catalog}
        self.assertTrue(
            {"pbix_deep_analyzer", "os_rebuilder_studio", "executive_deck_pro", "media_studio_pro", "github_ops_pro", "plugin_manager", "claude_word_docx", "claude_frontend_studio", "claude_skill_creator", "claude_mcp_bridge", "skill_hub"}.issubset(skill_names)
        )
        tool_names = {t["function"]["name"] for t in agent._openai_tools}
        self.assertIn("run_skill", tool_names)

        class _BrokenChat:
            def send_message(self, _p):
                raise RuntimeError("429 RESOURCE_EXHAUSTED retry in 20723s")

        agent._get_chat = lambda m, t: _BrokenChat()
        with patch(
            "gemini_code.agent.call_aux_chat",
            return_value={"choices": [{"message": {"content": "Respondido por Nemotron desde la mesa."}}]},
        ):
            out = agent.ask("lee los archivos de la carpeta descargas")
        self.assertIn("Nemotron", out)
        self.assertEqual(agent.tracker.last_model_used, "nvidia/llama-3.1-nemotron-70b-instruct")

    def test_web_bridge_and_html_ui(self) -> None:
        index_html = _get_web_ui_dir() / "index.html"
        self.assertTrue(index_html.is_file())
        bridge = WebBridge(self.cfg)
        state = bridge.get_state()
        self.assertEqual(state["base_skills_count"], 38)
        self.assertEqual(state["external_skills_count"], 62)
        self.assertEqual(state["skills_count"], 100)
        self.assertIn("nvidia_nim", state["providers"])
        with patch.object(GeminiCodeGUI, "run", return_value=None):
            launch_gui(self.cfg)

    def test_six_free_providers_ai_eval_and_presets(self) -> None:
        for p in ("nvidia_nim", "groq", "openrouter", "mistral", "cerebras", "ollama_local"):
            self.assertIn(p, AUX_PROVIDERS)

        def fake_urlopen(req, timeout=20):
            if req.full_url.endswith("/models"):
                return _FakeResp({"data": [{"id": "qwen/qwen2.5-coder-32b-instruct"}, {"id": "llama-3.1-8b-instant"}]})
            body = json.loads(req.data.decode("utf-8"))
            if "Clasifica cada modelo" in body["messages"][0]["content"]:
                return _FakeResp({
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "qwen/qwen2.5-coder-32b-instruct": {"tier": "PESADO", "rapida": 6, "codigo": 10, "datos_bi": 9},
                                "llama-3.1-8b-instant": {"tier": "LIGERO", "rapida": 10, "codigo": 7, "datos_bi": 6},
                            })
                        }
                    }]
                })
            return _FakeResp({"choices": [{"message": {"content": "OK"}}]})

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            working, profiles, msg = discover_and_test_aux_models("https://integrate.api.nvidia.com/v1", "nvapi-test")
        self.assertEqual(profiles["llama-3.1-8b-instant"]["tier"], "LIGERO")
        self.assertIn("sentados en la mesa", msg)



    def test_handoff_and_cooldown_recovery(self) -> None:
        csv_path = Path(self.tmp.name) / "datos.csv"
        csv_path.write_text("id,val\n1,99\n", encoding="utf-8")
        self.cfg.save_model_profiles({
            "aux": {
                "mistralai/mistral-large-4-1t-a52b": {"engine": "aux", "tier": "PESADO", "rapida": 6, "codigo": 8, "datos_bi": 10, "latency_ms": 200},
                "nvidia/llama-3.1-nemotron-70b-instruct": {"engine": "aux", "tier": "PESADO", "rapida": 8, "codigo": 10, "datos_bi": 8, "latency_ms": 300},
            },
        })
        self.cfg.use_aux_compressor = False
        agent = CodingAgent(self.cfg)
        calls = {"n": 0, "nemotron_prompt": ""}

        def fake_chat(cfg, messages, max_tokens=1400, model_override="", tools=None):
            calls["n"] += 1
            if "mistral" in model_override:
                if calls["n"] == 1:
                    return {
                        "choices": [{
                            "message": {
                                "content": "",
                                "tool_calls": [{
                                    "id": "tc1",
                                    "function": {"name": "inspect_dataset", "arguments": json.dumps({"path": str(csv_path)})},
                                }],
                            }
                        }]
                    }
                raise RuntimeError("429 RESOURCE_EXHAUSTED retry in 180s")
            calls["nemotron_prompt"] = messages[-1]["content"]
            return {"choices": [{"message": {"content": "Continuado por Nemotron con datos.csv."}}]}

        with patch("gemini_code.agent.call_aux_chat", side_effect=fake_chat):
            out = agent.ask(f"analiza {csv_path}")
        self.assertIn("Nemotron", out)
        self.assertIn("Progreso ya ejecutado por la IA anterior", calls["nemotron_prompt"])
        self.assertIn("datos.csv", calls["nemotron_prompt"])
        cds = agent.get_cooldown_status()
        self.assertEqual(len(cds), 1)
        self.assertEqual(cds[0]["model"], "mistralai/mistral-large-4-1t-a52b")
        # Simular expiración del cooldown y verificar recuperación automática
        agent.cooldowns["mistralai/mistral-large-4-1t-a52b"] = 1.0
        self.assertTrue(agent._is_available("mistralai/mistral-large-4-1t-a52b"))
        self.assertEqual(agent.get_cooldown_status(), [])



    def test_pbix_deep_analyzer_and_design_kit(self) -> None:
        import zipfile
        pbix_path = Path(self.tmp.name) / "ventas.pbix"
        layout = {
            "filters": json.dumps([{"name": "f_global"}]),
            "sections": [{
                "displayName": "Resumen Ventas",
                "filters": "[]",
                "visualContainers": [{
                    "x": 10, "y": 20, "width": 300, "height": 200,
                    "filters": "[]",
                    "config": json.dumps({"singleVisual": {"visualType": "barChart", "projections": {"Y": [{}]}}}),
                }],
            }],
        }
        schema = {
            "model": {
                "tables": [{"name": "Ventas", "measures": [{"name": "Total", "expression": "SUMX(FILTER(ALL(Ventas), Ventas[M]>0), Ventas[M])"}]}],
                "relationships": [{"fromTable": "Ventas", "toTable": "Calendario", "crossFilteringBehavior": "bothDirections"}],
            }
        }
        with zipfile.ZipFile(pbix_path, "w") as zf:
            zf.writestr("Report/Layout", json.dumps(layout).encode("utf-16-le"))
            zf.writestr("DataModelSchema", json.dumps(schema).encode("utf-16-le"))

        out_audit = self.kit.run_skill("pbix_deep_analyzer", json.dumps({"action": "full_audit", "path": str(pbix_path)}))
        self.assertIn("Resumen Ventas", out_audit)
        self.assertIn("barChart", out_audit)
        self.assertIn("Optimizar", out_audit)

        out_theme = self.kit.run_skill("pbix_design_kit", json.dumps({"action": "generate_theme", "output_dir": self.tmp.name}))
        self.assertIn("theme_stitch_dark.json", out_theme)
        self.assertTrue((Path(self.tmp.name) / "theme_stitch_dark.json").is_file())
        out_svg = self.kit.run_skill("pbix_design_kit", json.dumps({"action": "generate_svg_icons", "output_dir": self.tmp.name}))
        self.assertIn("Iconos SVG creados", out_svg)
        self.assertIn("read_closed_data", Path("~/.gemini-code/skills/pbix_deep_analyzer.py").expanduser().read_text(encoding="utf-8"))



    def test_github_cron_workflow_skill(self) -> None:
        ensure_builtin_skills()
        for s_name, (_d, s_code) in BUILTIN_SKILLS.items():
            compile(s_code, f"<skill:{s_name}>", "exec")
        out = self.kit.run_skill(
            "github_ops_pro",
            json.dumps({
                "action": "create_cron_workflow",
                "path": self.tmp.name,
                "workflow": "nightly.yml",
                "cron": "0 3 * * *",
                "command": "python run_report.py",
            }),
        )
        self.assertIn("nightly.yml", out)
        yml_file = Path(self.tmp.name) / ".github" / "workflows" / "nightly.yml"
        self.assertTrue(yml_file.is_file())
        self.assertIn("0 3 * * *", yml_file.read_text(encoding="utf-8"))



    def test_os_rebuilder_studio_inspect_artifact(self) -> None:
        import zipfile
        ensure_builtin_skills()
        jar_p = Path(self.tmp.name) / "demo.jar"
        with zipfile.ZipFile(jar_p, "w") as zf:
            zf.writestr("META-INF/MANIFEST.MF", "Manifest-Version: 1.0\n")
            zf.writestr("lib/arm64-v8a/libcore.so", b"ELF")
        out = self.kit.run_skill("os_rebuilder_studio", json.dumps({"action": "inspect_artifact", "path": str(jar_p)}))
        self.assertIn("demo.jar", out)
        self.assertIn("libcore.so", out)
        self.assertIn("research_software_specs", Path("~/.gemini-code/skills/os_rebuilder_studio.py").expanduser().read_text(encoding="utf-8"))



    def test_claude_base_and_50_external_skills(self) -> None:
        ensure_builtin_skills()
        out_fe = self.kit.run_skill("claude_frontend_studio", json.dumps({"output_path": str(Path(self.tmp.name) / "ui.html"), "title": "Demo UI", "theme": "emerald"}))
        self.assertIn("Frontend generado", out_fe)
        self.assertTrue((Path(self.tmp.name) / "ui.html").is_file())

        out_hub = self.kit.run_skill("skill_hub", json.dumps({"action": "search", "query": "postgres"}))
        self.assertIn("supabase-postgres-best-practices", out_hub)

        out_load = self.kit.run_skill("skill_hub", json.dumps({"action": "load", "name": "cloudflare-security-audit"}))
        self.assertIn("cloudflare-security-audit", out_load)
        self.assertIn("SSRF", out_load)


    def test_react_action_skill_fallback(self) -> None:
        self.cfg.use_aux_compressor = False
        self.cfg.save_model_profiles({
            "aux": {"test/model-a": {"engine": "aux", "tier": "PESADO", "rapida": 8, "codigo": 9, "datos_bi": 8, "latency_ms": 100}},
        })
        agent = CodingAgent(self.cfg)
        n = {"c": 0}
        def fake_chat(cfg, messages, max_tokens=1400, model_override="", tools=None):
            n["c"] += 1
            if n["c"] == 1:
                return {"choices": [{"message": {"content": '```json\n{"action": "skill_hub", "query": "postgres"}\n```'}}]}
            return {"choices": [{"message": {"content": "Skill ejecutada correctamente."}}]}
        with patch("gemini_code.agent.call_aux_chat", side_effect=fake_chat):
            out = agent.ask("busca postgres en skill_hub")
        self.assertIn("Skill ejecutada", out)
        self.assertTrue(any("Herramienta (ReAct)" in s["phase"] for s in agent.task_steps))


    def test_mistral_hex_garbage_fallback(self) -> None:
        self.cfg.use_aux_compressor = False
        self.cfg.save_model_profiles({
            "aux": {"mistralai/mistral-large-4-1t-a52b": {"engine": "aux", "tier": "PESADO", "rapida": 6, "codigo": 8, "datos_bi": 9, "latency_ms": 100}},
        })
        agent = CodingAgent(self.cfg)
        n = {"c": 0}
        def fake_chat(cfg, messages, max_tokens=1400, model_override="", tools=None):
            n["c"] += 1
            if n["c"] == 1:
                return {"choices": [{"message": {"content": "[D] 04501d640195be79011d\n[D] 0b4e123db71c55be8e34"}}]}
            return {"choices": [{"message": {"content": "Presentación generada correctamente."}}]}
        with patch("gemini_code.agent.call_aux_chat", side_effect=fake_chat):
            out = agent.ask("haz una presentacion del pbix")
        self.assertIn("Presentación generada", out)
        self.assertEqual(n["c"], 2)
        self.assertFalse(agent.is_running)

if __name__ == "__main__":
    unittest.main()
