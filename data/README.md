# Dataset storage and license review

The catalog in `catalog/sources.json` records source, license, attribution,
geography, currency, coverage, file contracts, and current selection status.
Olist is selected for this non-commercial prototype under CC BY-NC-SA 4.0.
Do not use it for a commercial deployment unless separate rights are obtained.
UCI Online Retail II is deferred until an XLSX reader and explicit mapping are
implemented. Neither source is joined to the other or relabeled as Indian
business history.

Raw source data and Kaggle credentials are never committed. After downloading
Olist through Kaggle, place the extracted CSVs under `data/incoming/olist/` and
stage individual files through the ingestion CLI. The pipeline copies each file
to `data/raw/<source>/<content-version>/` once, records SHA-256 and schema
fingerprints in a batch manifest, and writes accepted rows to staging. Invalid
rows go to quarantine. No stage publishes canonical business records.

`catalog/olist-mapping-plan.json` records candidate source-to-canonical
relationships. Local schema profiles and relationship checks are complete,
but canonical transformations remain pending review. The product-category
translation check has unmatched source values; preserve these as untranslated
or resolve them before canonical publication. The geolocation file is excluded
from staging during initial ingestion to minimize coordinate data. Olist does
not supply inventory, marketing, support, or product-view history.

After staging all mapped CSVs, run `uv run python -m app.ingestion.cli
review-olist` from `backend` to check the documented source-key relationships.
The report contains counts only and does not emit source identifiers.

```text
data/
├── catalog/       # reviewed source and license metadata (tracked)
├── incoming/      # temporary downloads (ignored)
├── raw/            # write-once source copies (ignored)
├── manifests/      # source-version and batch manifests (ignored)
├── staging/        # normalized batch data (ignored)
├── quarantine/     # rejected rows and reports (ignored)
├── curated/        # future validated exports (ignored)
├── synthetic/      # future deterministic scenario data (ignored)
└── evaluation/     # local evaluation data (ignored)
```

The license review is a technical source-selection record, not a substitute
for rights clearance when deployment or redistribution plans change.
