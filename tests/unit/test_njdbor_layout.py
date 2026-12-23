"""Orphadata's December 2026 export (``<NJDBOR>`` root) parses to the classic vocabulary.

The fixtures under ``tests/fixtures/njdbor`` are trimmed records of the 2026-12-14
release. The classic-layout parser tests still guard the ``<JDBOR>`` files.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import pytest

from orphanet_link.config import OrphanetDataConfig
from orphanet_link.exceptions import BuildError
from orphanet_link.ingest.builder import build_database
from orphanet_link.ingest.parsers import (
    _common,
    funct_consequences,
    product1,
    product4,
    product6,
    product7,
    product9_ages,
    product9_prev,
)

CLASSIC = Path(__file__).parent.parent / "fixtures"
FX = CLASSIC / "njdbor"
PATHS = {
    "product1": FX / "en_product1.xml",
    "product4": FX / "en_product4.xml",
    "product6": FX / "en_product6.xml",
    "product7": FX / "en_product7.xml",
    "product9_prev": FX / "en_product9_prev.xml",
    "product9_ages": FX / "en_product9_ages.xml",
    "funct": FX / "en_funct_consequences.xml",
}


def test_release_stamp() -> None:
    assert _common.jdbor_stamp(PATHS["product1"]) == ("2026-12-14 11:18:08", "1.15 [2026-12-13]")


def test_product1_nomenclature_and_xrefs() -> None:
    result = product1.parse(PATHS["product1"])
    alexander = next(d for d in result.disorders if d["orpha_code"] == "58")
    assert alexander["disorder_flag"] == "1"
    assert alexander["expert_link"].endswith("Expert=58")
    assert alexander["definition"].startswith("A rare neurodegenerative disorder")
    icd = next(x for x in result.xrefs if x["orpha_code"] == "58" and x["source"] == "ICD-10")
    assert (icd["object_id"], icd["mapping_relation"]) == ("G93.8", "NTBT")
    assert icd["icd_relation"].startswith("Attributed code")
    assert icd["validation_status"] is None


def test_product4_phenotypes(tmp_path: Path) -> None:
    rows = product4.parse(PATHS["product4"])
    assert [r["hpo_id"] for r in rows][:2] == ["HP:0000712", "HP:0003307"]
    assert rows[0]["frequency"] == "Frequent (79-30%)"

    # The renamed 100% bucket must keep the label the ``frequency`` filter offers.
    renamed = tmp_path / "p4.xml"
    text = PATHS["product4"].read_text(encoding="utf-8")
    renamed.write_text(text.replace("Frequent (79-30%)", "Always present (100%)"), "utf-8")
    assert product4.parse(renamed)[0]["frequency"] == "Obligate (100%)"


def test_product6_genes() -> None:
    result = product6.parse(PATHS["product6"])
    gene = result.genes[0]
    assert (gene["gene_symbol"], gene["locus"], gene["hgnc_id"]) == ("KIF7", "15q26.1", "30497")
    assert result.associations[0]["association_type"] == "Disease-causing germline mutation(s) in"


def test_product7_parents() -> None:
    assert product7.parse(PATHS["product7"]) == [
        {"orpha_code": "166024", "parent_code": "93419"},
        {"orpha_code": "98006", "parent_code": None},
    ]


def test_product9_prevalence_vocabulary() -> None:
    rows = product9_prev.parse(PATHS["product9_prev"])
    by_code: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        by_code.setdefault(row["orpha_code"], []).append(row)

    assert [(r["geographic"], r["val_moy"]) for r in by_code["365"]] == [
        ("Europe", 0.8),
        ("Specific population", 4.8),
        ("Australia", 0.68),
        ("China", 2.0),
    ]
    estimate, reports = by_code["166024"]
    assert (estimate["qualification"], estimate["val_moy"]) == ("Class only", None)
    assert estimate["source"] == "11389160[PMID]_9689990[PMID]_ORPHANET"
    assert (reports["prevalence_type"], reports["qualification"], reports["val_moy"]) == (
        "Cases/families",
        "Case(s)",
        4.0,
    )
    assert reports["source"] == "9689990[PMID]_11389160[PMID]_[EXPERT]"
    assert by_code["895"][1]["qualification"] == "Family(ies)"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("KOREA, REPUBLIC OF", "Korea, Republic of"),
        ("UNITED STATES", "United States"),
        (None, None),
    ],
)
def test_country_casing(raw: str | None, expected: str | None) -> None:
    assert product9_prev._country(raw) == expected


def test_product9_ages_and_disabilities() -> None:
    ages = product9_ages.parse(PATHS["product9_ages"])
    assert ages.onsets == [("166024", "Neonatal"), ("166024", "Infancy")]
    assert ages.inheritance == [("166024", "Autosomal recessive")]
    assert funct_consequences.parse(PATHS["funct"])[0]["annotation"].startswith("Performing")


def test_build_from_njdbor_release(tmp_path: Path) -> None:
    db = build_database(
        OrphanetDataConfig(data_dir=tmp_path),
        PATHS,
        {"156": CLASSIC / "en_product3_156.xml"},
    )
    conn = sqlite3.connect(db)
    try:
        meta = conn.execute("SELECT orphanet_version, orphanet_date FROM meta").fetchone()
    finally:
        conn.close()
    assert meta == ("1.15 [2026-12-13]", "2026-12-14 11:18:08")


@pytest.mark.parametrize("key", ["product1", "product4", "product6", "product9_prev", "funct"])
def test_build_fails_when_a_product_parses_to_nothing(tmp_path: Path, key: str) -> None:
    """An unrecognised layout must not replace a good index with an empty one."""
    paths = {k: Path(shutil.copy(p, tmp_path)) for k, p in PATHS.items()}
    text = paths[key].read_text(encoding="utf-8")
    paths[key].write_text(text.replace("Association", "Renamed"), encoding="utf-8")
    config = OrphanetDataConfig(data_dir=tmp_path / "db")
    config.data_dir.mkdir()
    config.db_path.write_bytes(b"previous index")

    with pytest.raises(BuildError, match=f"No rows parsed from {key}"):
        build_database(config, paths, {})
    assert config.db_path.read_bytes() == b"previous index"


def test_build_fails_without_a_release_stamp(tmp_path: Path) -> None:
    broken = tmp_path / "en_product1.xml"
    text = PATHS["product1"].read_text(encoding="utf-8")
    broken.write_text(text.replace("NJDBOR", "OTHERROOT"), encoding="utf-8")
    with pytest.raises(BuildError, match="release stamp"):
        build_database(OrphanetDataConfig(data_dir=tmp_path), {**PATHS, "product1": broken}, {})
