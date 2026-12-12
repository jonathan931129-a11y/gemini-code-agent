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
        self.assertEqual(len(agent.skill_catalog), 20)
        skill_names = {name for name, _ in agent.skill_catalog}
        self.assertTrue(
            {"pbix_engineer", "virtual_browser_learner", "adb_fastboot_mtk", "app_apk_builder", "oracle_sap_enterprise"}.issubset(skill_names)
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
        self.assertEqual(state["skills_count"], 20)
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


if __name__ == "__main__":
    unittest.main()
