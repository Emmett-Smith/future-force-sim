"""LLM planner: off by default, no network, no hard dependency on `anthropic`."""

from __future__ import annotations

from types import SimpleNamespace

from sim.red import llm_planner as lp
from sim.red.fakes import COAS


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("FFS_RED_LLM", raising=False)
    assert not lp.is_enabled()
    assert lp.plan_coa("x", COAS) is None
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert lp.plan_coa("x", COAS, enabled=True) is None  # no key -> off even if enabled


def test_fake_client_parse_and_validate():
    reply = '{"coa_id": "southern_flank", "overrides": {"h_hour_h": 3, "bogus": 1}, "rationale": "fast"}'
    msg = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=reply)])
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: msg)))
    plan = lp.plan_coa("Blue weak in south", COAS, client=client)
    assert plan is not None and plan.coa_id == "southern_flank"
    assert plan.coa.h_hour_h == 3 and plan.overrides == {"h_hour_h": 3}
    assert lp.parse_reply("no json here", COAS) is None
    assert lp.parse_reply('{"coa_id": "nope"}', COAS) is None
