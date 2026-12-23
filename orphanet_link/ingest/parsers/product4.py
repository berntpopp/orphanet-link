"""Parser for ``en_product4.xml`` — HPO phenotype associations.

Yields one row per ``<HPODisorderAssociation>`` linking an Orphanet disorder
(identified by its OrphaCode) to an HPO term with an associated frequency
and optional diagnostic criteria flag.
"""

from __future__ import annotations

from pathlib import Path

from . import _common as c

#: NJDBOR renamed the 100% bucket; the ``frequency`` filter vocabulary is the classic one,
#: and an unmapped label would make ``Obligate (100%)`` silently match nothing.
_FREQUENCY_ALIAS = {"Always present (100%)": "Obligate (100%)"}


def parse(path: str | Path) -> list[dict[str, str | None]]:
    """Parse ``en_product4.xml`` into HPO disorder association rows.

    Args:
        path: Path to the ``en_product4.xml`` file.

    Returns:
        A list of dicts with keys: ``orpha_code``, ``hpo_id``, ``hpo_term``,
        ``frequency``, ``diagnostic_criteria``.
    """
    rows: list[dict[str, str | None]] = []
    for disorder in c.iter_disorders(path, "HPODisorderSetStatusList", item="Disorder"):
        code = c.text(disorder, "OrphaCode")
        if not code:
            continue

        for assoc in c.children(
            disorder,
            "HPODisorderAssociationList/HPODisorderAssociation",
            "HpoDisorderAssociationList/HpoDisorderAssociation",
        ):
            hpo_id = c.text(assoc, "HPO/HPOId", "Hpo/HpoId")
            if not hpo_id:
                continue
            frequency = c.named(assoc, "HPOFrequency", "HpoFrequency")

            rows.append(
                {
                    "orpha_code": code,
                    "hpo_id": hpo_id,
                    "hpo_term": c.text(assoc, "HPO/HPOTerm", "Hpo/HpoTerm"),
                    "frequency": _FREQUENCY_ALIAS.get(frequency or "", frequency),
                    "diagnostic_criteria": c.named(
                        assoc, "DiagnosticCriteria", "HpoCriteriaList/HpoCriteria"
                    ),
                }
            )
    return rows
