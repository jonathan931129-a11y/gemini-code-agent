from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv, set_key

AUX_PROVIDERS: dict[str, dict[str, str]] = {
    "none": {
        "label": "Desactivado",
        "base_url": "",
        "default_model": "",
    },
    "nvidia_nim": {
        "label": "NVIDIA NIM (API gratuita)",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "default_model": "qwen/qwen2.5-coder-32b-instruct",
    },
    "groq": {
        "label": "Groq (API gratuita ultra rápida)",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
    },
    "openrouter": {
        "label": "OpenRouter (modelos :free)",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
    },
    "mistral": {
        "label": "Mistral AI (Free Tier)",
        "base_url": "https://api.mistral.ai/v1",
        "default_model": "codestral-latest",
    },
    "cerebras": {
        "label": "Cerebras (API gratuita)",
        "base_url": "https://api.cerebras.ai/v1",
        "default_model": "llama-3.3-70b",
    },
    "ollama_local": {
        "label": "Ollama Local (100% en tu PC)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "qwen2.5-coder:7b",
    },
}


def get_app_home() -> Path:
    home = Path.home() / ".gemini-code"
    home.mkdir(parents=True, exist_ok=True)
    return home


def get_skills_dir() -> Path:
    skills = get_app_home() / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    return skills


def get_env_file() -> Path:
    return get_app_home() / ".env"


load_dotenv(get_env_file(), override=False)
load_dotenv(override=False)


def get_source_dir() -> Path:
    if getattr(sys, "frozen", False):
        custom_src = os.getenv("GEMINI_CODE_SOURCE_DIR")
        if custom_src:
            return Path(custom_src).expanduser().resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


