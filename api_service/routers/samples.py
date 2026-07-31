"""
Samples Router — /samples endpoints
"""

import logging
from typing import Optional
from datetime import datetime

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException, Query

from api_service.db import get_db_pool
from normalizer.schema import NormalizedSample, NormalizedResult

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/samples", tags=["samples"])


# ------------------------------------------------------------------
# GET /samples — List samples with filters
# ------------------------------------------------------------------

@router.get("/")
async def list_samples(
    analyzer_id: Optional[str] = Query(None, description="Filter by analyzer UUID"),
    patient_id:  Optional[str] = Query(None, description="Filter by patient ID"),
    from_date:   Optional[datetime] = Query(None, description="Start of date range (ISO 8601)"),
    to_date:     Optional[datetime] = Query(None, description="End of date range (ISO 8601)"),
    limit:       int = Query(50, ge=1, le=500),
    offset:      int = Query(0, ge=0),
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """
    List samples with optional filters.
    Results are ordered by received_at descending (most recent first).
    """
    conditions = []
    params: list = []

    if analyzer_id:
        conditions.append("analyzer_id = ?")
        params.append(analyzer_id)
    if patient_id:
        conditions.append("patient_id = ?")
        params.append(patient_id)
    if from_date:
        conditions.append("received_at >= ?")
        # SQLite dates are stored as ISO strings
        params.append(from_date.isoformat())
    if to_date:
        conditions.append("received_at <= ?")
        params.append(to_date.isoformat())

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    query = f"""
        SELECT id, analyzer_id, sample_id, patient_id, order_id,
               sample_type, collected_at, received_at, raw_message_id
        FROM samples
        {where}
        ORDER BY received_at DESC
        LIMIT ? OFFSET ?
    """
    params.extend([limit, offset])

    async with pool.execute(query, params) as cursor:
        rows = await cursor.fetchall()

    return [NormalizedSample(**dict(row), results=[]) for row in rows]


# ------------------------------------------------------------------
# GET /samples/{id}/results — Full results for a sample
# ------------------------------------------------------------------

@router.get("/{sample_id}/results")
async def get_sample_results(
    sample_id: str,
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """
    Return a sample with all its analyte results.
    Includes flag, reference ranges, and units for each result.
    """
    async with pool.execute(
        """
        SELECT id, analyzer_id, sample_id, patient_id, order_id,
               sample_type, collected_at, received_at, raw_message_id
        FROM samples
        WHERE id = ?
        """,
        (sample_id,)
    ) as cursor:
        sample_row = await cursor.fetchone()
        
    if not sample_row:
        raise HTTPException(status_code=404, detail="Sample not found")

    async with pool.execute(
        """
        SELECT id, sample_id, test_code, value, unit,
               reference_range_low, reference_range_high, flag, created_at
        FROM results
        WHERE sample_id = ?
        ORDER BY created_at ASC
        """,
        (sample_id,)
    ) as cursor:
        result_rows = await cursor.fetchall()

    results = [NormalizedResult(**dict(r)) for r in result_rows]
    sample = NormalizedSample(**dict(sample_row), results=results)
    return sample
