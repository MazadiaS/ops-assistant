"""What the models are told, as plain text files."""

from pathlib import Path


def load(name: str) -> str:
    return (Path(__file__).parent / f"{name}.md").read_text(encoding="utf-8").strip()
