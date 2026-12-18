"""OPTIONAL LLM operational planner for Red (OFF by default).

Given a short situation summary, asks a Claude model to pick one COA id from the library plus a
few bounded overrides, and returns a validated RedCOA. Active only if BOTH:
  * ``ANTHROPIC_API_KEY`` is set in the environment, and
  * it is explicitly enabled (``enabled=True`` argument or env ``FFS_RED_LLM=1``).
Never imported by default code paths; ``anthropic`` is imported lazily and its absence is
handled (returns None). Tests inject a fake client, so no network is needed. Any failure
(no key, no package, API error, refusal, unparsable reply, invalid COA) returns None and the
caller keeps its default COA. Deterministic simulation runs should not use this; it is a
what-if / red-team exploration aid.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from sim.core.schemas import RedCOA

DEFAULT_MODEL = "claude-sonnet-5-5"
#: Only these RedCOA fields may be overridden by the planner (bounded by the RedCOA schema).
ALLOWED_OVERRIDES = ("h_hour_h", "attack_type", "prep_fires_h", "ew_intensity", "uas_intensity",
                     "cyber_intensity", "maritime_intensity", "speed_mult", "reserve_fraction")

SYSTEM = (
    "You are the operations officer of a notional mechanized battalion in an unclassified "
    "training simulation. Choose the course of action most likely to defeat the described "
    "defense. Reply with only a JSON object: "
    '{"coa_id": <one of the given ids>, "overrides": {<optional fields>}, "rationale": <one sentence>}.'
)


@dataclass
class LLMPlan:
    coa: RedCOA
    coa_id: str
    overrides: dict[str, Any]
    rationale: str


def is_enabled(enabled: bool | None = None) -> bool:
    flag = enabled if enabled is not None else os.environ.get("FFS_RED_LLM", "") == "1"
    return bool(flag) and bool(os.environ.get("ANTHROPIC_API_KEY"))


def build_prompt(summary: str, coas: dict[str, RedCOA]) -> str:
    lib = [{"id": c.id, "name": c.name, "main_axis": c.main_axis, "attack_type": c.attack_type,
            "h_hour_h": c.h_hour_h} for c in coas.values()]
    return (f"Situation:\n{summary}\n\nCOA library:\n{json.dumps(lib, indent=1)}\n\n"
            f"Allowed overrides: {', '.join(ALLOWED_OVERRIDES)}.")


def parse_reply(text: str, coas: dict[str, RedCOA]) -> LLMPlan | None:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        base = coas[d["coa_id"]]
        ov = {k: v for k, v in dict(d.get("overrides") or {}).items() if k in ALLOWED_OVERRIDES}
        coa = RedCOA.model_validate({**base.model_dump(), **ov, "id": f"{base.id}+llm",
                                     "tags": [*base.tags, "llm"]})
    except Exception:
        return None
    return LLMPlan(coa=coa, coa_id=base.id, overrides=ov, rationale=str(d.get("rationale", "")))


def plan_coa(summary: str, coas: dict[str, RedCOA], *, enabled: bool | None = None,
             model: str = DEFAULT_MODEL, client: Any = None) -> LLMPlan | None:
    """Return an LLM-chosen COA or None (disabled / unavailable / failed)."""
    if client is None:
        if not is_enabled(enabled):
            return None
        try:
            import anthropic  # lazy: optional dependency (pip install .[llm])
        except ImportError:
            return None
        client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.create(
            model=model,
            max_tokens=2000,
            system=SYSTEM,
            messages=[{"role": "user", "content": build_prompt(summary, coas)}],
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except Exception:
        return None
    if getattr(resp, "stop_reason", None) == "refusal":
        return None
    text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
    return parse_reply(text, coas)
