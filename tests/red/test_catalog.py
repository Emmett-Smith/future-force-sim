"""Red catalog: covers the OOB, provenance complete, combat-value scale anchors."""

from sim.core.schemas import load_catalog, load_red_oob, load_scenario, numeric_leaves


def test_red_catalog_covers_oob_and_provenance():
    cat = load_catalog()
    oob = load_red_oob(load_scenario())
    assert {u.platform for u in oob.units} <= set(cat)
    for p in (c for c in cat.values() if c.side == "red"):
        assert p.provenance.default is not None and p.provenance.default.notional
        for path, _ in numeric_leaves(p):
            assert p.provenance.lookup(path) is not None, (p.id, path)
    assert cat["red_ifv"].combat_value == 1.0 and cat["red_mbt"].combat_value == 1.6
