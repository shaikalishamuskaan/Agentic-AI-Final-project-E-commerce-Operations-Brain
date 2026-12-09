"""Explicit record-origin filters shared by historical and simulated queries."""

from enum import StrEnum
from uuid import UUID

from sqlalchemy import and_, or_
from sqlalchemy.sql.elements import ColumnElement


class DataMode(StrEnum):
    HISTORICAL = "HISTORICAL"
    SIMULATED = "SIMULATED"
    COMBINED = "COMBINED"


def provenance_clause(
    model: type,
    mode: DataMode,
    simulation_run_id: UUID | None = None,
) -> ColumnElement[bool]:
    if mode is DataMode.HISTORICAL:
        return and_(model.record_origin == "HISTORICAL", model.simulation_run_id.is_(None))
    if simulation_run_id is None:
        raise ValueError(f"{mode.value} data mode requires a simulation_run_id")
    if mode is DataMode.SIMULATED:
        return and_(
            model.record_origin == "SIMULATED", model.simulation_run_id == simulation_run_id
        )
    return or_(
        and_(model.record_origin == "HISTORICAL", model.simulation_run_id.is_(None)),
        and_(model.record_origin == "SIMULATED", model.simulation_run_id == simulation_run_id),
    )
