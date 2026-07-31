"""
Raw Messages Router — /raw-messages endpoints
"""

import logging
from typing import List

import aiosqlite
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from api_service.db import get_db_pool

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/raw-messages", tags=["raw_messages"])


class RawMessageResponse(BaseModel):
    id: str
    analyzer_id: str
    message_type: str
    content: str
    received_at: str


@router.get("/{analyzer_id}")
async def list_raw_messages(
    analyzer_id: str,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    pool: aiosqlite.Connection = Depends(get_db_pool),
):
    """
    Get raw protocol frames received from an analyzer.
    Useful for debugging protocol issues on-site.
    """
    async with pool.execute(
        """
        SELECT id, analyzer_id, message_type, content, received_at
        FROM raw_messages
        WHERE analyzer_id = ?
        ORDER BY received_at DESC
        LIMIT ? OFFSET ?
        """,
        (analyzer_id, limit, offset),
    ) as cursor:
        rows = await cursor.fetchall()
        
    return [dict(row) for row in rows]
