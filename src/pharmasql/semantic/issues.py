"""Typed problems found while checking or compiling a SemanticQuery.

The message is for people (and for the LLM on retry). The code is for the router, which decides
what to do from it without matching text:
  no_join_path   a filter/breakdown and a metric live in data that is not linked
                 (e.g. dispensing channel with calls)            -> ask the user to clarify
  unknown_value  a filter value is not in the data               -> retry if there is a close match,
                                                                    otherwise refuse
  invalid        anything else (unknown metric, bad time spec...) -> retry with the message
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Issue(BaseModel):
    code: Literal["invalid", "no_join_path", "unknown_value"] = "invalid"
    message: str
    dimension: str | None = None
    table: str | None = None      # no_join_path: the fact table the metric comes from
    value: str | None = None      # unknown_value: what the question asked for
    suggestions: list[str] = []   # unknown_value: close matches in the data
    known_values: list[str] = []  # unknown_value: the full list, when it is short


def as_issue(problem: str | Issue) -> Issue:
    return problem if isinstance(problem, Issue) else Issue(message=problem)
