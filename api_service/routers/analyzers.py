"""
Analyzers Router — /analyzers endpoints
"""

import logging
from typing import List

import aiosqlite
from fastapi import APIRouter, Depends, HTTPException

from api_service.db import get_db_pool

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/analyzers", tags=["analyzers"])

_connection_manager = None

def set_connection_manager(manager):
    global _connection_manager
    _connection_manager = manager



@router.get("/")
async def list_analyzers(
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """List all configured analyzers with live connection status."""
    async with pool.execute(
        """
        SELECT id, lab_id, name, model, vendor, ip_address, port,
               connection_mode, protocol_type, status, last_seen_at
        FROM analyzers
        ORDER BY name ASC
        """
    ) as cursor:
        rows = await cursor.fetchall()

    result = [dict(row) for row in rows]

    # Overlay live in-memory status from connection manager (more accurate than DB)
    if _connection_manager:
        live_statuses = {s["analyzer_id"]: s["status"] for s in _connection_manager.list_statuses()}
        for analyzer in result:
            if analyzer["id"] in live_statuses:
                analyzer["status"] = live_statuses[analyzer["id"]]

    return result


@router.get("/{analyzer_id}/status")
async def get_analyzer_status(
    analyzer_id: str,
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """Get real-time status of a single analyzer."""
    async with pool.execute(
        "SELECT status, last_seen_at FROM analyzers WHERE id = ?", (analyzer_id,)
    ) as cursor:
        row = await cursor.fetchone()
    
    if not row:
        raise HTTPException(status_code=404, detail="Analyzer not found")

    result = dict(row)

    # Overlay live status
    if _connection_manager:
        live = _connection_manager.get_status(analyzer_id)
        if live:
            result["status"] = live["status"]

    return result


@router.post("/{analyzer_id}/reconnect")
async def force_reconnect(
    analyzer_id: str,
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """Force an analyzer to immediately drop and re-establish its TCP connection."""
    async with pool.execute("SELECT id FROM analyzers WHERE id = ?", (analyzer_id,)) as cursor:
        if not await cursor.fetchone():
            raise HTTPException(status_code=404, detail="Analyzer not found")

    logger.info(f"Forced reconnect requested for analyzer {analyzer_id}")

    if _connection_manager:
        success = await _connection_manager.force_reconnect(analyzer_id)
        if not success:
            raise HTTPException(status_code=404, detail="Analyzer not managed by connection manager")
        return {"status": "reconnecting"}

    # Fallback if no connection manager: just mark as offline so listener retries
    await pool.execute(
        "UPDATE analyzers SET status = 'offline' WHERE id = ?",
        (analyzer_id,),
    )
    await pool.commit()
    return {"status": "reconnect_queued"}

