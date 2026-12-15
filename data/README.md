# Dataset storage and use

The selected catalog entry is NovaMart v1, a synthetic e-commerce operations
dataset supplied as a local ZIP archive. Its original creator and license are
not stated in the archive; keep it local until those rights are confirmed. It
represents one fictional Indian store in INR from 2026-09-02 through
2026-11-30. Do not present it as real company history or use it for
multi-year/regional comparisons.

Extract the archive under `data/incoming/novamart-v1/`. The importer verifies
SHA-256 checksums, declared row counts, and source relationships, then records
canonical sales rows and isolated simulation events. Ground-truth scenario
labels are deliberately not loaded into queryable data.

Raw downloads, staged data, and generated artifacts are ignored by Git. The
catalog records the source, provenance, restrictions, currency, coverage, and
expected files. Confirm original archive rights before redistribution.

```text
data/
├── catalog/       # selected source metadata (tracked)
├── incoming/      # local source archives (ignored)
├── raw/           # content-addressed source copies (ignored)
├── manifests/     # ingestion manifests (ignored)
├── staging/       # normalized batch data (ignored)
├── quarantine/    # rejected rows and reports (ignored)
├── curated/       # future validated exports (ignored)
├── synthetic/     # future deterministic scenario data (ignored)
└── evaluation/    # local evaluation data (ignored)
```
