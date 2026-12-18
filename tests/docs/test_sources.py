"""Sources registry tests (docs-evidence).

Invariants (PROMPT.md section 1, hard constraints 1 and 4):
* data/sources.yaml validates against schemas.SourcesFile;
* source ids are unique and well-formed (SRC_ + upper-case);
* every ``verified: true`` entry records a url and an ISO ``accessed`` date;
* every source id cited in docs/evidence/PARAMETER_EVIDENCE.md exists and is verified;
* every ``source:`` cited by a platform/scenario YAML file resolves to a verified registry entry.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from sim.core.schemas import (
    PLATFORM_DIR,
    REPO_ROOT,
    SCENARIO_DIR,
    SOURCES_FILE,
    Source,
    SourcesFile,
    load_sources,
)

ID_RE = re.compile(r"^SRC_[A-Z0-9_]+$")
EVIDENCE_MD = REPO_ROOT / "docs" / "evidence" / "PARAMETER_EVIDENCE.md"


def _raw_entries() -> list[dict]:
    raw = yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8"))
    assert isinstance(raw, dict) and isinstance(raw.get("sources"), list)
    return raw["sources"]


def test_sources_file_validates():
    srcs = load_sources()
    assert len(srcs) >= 20, "registry unexpectedly small"
    SourcesFile.model_validate(yaml.safe_load(SOURCES_FILE.read_text(encoding="utf-8")))


def test_ids_unique_and_well_formed():
    ids = [e["id"] for e in _raw_entries()]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    assert not dupes, f"duplicate source ids: {dupes}"
    bad = [i for i in ids if not ID_RE.match(i)]
    assert not bad, f"ids must match {ID_RE.pattern}: {bad}"


def test_verified_entries_have_url_and_accessed_date():
    for s in load_sources().values():
        if not s.verified:
            continue
        assert s.url, f"{s.id}: verified source needs a url"
        assert s.accessed, f"{s.id}: verified source needs an accessed date"
        d = date.fromisoformat(s.accessed)  # raises if not ISO yyyy-mm-dd
        assert date(2020, 1, 1) <= d <= date(2100, 1, 1), f"{s.id}: implausible accessed date {d}"
        assert s.notes.strip(), f"{s.id}: verified source must say how it was retrieved (notes)"


def test_unverified_entries_explain_why():
    for s in load_sources().values():
        if not s.verified:
            assert s.notes.strip(), f"{s.id}: unverified source must carry a note explaining why"


def test_years_plausible():
    for s in load_sources().values():
        if s.year is not None:
            assert 1800 <= s.year <= 2100, f"{s.id}: implausible year {s.year}"


def _evidence_ids() -> set[str]:
    if not EVIDENCE_MD.exists():
        return set()
    return set(re.findall(r"\bSRC_[A-Z0-9_]+\b", EVIDENCE_MD.read_text(encoding="utf-8")))


def test_evidence_digest_cites_only_verified_sources():
    """Every id quoted in PARAMETER_EVIDENCE.md must exist; ids in the value tables must be
    verified. (Unverified ids may appear only in the 'could not verify' section, which is
    introduced by the marker line '## NOT VERIFIED'.)"""
    if not EVIDENCE_MD.exists():
        pytest.skip("PARAMETER_EVIDENCE.md not written yet")
    text = EVIDENCE_MD.read_text(encoding="utf-8")
    srcs = load_sources()
    unknown = sorted(_evidence_ids() - set(srcs))
    assert not unknown, f"PARAMETER_EVIDENCE.md cites unknown source ids: {unknown}"
    value_part = text.split("## NOT VERIFIED")[0]
    cited = set(re.findall(r"\bSRC_[A-Z0-9_]+\b", value_part))
    unverified = sorted(i for i in cited if not srcs[i].verified)
    assert not unverified, f"value tables cite unverified sources: {unverified}"


def _yaml_source_refs(obj, out: list[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "source" and isinstance(v, str):
                out.append(v)
            else:
                _yaml_source_refs(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _yaml_source_refs(v, out)


@pytest.mark.parametrize(
    "path",
    sorted(PLATFORM_DIR.glob("*.yaml")) + sorted(SCENARIO_DIR.glob("*.yaml")),
    ids=lambda p: p.name,
)
def test_data_files_cite_registered_verified_sources(path: Path):
    """Property over all data files: any `source:` reference resolves to a verified entry."""
    refs: list[str] = []
    _yaml_source_refs(yaml.safe_load(path.read_text(encoding="utf-8")), refs)
    srcs = load_sources()
    for ref in refs:
        if not ref.startswith("SRC_"):
            continue  # free-text source fields (e.g. scenario notes) are out of scope here
        assert ref in srcs, f"{path.name}: cites unknown source {ref}"
        assert srcs[ref].verified, f"{path.name}: cites unverified source {ref} (mark value notional)"


def test_source_model_rejects_unknown_fields():
    with pytest.raises(ValidationError):
        Source.model_validate({"id": "SRC_X", "title": "t", "bogus": 1})
