"""Command line entry point for catalog inspection and CSV staging."""

import argparse
import json
from pathlib import Path

from app.ingestion.pipeline import IngestionError, stage_csv
from app.ingestion.registry import get_source, load_catalog

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CATALOG_PATH = REPOSITORY_ROOT / "data" / "catalog" / "sources.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Governed dataset ingestion foundation")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog", help="List reviewed dataset candidates and license status")
    load_novamart_parser = commands.add_parser(
        "load-novamart", help="Import the provided NovaMart synthetic archive"
    )
    load_novamart_parser.add_argument(
        "--data-root",
        type=Path,
        default=REPOSITORY_ROOT / "data" / "incoming" / "novamart-v1",
        help="Directory containing datasets/configs and datasets/generated",
    )
    stage_parser = commands.add_parser("stage", help="Profile and stage one CSV source file")
    stage_parser.add_argument("source_id")
    stage_parser.add_argument("file", type=Path)
    stage_parser.add_argument("--mapping-version", default="unmapped")
    stage_parser.add_argument("--transform-version", default="csv-stage-v2")
    args = parser.parse_args()

    if args.command == "catalog":
        catalog = load_catalog(CATALOG_PATH)
        print(
            json.dumps(
                [
                    {
                        "source_id": source.source_id,
                        "name": source.name,
                        "use_status": source.use_status,
                        "license": source.license_name,
                        "restrictions": source.use_restrictions,
                    }
                    for source in catalog.sources
                ],
                indent=2,
            )
        )
        return 0

    if args.command == "load-novamart":
        from sqlalchemy import select

        from app.config import get_settings
        from app.database.session import create_database_engine, create_session_factory
        from app.ingestion.novamart_importer import load_novamart_dataset

        engine = create_database_engine(get_settings().database_url)
        session_factory = create_session_factory(engine)
        try:
            with session_factory() as session:
                from app.database.models import User

                actor = session.scalar(select(User).where(User.role == "ADMIN").order_by(User.id))
                if actor is None:
                    parser.error("Create the bootstrap admin account before importing NovaMart.")
            with session_factory.begin() as session:
                result = load_novamart_dataset(session, args.data_root)
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))
        finally:
            engine.dispose()
        print(json.dumps(result, indent=2, default=str))
        return 0

    try:
        catalog = load_catalog(CATALOG_PATH)
        source = get_source(catalog, args.source_id)
        if source.use_status != "selected":
            raise IngestionError("This dataset is deferred or rejected in the source catalog.")
        if source.expected_files and args.file.name not in source.expected_files:
            raise IngestionError("File name is not registered for this dataset source.")
        result = stage_csv(
            source,
            args.file,
            raw_root=REPOSITORY_ROOT / "data" / "raw",
            staging_root=REPOSITORY_ROOT / "data" / "staging",
            quarantine_root=REPOSITORY_ROOT / "data" / "quarantine",
            batch_root=REPOSITORY_ROOT / "data" / "manifests" / "batches",
            mapping_version=args.mapping_version,
            transform_version=args.transform_version,
        )
    except (IngestionError, KeyError, OSError) as error:
        parser.error(str(error))
    print(result.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