@dataclass
class AgentConfig:
    api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"))
    fast_model: str = field(default_factory=lambda: os.getenv("GEMINI_FAST_MODEL", "gemini-3.5-flash-lite"))
    auto_route: bool = field(default_factory=lambda: os.getenv("AUTO_ROUTE_MODELS", "1") == "1")
    tpm_limit: int = field(default_factory=lambda: int(os.getenv("GEMINI_TPM_LIMIT", "250000")))
    thinking_level: str = field(default_factory=lambda: os.getenv("GEMINI_THINKING_LEVEL", "LOW"))
    github_user: str = field(default_factory=lambda: os.getenv("GITHUB_USER", "jonathan931129-a11y"))
    github_token: str = field(default_factory=lambda: os.getenv("GITHUB_TOKEN", ""))
    aux_provider: str = field(default_factory=lambda: os.getenv("AUX_PROVIDER", "none"))
    aux_api_key: str = field(default_factory=lambda: os.getenv("AUX_API_KEY", os.getenv("NVIDIA_API_KEY", "")))
    aux_base_url: str = field(default_factory=lambda: os.getenv("AUX_BASE_URL", "https://integrate.api.nvidia.com/v1"))
    aux_model: str = field(default_factory=lambda: os.getenv("AUX_MODEL", "qwen/qwen2.5-coder-32b-instruct"))
    use_aux_compressor: bool = field(default_factory=lambda: os.getenv("USE_AUX_COMPRESSOR", "1") == "1")
    auto_approve: bool = False
    workspace_dir: Path = field(default_factory=lambda: Path.cwd().resolve())
    devices_file: Path = field(default_factory=lambda: get_app_home() / "devices.json")
    profiles_file: Path = field(default_factory=lambda: get_app_home() / "model_profiles.json")
    agents_file: Path = field(default_factory=lambda: get_app_home() / "agents.json")

    def save_credentials(
        self,
        api_key: str,
        github_user: str = "jonathan931129-a11y",
        github_token: str = "",
        model: str = "gemini-4-hydrogen",
        fast_model: str = "gemini-3.5-flash-lite",
        auto_route: bool = True,
        tpm_limit: int = 250000,
        thinking_level: str = "LOW",
        aux_provider: str = "none",
        aux_api_key: str = "",
        aux_base_url: str = "https://integrate.api.nvidia.com/v1",
        aux_model: str = "qwen/qwen2.5-coder-32b-instruct",
        use_aux_compressor: bool = True,
        source_dir: str = "",
    ) -> None:
        env_path = get_env_file()
        env_path.touch(exist_ok=True)
        self.api_key = api_key.strip()
        self.github_user = github_user.strip() or "jonathan931129-a11y"
        self.github_token = github_token.strip()
        self.model = model.strip() or "gemini-4-hydrogen"
        self.fast_model = fast_model.strip() or "gemini-3.5-flash-lite"
        self.auto_route = bool(auto_route)
        self.tpm_limit = max(10000, int(tpm_limit))
        self.thinking_level = thinking_level.strip().upper() or "LOW"
        self.aux_provider = aux_provider.strip() or "none"
        self.aux_api_key = aux_api_key.strip()
        self.aux_base_url = aux_base_url.strip() or "https://integrate.api.nvidia.com/v1"
        self.aux_model = aux_model.strip() or "qwen/qwen2.5-coder-32b-instruct"
        self.use_aux_compressor = bool(use_aux_compressor)

        pairs = {
            "GEMINI_API_KEY": self.api_key,
            "GITHUB_USER": self.github_user,
            "GITHUB_TOKEN": self.github_token,
            "GEMINI_MODEL": self.model,
            "GEMINI_FAST_MODEL": self.fast_model,
            "AUTO_ROUTE_MODELS": "1" if self.auto_route else "0",
            "GEMINI_TPM_LIMIT": str(self.tpm_limit),
            "GEMINI_THINKING_LEVEL": self.thinking_level,
            "AUX_PROVIDER": self.aux_provider,
            "AUX_API_KEY": self.aux_api_key,
            "NVIDIA_API_KEY": self.aux_api_key,
            "AUX_BASE_URL": self.aux_base_url,
            "AUX_MODEL": self.aux_model,
            "USE_AUX_COMPRESSOR": "1" if self.use_aux_compressor else "0",
        }
        for k, v in pairs.items():
            os.environ[k] = v
            set_key(str(env_path), k, v)
        if source_dir.strip():
            os.environ["GEMINI_CODE_SOURCE_DIR"] = source_dir.strip()
            set_key(str(env_path), "GEMINI_CODE_SOURCE_DIR", source_dir.strip())

    def load_devices(self) -> dict[str, dict[str, Any]]:
        if not self.devices_file.exists():
            return {}
        try:
            return json.loads(self.devices_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def save_devices(self, devices: dict[str, dict[str, Any]]) -> None:
        self.devices_file.write_text(json.dumps(devices, indent=2, ensure_ascii=False), encoding="utf-8")

    def load_model_profiles(self) -> dict[str, dict[str, Any]]:
        if not self.profiles_file.exists():
            return {}
        try:
            return json.loads(self.profiles_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def save_model_profiles(self, profiles: dict[str, dict[str, Any]]) -> None:
        self.profiles_file.write_text(json.dumps(profiles, indent=2, ensure_ascii=False), encoding="utf-8")

    def load_agent_presets(self) -> dict[str, dict[str, Any]]:
        if not self.agents_file.exists():
            return {
                "Organizador Descargas": {
                    "goal": "Lista y clasifica los archivos de la carpeta Descargas por tipo y tamaño.",
                    "complexity": "facil",
                },
                "Auditor Power BI": {
                    "goal": "Inspecciona un archivo .pbix, lista sus tablas, medidas DAX y sugiere optimizaciones.",
                    "complexity": "compleja",
                },
            }
        try:
            return json.loads(self.agents_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def save_agent_presets(self, presets: dict[str, dict[str, Any]]) -> None:
        self.agents_file.write_text(json.dumps(presets, indent=2, ensure_ascii=False), encoding="utf-8")
