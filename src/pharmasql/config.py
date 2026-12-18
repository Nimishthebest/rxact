"""Read config/models.yaml and build chat models for each job.

What goes in:   a job name from config/models.yaml (semantic_query, answer, sql_fallback, ...)
                or a model id to use directly
What comes out: a LangChain chat model
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MODELS_YAML = ROOT / "config" / "models.yaml"


def models_config() -> dict:
    return yaml.safe_load(MODELS_YAML.read_text(encoding="utf-8"))


def model_name(job_or_model: str) -> str:
    """'sql_fallback' -> 'claude-sonnet-5-5'; anything not a job name is returned unchanged."""
    return models_config()["jobs"].get(job_or_model, job_or_model)


def chat_model(job_or_model: str, **kwargs):
    """kwargs go to the chat model, e.g. max_tokens. Thinking tokens count toward max_tokens on
    current Claude models, so keep it generous rather than tight."""
    from langchain.chat_models import init_chat_model

    kwargs.setdefault("max_tokens", 16_000)
    return init_chat_model(model_name(job_or_model), model_provider=models_config()["provider"], **kwargs)
