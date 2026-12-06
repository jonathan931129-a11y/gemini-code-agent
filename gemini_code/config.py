from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dotenv import load_dotenv, set_key


def get_app_home() -> Path:
    home = Path.home() / ".gemini-code"
    home.mkdir(parents=True, exist_ok=True)
    return home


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
    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    github_user: str = field(default_factory=lambda: os.getenv("GITHUB_USER", "jonathan931129-a11y"))
    github_token: str = field(default_factory=lambda: os.getenv("GITHUB_TOKEN", ""))
    auto_approve: bool = False
    workspace_dir: Path = field(default_factory=lambda: Path.cwd().resolve())
    devices_file: Path = field(default_factory=lambda: get_app_home() / "devices.json")

    def save_credentials(
        self,
        api_key: str,
        github_user: str = "jonathan931129-a11y",
        github_token: str = "",
        model: str = "gemini-3.5-flash-lite",
        source_dir: str = "",
    ) -> None:
        env_path = get_env_file()
        env_path.touch(exist_ok=True)
        self.api_key = api_key.strip()
        self.github_user = github_user.strip() or "jonathan931129-a11y"
        self.github_token = github_token.strip()
        self.model = model.strip() or "gemini-3.5-flash-lite"
        os.environ["GEMINI_API_KEY"] = self.api_key
        os.environ["GITHUB_USER"] = self.github_user
        os.environ["GITHUB_TOKEN"] = self.github_token
        os.environ["GEMINI_MODEL"] = self.model
        set_key(str(env_path), "GEMINI_API_KEY", self.api_key)
        set_key(str(env_path), "GITHUB_USER", self.github_user)
        set_key(str(env_path), "GITHUB_TOKEN", self.github_token)
        set_key(str(env_path), "GEMINI_MODEL", self.model)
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
