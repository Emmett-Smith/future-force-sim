"""Optimizer (genome, repair, Pareto, end-to-end with fake engine) and sensitivity (OAT/Sobol)."""

import numpy as np
import pytest

from sim.analytics import optimizer as opt
from sim.analytics import sensitivity
from sim.api.schema import OptimizeRequest
from sim.core.schemas import ForceDesign, PlatformSpec, load_scenario

FAKE = "sim.analytics.fakes:fake_run"
PROV = {"default": {"notional": True, "rationale": "test"}}


def _p(pid, cat, crewed, cost, crew=0, **kw):
    return PlatformSpec.model_validate(dict(id=pid, name=pid, side="blue", domain=kw.pop("domain", "land"),
                                            category=cat, target_class="light_armor", mobility_class="tracked",
                                            crewed=crewed, crew=crew, unit_cost_usd=cost, provenance=PROV, **kw))


@pytest.fixture()
def catalog():
    return {p.id: p for p in [
        _p("blue_ifv", "maneuver", True, 4e6, crew=3, dismounts=6),
        _p("blue_mbt", "maneuver", True, 9e6, crew=4),
        _p("blue_uas_g2_isr", "isr", False, 3e5, domain="air",
           autonomy_levels=["human_directed", "human_in_the_loop", "human_on_the_loop"]),
        _p("blue_lm_small", "strike", False, 5e4, domain="air"),
        _p("blue_shorad", "air_defense", True, 1.5e7, crew=4),
    ]}


@pytest.fixture()
def base():
    return ForceDesign.model_validate({"id": "base", "name": "Base", "c2_nodes": [
        {"id": "cp", "name": "CP", "kind": "main_cp", "position": {"named": "CP_MAIN"}}], "elements": [
        {"id": "e1", "platform": "blue_ifv", "quantity": 20, "mission": "defend", "position": {"named": "BP_C2"}},
        {"id": "e2", "platform": "blue_mbt", "quantity": 10, "mission": "defend", "position": {"named": "BP_N2"}},
        {"id": "e3", "platform": "blue_ifv", "quantity": 10, "mission": "reserve", "reserve": True,
         "position": {"named": "BP_C3"}},
        {"id": "e4", "platform": "blue_uas_g2_isr", "quantity": 12, "mission": "screen", "position": {"named": "OP_C"}},
    ]})


def test_genome_application(catalog, base):
    sc = load_scenario()
    menu = opt.build_menu(catalog, 1.5e9)
    assert {m["platform"] for m in menu} >= {"blue_uas_g2_isr", "blue_lm_small", "blue_shorad"}
    params = {"q0": 2.0, "q1": 0.0, "a3": "hotl", "template": "forward", "reserve": "0.3",
              **{f"add{j}": 1 for j in range(len(menu))}}
    d = opt.apply_genome(base, params, menu=menu, catalog=catalog, scenario=sc, new_id="cand")
    el = {e.id: e for e in d.elements}
    assert el["e2"].quantity == 0 and el["e1"].position.named == "BP_C1"
    assert el["e4"].autonomy.value == "human_on_the_loop"
    man = el["e1"].quantity + el["e3"].quantity
    assert el["e3"].quantity == round(0.3 * man)
    assert sum(e.id.startswith("opt_add_") for e in d.elements) == len(menu)
    assert d.id == "cand" and "optimizer" in d.tags


def test_repair_respects_caps(catalog, base):
    big = base.model_copy(deep=True)
    for e in big.elements:
        e.quantity *= 50
    r = opt.repair(big, catalog, budget_cap=3e8, personnel_cap=500)
    cost, pers = opt.design_cost_personnel(r, catalog)
    assert cost <= 3e8 and pers <= 500


def test_pareto_mask():
    pts = np.array([[1, 1], [2, 2], [0, 3], [3, 0], [1, 1]])
    m = opt.pareto_mask(pts)
    assert list(m) == [True, False, True, True, False] or list(m) == [True, False, True, True, True]


def test_cells_crn_cover_variants():
    c = opt.eval_cells(["a", "b", "c"], ["x", "y"], 4, seed=1)
    assert {v for v, _, _ in c} == {"a", "b", "c"} and len({s for *_, s in c}) == len(c)
    assert c == opt.eval_cells(["a", "b", "c"], ["x", "y"], 4, seed=1)


def test_optimizer_end_to_end(tmp_path, monkeypatch, catalog, base):
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    req = OptimizeRequest(generations=2, population=6, runs_per_eval=5, coas="standard", seed=3)
    res = opt.run_optimizer(req, name="t", workers=1, run_fn=FAKE, base_designs={"base": base},
                            catalog=catalog, top_n=3, confirm_seeds=1)
    assert len(res.top_designs) == 3 and any(p.on_front for p in res.points)
    assert all(p.cost_usd <= 1.5e9 for p in res.points)
    out = tmp_path / "optimizer"
    for d in res.top_designs:
        assert (out / "designs" / f"{d}.yaml").exists() and (out / "evidence" / f"{d}.json").exists()
    assert (out / "latest.json").exists() and (out / "t_candidates.csv").exists()
    import json
    ev = json.loads((out / "evidence" / f"{res.top_designs[0]}.json").read_text())
    assert "confirmation_mc" in ev and ev["rank"] == 1


def test_sensitivity_oat_and_sobol(tmp_path, monkeypatch):
    monkeypatch.setenv("FFS_RESULTS_DIR", str(tmp_path))
    params = ["pk_mult", "pd_mult", "seize_ratio", "red_unit_breakpoint"]
    oat = sensitivity.run_oat("dS", params=params, runs_per_point=2, workers=1, run_fn=FAKE, designs={"dS": None})
    assert len(oat.params) == 4 and all(np.isfinite(p.swing) for p in oat.params)
    assert abs(oat.params[0].swing) >= abs(oat.params[-1].swing)
    assert (tmp_path / "sensitivity" / "dS_oat.json").exists()
    # OAT is resumable: second call runs nothing new and gives identical numbers
    oat2 = sensitivity.run_oat("dS", params=params, runs_per_point=2, workers=1, run_fn=FAKE, designs={"dS": None})
    assert [p.swing for p in oat2.params] == [p.swing for p in oat.params]
    sob = sensitivity.run_sobol("dS", top_k=3, n_base=16, workers=1, run_fn=FAKE, designs={"dS": None})
    assert len(sob.params) == 3 and all(p.ST is not None for p in sob.params)
    assert sob.params[0].ST >= sob.params[-1].ST
    with pytest.raises(ValueError):
        sensitivity.run_oat("dS", params=["not_a_param"], run_fn=FAKE, designs={"dS": None})
