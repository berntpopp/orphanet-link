"""Parser for ``en_product9_prev.xml`` — epidemiology / prevalence.

Yields one row per ``<Prevalence>`` entry nested under each ``<Disorder>``.
A single disorder may carry multiple prevalence records (different types,
geographic regions, or validation states), so the returned list has one dict
per prevalence item rather than one per disorder.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lxml import etree

from . import _common as c

#: NJDBOR case reports: type (the classic qualification) -> count element.
_REPORT_COUNT = {"Case(s)": "CaseNumber", "Family(ies)": "FamilyNumber"}


def _row(prev: etree._Element) -> dict[str, Any]:
    """Map a classic ``<Prevalence>`` element to a row."""
    return {
        "prevalence_type": c.named(prev, "PrevalenceType"),
        "prevalence_class": c.named(prev, "PrevalenceClass"),
        "val_moy": c.to_float(c.text(prev, "ValMoy")),
        "geographic": c.named(prev, "PrevalenceGeographic"),
        "qualification": c.named(prev, "PrevalenceQualification"),
        "validation_status": c.named(prev, "PrevalenceValidationStatus"),
        "source": c.text(prev, "Source"),
    }


def _country(name: str | None) -> str | None:
    """Restore the classic casing of a country: ``KOREA, REPUBLIC OF`` -> ``Korea, Republic of``."""
    if name is None:
        return None
    return " ".join(
        word.lower() if word in {"OF", "AND"} else word.capitalize() for word in name.split()
    )


def _njdbor_source(prev: etree._Element) -> str | None:
    """Rebuild the classic ``21533827[PMID]_[EXPERT]_ORPHANET`` source string."""
    parts = []
    for ref in prev.iterfind(
        "PrevalenceExternalReferenceSourceAssociationList/"
        "PrevalenceExternalReferenceSourceAssociation"
    ):
        kind = c.text(ref, "ExternalReferenceSource/Source")
        parts.append((c.text(ref, "Reference") or "") + (f"[{kind.upper()}]" if kind else ""))
    if c.text(prev, "ExpertValidation") == "true":
        parts.append("[EXPERT]")
    if c.text(prev, "OrphanetCalculation") == "true":
        parts.append("ORPHANET")
    return "_".join(filter(None, parts)) or None


def _njdbor_row(prev: etree._Element) -> dict[str, Any]:
    """Map an NJDBOR ``<Prevalence>`` element onto the classic row vocabulary.

    The validation status is no longer published, so it is null rather than guessed. The
    qualification is not an element either, but it follows from which value is given.
    """
    kind = c.named(prev, "PrevalenceType")
    count = _REPORT_COUNT.get(kind or "")
    value = c.to_float(c.text(prev, count or "AverageValue"))
    qualification = kind if count else "Class only" if value is None else "Value and class"
    return {
        "prevalence_type": "Cases/families" if count else kind,
        "prevalence_class": c.named(prev, "PrevalenceClass"),
        "val_moy": value,
        # An estimate with neither a region nor a country is a "Specific population".
        "geographic": c.named(prev, "PrevalenceContinent")
        or _country(c.named(prev, "Country"))
        or "Specific population",
        "qualification": qualification,
        "validation_status": None,
        "source": _njdbor_source(prev),
    }


def parse(path: str | Path) -> list[dict[str, Any]]:
    """Parse ``en_product9_prev.xml`` into one prevalence row per entry.

    Args:
        path: Filesystem path to the Orphadata product-9-prev XML file.

    Returns:
        A list of dicts, each representing one ``<Prevalence>`` element with
        the fields ``orpha_code``, ``prevalence_type``, ``prevalence_class``,
        ``val_moy``, ``geographic``, ``qualification``, ``validation_status``,
        and ``source``.
    """
    rows: list[dict[str, Any]] = []
    for disorder in c.iter_disorders(path, "DisorderList"):
        code = c.text(disorder, "OrphaCode")
        if not code:
            continue

        for prev in disorder.findall("PrevalenceList/Prevalence"):
            rows.append({"orpha_code": code, **_row(prev)})
        for prev in disorder.findall(
            "DisorderPrevalenceAssociationList/DisorderPrevalenceAssociation/Prevalence"
        ):
            rows.append({"orpha_code": code, **_njdbor_row(prev)})
    return rows
