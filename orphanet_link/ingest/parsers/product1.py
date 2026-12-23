"""Parser for ``en_product1.xml`` — nomenclature + cross-references.

Yields one disorder record per ``<Disorder>`` (name, type, group, synonyms,
definition) and the flattened cross-references (one row per
``<ExternalReference>``), preserving the mapping relation and validation status.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from . import _common as c


@dataclass
class Product1Result:
    """Parsed product-1 rows."""

    disorders: list[dict[str, Any]] = field(default_factory=list)
    xrefs: list[dict[str, str | None]] = field(default_factory=list)


#: NJDBOR spells the classic ``DisorderFlag`` values out; keep one vocabulary in the index.
_ATTRIBUTE_FLAG = {"Historical entity": "512", "Head of classification": "128"}


def _flag(disorder: etree._Element) -> str | None:
    """Return the classic disorder flag value, derived from its NJDBOR spelling if needed."""
    flag = c.text(disorder, "DisorderFlagList/DisorderFlag/Value")
    active = c.text(disorder, "Active")
    if flag is not None or active is None:
        return flag
    if active != "true":
        return "8192"
    attribute = c.text(disorder, "DisorderAttributeList/DisorderAttribute/Name")
    return _ATTRIBUTE_FLAG.get(attribute or "", "1")


def parse(path: str | Path) -> Product1Result:
    """Parse ``en_product1.xml`` into disorder + xref rows."""
    result = Product1Result()
    for disorder in c.iter_disorders(path, "DisorderList"):
        code = c.text(disorder, "OrphaCode")
        if not code:
            continue

        definition = c.text(
            disorder,
            "SummaryInformationList/SummaryInformation/TextSectionList/TextSection/Contents",
            "DisorderSummaryInformationAssociationList/DisorderSummaryInformationAssociation/"
            "SummaryInformation/SummaryInformationTextSectionAssociationList/"
            "SummaryInformationTextSectionAssociation/TextSection/Contents",
        )

        result.disorders.append(
            {
                "orpha_code": code,
                "name": c.text(disorder, "Name"),
                "disorder_type": c.named(disorder, "DisorderType"),
                "disorder_group": c.named(disorder, "DisorderGroup"),
                "disorder_flag": _flag(disorder),
                "expert_link": c.text(disorder, "ExpertLink", "ExpertLinkList/ExpertLink"),
                "synonyms": [
                    s.text.strip()
                    for s in disorder.findall("SynonymList/Synonym")
                    if s.text and s.text.strip()
                ],
                "definition": definition,
            }
        )

        for ext in c.children(
            disorder,
            "ExternalReferenceList/ExternalReference",
            "DisorderExternalReferenceSourceAssociationList/"
            "DisorderExternalReferenceSourceAssociation",
        ):
            result.xrefs.append(
                {
                    "orpha_code": code,
                    "source": c.text(ext, "Source", "ExternalReferenceSource/Source"),
                    "object_id": c.text(ext, "Reference"),
                    "mapping_relation": c.relation_code(
                        c.named(
                            ext, "DisorderMappingRelation", "DisorderMappingProximityRelationship"
                        )
                    ),
                    "icd_relation": c.named(
                        ext,
                        "DisorderMappingICDRelation",
                        "DisorderMappingICDSpecificityRelationship",
                    ),
                    # NJDBOR no longer publishes a validation status: null, never guessed.
                    "validation_status": c.named(ext, "DisorderMappingValidationStatus"),
                    "ref_uri": c.text(ext, "DisorderMappingICDRefUrl"),
                }
            )
    return result
