"""Pruebas unitarias para herramientas locales, calificación IA, contexto compartido y agentes preset."""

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
        genai_mod.types = types.SimpleNamespace(GenerateContentResponse=object)
        google_mod.genai = genai_mod
        sys.modules["google.genai"] = genai_mod
        sys.modules["google.genai.types"] = genai_mod.types

from gemini_code.agent import SharedContextMemory, TokenTracker, classify_task_local, discover_and_test_aux_models
from gemini_code.config import AUX_PROVIDERS, AgentConfig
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

        res_read = self.kit.read_file(str(fpath))
        self.assertIn("1: x = 1", res_read)

        res_edit = self.kit.edit_file(str(fpath), "y = 2", "y = 42")
        self.assertIn("Actualizado:", res_edit)
        self.assertIn("y = 42", fpath.read_text(encoding="utf-8"))

    def test_inspect_dataset_csv(self) -> None:
        csv_path = Path(self.tmp.name) / "ventas.csv"
        csv_path.write_text("fecha,monto\n2026-01-01,100\n2026-01-02,250\n", encoding="utf-8")
        res = self.kit.inspect_dataset(str(csv_path))
        self.assertIn("ventas.csv", res)
        self.assertIn("['fecha', 'monto']", res)

    def test_register_and_load_device(self) -> None:
        res = self.kit.register_device("raspi", "ssh", "pi@192.168.1.50", "Raspberry Pi laboratorio")
        self.assertIn("guardado", res)
        devices = self.cfg.load_devices()
        self.assertIn("raspi", devices)
        self.assertEqual(devices["raspi"]["target"], "pi@192.168.1.50")

    def test_inspect_self_source(self) -> None:
        listing = self.kit.inspect_self_source()
        self.assertIn("tools.py", listing)
        self.assertIn("agent.py", listing)

    def test_adaptive_router_shared_context_and_tracker(self) -> None:
        self.assertEqual(classify_task_local("lee los archivos de la carpeta descargas"), ("SIMPLE", "rapida"))
        self.assertEqual(classify_task_local("analiza y modifica las métricas de un bi en ventas.pbix"), ("PESADA", "datos_bi"))

        ctx = SharedContextMemory()
        ctx.add("lista descargas", "encontré ventas.pbix", "fast")
        bridged = ctx.build_bridge_prompt("optimiza sus métricas", "strong")
        self.assertIn("ventas.pbix", bridged)

        tracker = TokenTracker()
        tracker.turn_count = 2
        tracker.record(50000, 1200, 51200, "gemini-4-hydrogen", "🧠 Pesada")
        stats = tracker.get_stats(250000)
        self.assertEqual(stats["tpm_used"], 50000)
        self.assertAlmostEqual(stats["tpm_pct"], 0.2)

    def test_six_free_providers_ai_eval_and_agent_presets(self) -> None:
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
        self.assertEqual(profiles["qwen/qwen2.5-coder-32b-instruct"]["tier"], "PESADO")
        self.assertIn("Ligero:", msg)

        res_preset = self.kit.create_agent_preset("Mi Auditor", "Revisa ventas.pbix", "compleja")
        self.assertIn("programado", res_preset)
        self.assertIn("Mi Auditor", self.kit.list_agent_presets())


if __name__ == "__main__":
    unittest.main()
