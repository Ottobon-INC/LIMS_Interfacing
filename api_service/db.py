"""
Database connection management for the API service.
Uses aiosqlite for local SQLite database access.
"""

import os
import aiosqlite
import logging

logger = logging.getLogger(__name__)

DB_PATH = os.getenv("SQLITE_DB_PATH", "analyzer.db")

_db_conn: aiosqlite.Connection | None = None


async def get_db_pool() -> aiosqlite.Connection:
    """Return the aiosqlite connection. Raises if not initialized."""
    if _db_conn is None:
        raise RuntimeError("Database connection not initialized. Call init_db() first.")
    return _db_conn


async def init_db() -> aiosqlite.Connection:
    """Initialize the aiosqlite connection and create tables if they don't exist."""
    global _db_conn
    if _db_conn is None:
        _db_conn = await aiosqlite.connect(DB_PATH)
        # Enable foreign keys and use WAL mode for better concurrency
        await _db_conn.execute("PRAGMA foreign_keys = ON;")
        await _db_conn.execute("PRAGMA journal_mode = WAL;")
        # Return dictionaries instead of tuples
        _db_conn.row_factory = aiosqlite.Row

        # Create tables
        await _db_conn.executescript("""
            CREATE TABLE IF NOT EXISTS labs (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                location TEXT
            );

            CREATE TABLE IF NOT EXISTS analyzers (
                id TEXT PRIMARY KEY,
                lab_id TEXT REFERENCES labs(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                model TEXT NOT NULL,
                vendor TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                port INTEGER NOT NULL,
                connection_mode TEXT NOT NULL,
                protocol_type TEXT NOT NULL,
                status TEXT DEFAULT 'offline',
                last_seen_at DATETIME,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS raw_messages (
                id TEXT PRIMARY KEY,
                analyzer_id TEXT REFERENCES analyzers(id) ON DELETE CASCADE,
                message_type TEXT NOT NULL,
                content TEXT NOT NULL, -- Storing JSON as TEXT
                received_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS samples (
                id TEXT PRIMARY KEY,
                analyzer_id TEXT REFERENCES analyzers(id) ON DELETE CASCADE,
                raw_message_id TEXT REFERENCES raw_messages(id) ON DELETE SET NULL,
                sample_id TEXT NOT NULL,
                patient_id TEXT,
                order_id TEXT,
                sample_type TEXT,
                collected_at DATETIME,
                received_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS results (
                id TEXT PRIMARY KEY,
                sample_id TEXT REFERENCES samples(id) ON DELETE CASCADE,
                test_code TEXT NOT NULL,
                value REAL,
                unit TEXT,
                reference_range_low REAL,
                reference_range_high REAL,
                flag TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            -- Seed lab and analyzer matching config.yaml UUIDs
            INSERT OR IGNORE INTO labs (id, name, location) 
            VALUES ('00000000-0000-0000-0000-000000000001', 'Main Hematology Lab', 'Floor 2, Wing A');

            INSERT OR IGNORE INTO labs (id, name, location)
            VALUES ('lab-1234', 'Main Hematology Lab', 'Floor 2, Wing A');
            
            INSERT OR IGNORE INTO analyzers (id, lab_id, name, model, vendor, ip_address, port, connection_mode, protocol_type)
            VALUES ('00000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000001', 'Meril CelQuant Edge - Lab 1', 'CelQuant Edge', 'Meril', '192.168.0.16', 5800, 'client', 'astm');

            INSERT OR IGNORE INTO analyzers (id, lab_id, name, model, vendor, ip_address, port, connection_mode, protocol_type)
            VALUES ('celquant-1234', 'lab-1234', 'CelQuant Edge (Mock)', 'CelQuant Edge', 'Meril', '10.0.0.25', 5800, 'client', 'astm');
        """)
        await _db_conn.commit()
        logger.info(f"Initialized SQLite database at {DB_PATH}")

    return _db_conn


async def close_db() -> None:
    """Close the database connection."""
    global _db_conn
    if _db_conn:
        await _db_conn.close()
        _db_conn = None
