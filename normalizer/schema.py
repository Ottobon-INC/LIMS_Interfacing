"""
Canonical Schema — Pydantic Models
=====================================
These models are the normalized internal representation of analyzer data.
All adapters produce ParsedMessage objects (from base_adapter.py).
The Normalizer maps ParsedMessage → NormalizedSample + NormalizedResult for
persistence and API responses.

These models are used:
  1. By the normalizer when persisting to Supabase
  2. By FastAPI response schemas (what the API returns to clients)
  3. By the frontend to understand the data shape

Separation of concerns:
  - adapters/base_adapter.py: ParsedMessage/ParsedResult — internal adapter output
  - normalizer/schema.py:     NormalizedSample/NormalizedResult — DB + API output
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ------------------------------------------------------------------
# Request models (for API input — registration, filtering)
# ------------------------------------------------------------------

class AnalyzerCreate(BaseModel):
    name: str
    model: str
    vendor: str
    ip_address: str
    port: int
    connection_mode: str = Field(default="client", pattern="^(client|server)$")
    protocol_type: str = Field(default="raw", pattern="^(astm|hl7|raw)$")
    baud_rate: Optional[int] = None
    lab_id: str


class AnalyzerResponse(BaseModel):
    id: str
    name: str
    model: str
    vendor: str
    ip_address: str
    port: int
    connection_mode: str
    protocol_type: str
    baud_rate: Optional[int]
    status: str
    lab_id: str
    created_at: datetime

    class Config:
        from_attributes = True


# ------------------------------------------------------------------
# Normalized result models (returned by API and persisted to DB)
# ------------------------------------------------------------------

class NormalizedResult(BaseModel):
    """
    A single analyte measurement result.
    Maps 1:1 to a row in the `results` table.
    """
    id: Optional[str] = None
    sample_id: Optional[str] = None
    test_code: str                        # e.g. WBC, RBC, HGB, HCT, PLT
    value: Optional[float] = None
    unit: Optional[str] = None
    reference_range_low: Optional[float] = None
    reference_range_high: Optional[float] = None
    flag: Optional[str] = None            # H / L / HH / LL / A / None
    created_at: Optional[datetime] = None

    @property
    def is_flagged(self) -> bool:
        return self.flag is not None and self.flag != ""

    @property
    def flag_severity(self) -> str:
        """Returns 'critical', 'abnormal', or 'normal' for UI rendering."""
        if self.flag in ("HH", "LL"):
            return "critical"
        if self.flag in ("H", "L", "A"):
            return "abnormal"
        return "normal"

    class Config:
        from_attributes = True


class NormalizedSample(BaseModel):
    """
    A patient sample with all its results.
    Maps to one `samples` row + N `results` rows.
    """
    id: Optional[str] = None
    analyzer_id: str
    sample_id: str                        # analyzer's own sample ID (barcode / rack position)
    patient_id: Optional[str] = None
    order_id: Optional[str] = None
    sample_type: Optional[str] = None
    collected_at: Optional[datetime] = None
    received_at: Optional[datetime] = None
    raw_message_id: Optional[str] = None
    results: list[NormalizedResult] = Field(default_factory=list)

    class Config:
        from_attributes = True


# ------------------------------------------------------------------
# Raw message models (API output for debugging)
# ------------------------------------------------------------------

class RawMessageResponse(BaseModel):
    id: str
    analyzer_id: str
    raw_payload_hex: str                  # bytes serialized as hex string for JSON transport
    raw_payload_ascii: str                # best-effort ASCII decode for readability
    direction: str
    received_at: datetime
    parsed: bool
    parse_error: Optional[str] = None

    class Config:
        from_attributes = True


# ------------------------------------------------------------------
# Sample list filter parameters
# ------------------------------------------------------------------

class SampleFilter(BaseModel):
    analyzer_id: Optional[str] = None
    patient_id: Optional[str] = None
    from_date: Optional[datetime] = None
    to_date: Optional[datetime] = None
    limit: int = Field(default=50, ge=1, le=500)
    offset: int = Field(default=0, ge=0)
