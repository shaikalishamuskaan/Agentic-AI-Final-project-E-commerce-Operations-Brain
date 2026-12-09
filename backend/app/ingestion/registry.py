"""Load and validate the checked-in source catalog."""

import json
from pathlib import Path

from app.ingestion.contracts import SourceCatalog


def load_catalog(path: Path) -> SourceCatalog:
    with path.open(encoding="utf-8") as catalog_file:
        return SourceCatalog.model_validate(json.load(catalog_file))


def get_source(catalog: SourceCatalog, source_id: str):
    for source in catalog.sources:
        if source.source_id == source_id:
            return source
    raise KeyError(f"Dataset source {source_id!r} is not registered.")
