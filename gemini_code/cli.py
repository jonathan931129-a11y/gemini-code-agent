from __future__ import annotations

import argparse
import sys
from rich.console import Console
from rich.markdown import Markdown

from .agent import CodingAgent
from .config import AgentConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gemini-code")
    parser.add_argument("--cli", action="store_true")
    parser.add_argument("-p", "--prompt", type=str, default="")
    parser.add_argument("-m", "--model", type=str, default="")
    parser.add_argument("--github-user", type=str, default="")
    parser.add_argument("--auto-approve", action="store_true")
    parser.add_argument("--exec-py", type=str, default="", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.exec_py:
        exec(compile(args.exec_py, "<gemini-code-exec>", "exec"), {"__name__": "__main__"})
        return 0

    config = AgentConfig()
    if args.model:
        config.model = args.model
    if args.github_user:
        config.github_user = args.github_user
    if args.auto_approve:
        config.auto_approve = True

    if not args.cli and not args.prompt:
        from .gui import launch_gui
        launch_gui(config)
        return 0

    console = Console()
    if not config.api_key:
        console.print("[bold red]Falta GEMINI_API_KEY.[/bold red]")
        return 1
    agent = CodingAgent(config=config, console=console)
    if args.prompt:
        console.print(Markdown(agent.ask(args.prompt)))
        return 0
    agent.run_interactive()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
