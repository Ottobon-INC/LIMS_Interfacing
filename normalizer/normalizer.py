"""
Normalizer Service — Writes parser outputs to the database.
Handles raw message persistence (for compliance) and structured sample/result writes.
Uses aiosqlite for SQLite access.
"""

import json
import logging
import uuid
from datetime import datetime

import aiosqlite
from pydantic import ValidationError

from normalizer.schema import NormalizedSample

logger = logging.getLogger(__name__)


class Normalizer:
    def __init__(self, db_pool: aiosqlite.Connection):
        """
        :param db_pool: An aiosqlite connection
        """
        self.pool = db_pool

    async def persist_raw_message(self, analyzer_id: str, message_type: str, raw_content: str | dict) -> str:
        """
        Persists a raw protocol message (ASTM frame, HL7 message, etc.) to the database
        BEFORE parsing happens. This ensures an audit trail exists even if parsing fails.
        """
        content_str = json.dumps(raw_content) if isinstance(raw_content, dict) else str(raw_content)
        msg_id = str(uuid.uuid4())
        
        try:
            await self.pool.execute(
                """
                INSERT INTO raw_messages (id, analyzer_id, message_type, content)
                VALUES (?, ?, ?, ?)
                """,
                (msg_id, analyzer_id, message_type, content_str)
            )
            await self.pool.commit()
            return msg_id
        except Exception as e:
            logger.error(f"Failed to persist raw message for analyzer {analyzer_id}: {e}", exc_info=True)
            raise

    async def persist_sample(self, sample: NormalizedSample, raw_message_id: str | None = None) -> str:
        """
        Persists a normalized sample and all its results in a single transaction.
        Handles upserts based on `sample_id` and `analyzer_id` if the LIS allows updates.
        """
        sample_id = str(uuid.uuid4())
        
        try:
            # Validate schema
            NormalizedSample.model_validate(sample)
        except ValidationError as e:
            logger.error(f"Validation failed for sample {sample.sample_id}: {e}")
            raise

        try:
            async with self.pool.cursor() as cursor:
                # 1. Upsert the sample record (SQLite UPSERT syntax)
                await cursor.execute(
                    """
                    INSERT INTO samples (
                        id, analyzer_id, raw_message_id, sample_id,
                        patient_id, order_id, sample_type, collected_at, received_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        patient_id = excluded.patient_id,
                        order_id = excluded.order_id,
                        sample_type = excluded.sample_type,
                        collected_at = excluded.collected_at,
                        received_at = excluded.received_at
                    """,
                    (
                        sample_id,
                        sample.analyzer_id,
                        raw_message_id,
                        sample.sample_id,
                        sample.patient_id,
                        sample.order_id,
                        sample.sample_type,
                        sample.collected_at.isoformat() if sample.collected_at else None,
                        sample.received_at.isoformat() if sample.received_at else datetime.now().isoformat(),
                    )
                )

                # 2. Insert all associated results
                if sample.results:
                    result_records = [
                        (
                            str(uuid.uuid4()),
                            sample_id,
                            r.test_code,
                            r.value,
                            r.unit,
                            r.reference_range_low,
                            r.reference_range_high,
                            r.flag
                        )
                        for r in sample.results
                    ]

                    await cursor.executemany(
                        """
                        INSERT INTO results (
                            id, sample_id, test_code, value, unit,
                            reference_range_low, reference_range_high, flag
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        result_records
                    )
                
            await self.pool.commit()
            logger.info(f"Persisted sample {sample.sample_id} with {len(sample.results)} results")
            return sample_id

        except Exception as e:
            await self.pool.rollback()
            logger.error(f"Failed to persist sample {sample.sample_id}: {e}", exc_info=True)
            raise
