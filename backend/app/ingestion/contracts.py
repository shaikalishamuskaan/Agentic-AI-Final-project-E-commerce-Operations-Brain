"""Typed contracts for source metadata and file based ingestion batches."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl


class DatasetSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    name: str
    publisher: str
    source_url: HttpUrl
    license_name: str
    license_url: HttpUrl
    attribution_text: str
    use_status: Literal["selected", "deferred", "rejected"]
    use_restrictions: str
    domain: list[str]
    geography: str
    currency: str | None = None
    source_timezone: str | None = None
    date_coverage: str | None = None
    expected_files: list[str] = Field(default_factory=list)
    required_columns: list[str] = Field(default_factory=list)
    source_record_key: str | list[str] | None = None
    file_contracts: dict[str, CsvContract] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class CsvContract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_columns: list[str] = Field(default_factory=list)
    source_record_key: str | list[str] | None = None
    date_columns: list[str] = Field(default_factory=list)


class SourceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    catalog_version: str
    reviewed_at: datetime
    sources: list[DatasetSource]


class FileManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_name: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    size_bytes: int = Field(ge=0)
    row_count: int = Field(ge=0)
    columns: list[str]
    schema_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    duplicate_key_count: int = Field(default=0, ge=0)


class BatchStatus(StrEnum):
    STAGED = "STAGED"
    STAGED_WITH_REJECTIONS = "STAGED_WITH_REJECTIONS"


class IngestionBatchResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_id: str
    source_version: str
    status: BatchStatus
    files: list[FileManifest]
    rows_read: int = Field(ge=0)
    rows_accepted: int = Field(ge=0)
    rows_rejected: int = Field(ge=0)
    validation_counts: dict[str, int]
    mapping_version: str
    transform_version: str
    started_at: datetime
    completed_at: datetime
