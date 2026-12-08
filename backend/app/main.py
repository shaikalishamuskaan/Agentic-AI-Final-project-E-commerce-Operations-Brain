"""Minimal FastAPI application used to verify the development scaffold."""

from fastapi import FastAPI
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str


app = FastAPI(
    title="AI E-commerce Operations Brain API",
    version="0.1.0",
)


@app.get("/health", response_model=HealthResponse, tags=["health"])
def health_check() -> HealthResponse:
    """Report that the API process is responding."""
    return HealthResponse(status="ok")
