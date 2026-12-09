"""Command line entry point for catalog inspection and CSV staging."""

import argparse
import json
from pathlib import Path

from app.ingestion.pipeline import IngestionError, stage_csv
from app.ingestion.registry import get_source, load_catalog
from app.ingestion.relationships import load_relationship_checks, review_relationships

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CATALOG_PATH = REPOSITORY_ROOT / "data" / "catalog" / "sources.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Governed dataset ingestion foundation")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog", help="List reviewed dataset candidates and license status")
    commands.add_parser("review-olist", help="Check registered Olist source-key relationships")
    commands.add_parser(
        "load-olist", help="Load the reviewed Olist batches into canonical commerce tables"
    )
    stage_parser = commands.add_parser("stage", help="Profile and stage one CSV source file")
    stage_parser.add_argument("source_id")
    stage_parser.add_argument("file", type=Path)
    stage_parser.add_argument("--mapping-version", default="unmapped")
    stage_parser.add_argument("--transform-version", default="csv-stage-v2")
    args = parser.parse_args()

    catalog = load_catalog(CATALOG_PATH)
    if args.command == "catalog":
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

    if args.command == "review-olist":
        raw_source = REPOSITORY_ROOT / "data" / "raw" / "olist-brazilian-ecommerce"
        raw_files = {file_path.name: file_path for file_path in raw_source.glob("*/*.csv")}
        checks = load_relationship_checks(
            REPOSITORY_ROOT / "data" / "catalog" / "olist-mapping-plan.json"
        )
        required_files = {
            str(check[key]) for check in checks for key in ("source_file", "target_file")
        }
        missing_files = sorted(required_files - raw_files.keys())
        if missing_files:
            parser.error(f"Stage all mapped source files first: {', '.join(missing_files)}")
        report = review_relationships(raw_files, checks)
        report_path = (
            REPOSITORY_ROOT
            / "data"
            / "manifests"
            / "olist-brazilian-ecommerce"
            / "relationship-review.json"
        )
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0

    if args.command == "load-olist":
        from app.config import get_settings
        from app.database.session import create_database_engine, create_session_factory
        from app.ingestion.olist_loader import load_olist_dataset

        engine = create_database_engine(get_settings().database_url)
        session_factory = create_session_factory(engine)
        try:
            with session_factory() as session:
                result = load_olist_dataset(
                    session,
                    catalog,
                    REPOSITORY_ROOT / "data",
                )
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))
        finally:
            engine.dispose()
        print(json.dumps(result, indent=2, default=str))
        return 0

    try:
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
