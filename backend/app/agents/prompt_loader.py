"""Prompt loader reading versioned prompts from the prompts/ directory."""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import PROMPTS_DIR


@lru_cache(maxsize=8)
def load_qualification_prompt(version: str = "v2") -> str:
    """Load versioned qualification prompt text from prompts/qualification_<version>.txt."""
    clean_ver = version.strip().lower()
    if clean_ver not in ("v1", "v2"):
        clean_ver = "v2"
    path = PROMPTS_DIR / f"qualification_{clean_ver}.txt"
    if not path.exists():
        raise FileNotFoundError(f"Qualification prompt not found: {path}")
    return path.read_text(encoding="utf-8")


@lru_cache(maxsize=2)
def load_followup_templates() -> dict[str, Any]:
    """Load approved follow-up templates from prompts/followup_templates.json."""
    path: Path = PROMPTS_DIR / "followup_templates.json"
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=2)
def load_extraction_schema() -> dict[str, Any]:
    """Load canonical extraction JSON schema."""
    path: Path = PROMPTS_DIR / "extraction_schema.json"
    return json.loads(path.read_text(encoding="utf-8"))
