"""``Excluded (0%)`` phenotype rows are negative annotations."""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

from orphanet_link.data.repository import OrphanetRepository


def test_find_disorders_by_phenotype_skips_excluded_rows(db_path: Path, tmp_path: Path) -> None:
    """``Excluded (0%)`` records that the disorder lacks the phenotype; it is not a match."""
    db = tmp_path / "orphanet.sqlite"
    shutil.copyfile(db_path, db)
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE phenotype SET frequency = 'Excluded (0%)' WHERE hpo_id = 'HP:0000256'")
    conn.close()
    repository = OrphanetRepository(db)
    try:
        result = repository.find_disorders_by_phenotype("HP:0000256")
    finally:
        repository.close()
    assert result["results"] == []
    assert result["total"] == 0
