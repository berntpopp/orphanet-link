"""Parser for ``en_product7.xml`` — linearisation (preferential parent).

Each ``<Disorder>`` maps to its single preferred parent via
``DisorderDisorderAssociationList/DisorderDisorderAssociation/TargetDisorder``.
Root disorders (no associations) yield a row with ``parent_code=None``.

Orphadata lists each association on BOTH of its disorders. On the parent's record
``TargetDisorder`` is an empty back-reference to the record itself and the child is
named by ``RootDisorder``: that is not a parent of this disorder, so it is skipped.
"""

from __future__ import annotations

from pathlib import Path

from . import _common as c


def parse(path: str | Path) -> list[dict[str, str | None]]:
    """Parse ``en_product7.xml`` into linearisation rows.

    Args:
        path: Filesystem path to the Orphadata product-7 XML file.

    Returns:
        A list of dicts, each with keys ``orpha_code`` (str) and
        ``parent_code`` (str | None).  Root nodes have ``parent_code=None``.
    """
    rows: list[dict[str, str | None]] = []
    for disorder in c.iter_disorders(path, "DisorderList"):
        code = c.text(disorder, "OrphaCode")
        if not code:
            continue

        parents: list[str | None] = [
            parent
            for assoc in disorder.findall(
                "DisorderDisorderAssociationList/DisorderDisorderAssociation"
            )
            if (parent := c.text(assoc, "TargetDisorder/OrphaCode"))
        ]
        rows.extend({"orpha_code": code, "parent_code": parent} for parent in parents or [None])

    return rows
