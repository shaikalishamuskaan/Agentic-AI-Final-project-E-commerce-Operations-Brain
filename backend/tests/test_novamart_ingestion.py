import json
import shutil
from pathlib import Path
from uuid import UUID

import pytest
from conftest import session_for
from sqlalchemy import func, select

from app.database.models import (
    DatasetSource,
    IngestionBatch,
    NovaMartCampaign,
    NovaMartCampaignMetric,
    NovaMartCategory,
    NovaMartCustomer,
    NovaMartExperiment,
    NovaMartExperimentVariant,
    NovaMartInventory,
    NovaMartInventoryMovement,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartProduct,
    NovaMartPromotion,
    NovaMartPurchaseOrder,
    NovaMartPurchaseOrderItem,
    NovaMartRefund,
    NovaMartReview,
    NovaMartStore,
    NovaMartSupplier,
    NovaMartSupportTicket,
    NovaMartTicketMessage,
    NovaMartWarehouse,
    User,
)
from app.ingestion.novamart_importer import NovaMartLoadError, load_novamart_dataset

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = REPOSITORY_ROOT / "data" / "incoming" / "novamart-v1"
MODELS = (
    NovaMartStore,
    NovaMartCategory,
    NovaMartProduct,
    NovaMartCustomer,
    NovaMartOrder,
    NovaMartOrderItem,
    NovaMartPayment,
    NovaMartRefund,
    NovaMartWarehouse,
    NovaMartInventory,
    NovaMartInventoryMovement,
    NovaMartSupplier,
    NovaMartPurchaseOrder,
    NovaMartPurchaseOrderItem,
    NovaMartCampaign,
    NovaMartCampaignMetric,
    NovaMartPromotion,
    NovaMartExperiment,
    NovaMartExperimentVariant,
    NovaMartSupportTicket,
    NovaMartTicketMessage,
    NovaMartReview,
)


def test_novamart_imports_all_rows_as_historical_and_is_idempotent(auth_context) -> None:
    report = json.loads(
        (DATA_ROOT / "datasets/generated/novamart-v1/validation_report.json").read_text()
    )
    factory = auth_context.app.state.session_factory
    with factory.begin() as session:
        result = load_novamart_dataset(session, DATA_ROOT)
        assert result["status"] == "LOADED"
        assert result["business_records"] == report["total_business_records"] == 1030
        for model in MODELS:
            expected = report["table_counts"][model.__tablename__.removeprefix("novamart_")]
            assert session.scalar(select(func.count()).select_from(model)) == expected
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(model.dataset_version_id == UUID(str(result["dataset_version_id"])))
                )
                == expected
            )
        user_count = session.scalar(select(func.count()).select_from(User))
        assert user_count == 3
        assert session.scalar(select(func.count()).select_from(DatasetSource)) == 1
        assert session.scalar(select(func.count()).select_from(IngestionBatch)) == 1

    with factory.begin() as session:
        repeated = load_novamart_dataset(session, DATA_ROOT)
        assert repeated["status"] == "ALREADY_LOADED"
        assert session.scalar(select(func.count()).select_from(User)) == 3


def test_novamart_import_rejects_modified_csv_before_writing(auth_context, tmp_path: Path) -> None:
    copied_root = tmp_path / "novamart-v1"
    shutil.copytree(DATA_ROOT, copied_root)
    csv_path = copied_root / "datasets/generated/novamart-v1/orders.csv"
    csv_path.write_bytes(csv_path.read_bytes() + b"\n")

    session = session_for(auth_context)
    try:
        with pytest.raises(NovaMartLoadError, match="Checksum mismatch for orders.csv"):
            load_novamart_dataset(session, copied_root)
        session.rollback()
        assert session.scalar(select(func.count()).select_from(DatasetSource)) == 0
        assert session.scalar(select(func.count()).select_from(NovaMartStore)) == 0
    finally:
        session.close()
