"""
Listener Service Entry Point
================================
Run this as a standalone process in production.
Loads analyzer configs from config.yaml and starts the TCP connection manager.

Usage:
    python -m analyzer_listener_service.main

Or with the API inline (development only):
    Set ENABLE_INLINE_LISTENER=true in .env and run the API only.
"""

import asyncio
import logging
import os
import yaml
from dotenv import load_dotenv

from api_service.db import init_db, close_db
from analyzer_listener_service.connection_manager import AnalyzerConnectionManager, AnalyzerConfig

load_dotenv()
logging.basicConfig(level=os.getenv("LISTENER_LOG_LEVEL", "INFO"), format="%(asctime)s [%(levelname)s] %(name)s — %(message)s")
logger = logging.getLogger(__name__)


async def main():
    logger.info("Analyzer Listener Service starting...")

    # Load config
    try:
        with open("config.yaml", "r") as f:
            cfg = yaml.safe_load(f)
    except FileNotFoundError:
        logger.error("config.yaml not found. Create it from the template in the repo root.")
        return

    analyzer_configs = [
        AnalyzerConfig(**a)
        for a in cfg.get("analyzers", [])
        if a.get("enabled", True)
    ]

    if not analyzer_configs:
        logger.warning("No enabled analyzers in config.yaml — nothing to connect to")
        return

    logger.info(f"Loaded {len(analyzer_configs)} analyzer(s) from config.yaml")

    # Connect to DB
    db_conn = await init_db()

    manager = AnalyzerConnectionManager(db_conn)
    await manager.start(analyzer_configs)

    logger.info("All analyzer connection tasks started. Running indefinitely...")
    try:
        # Keep running until cancelled
        await asyncio.Event().wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await manager.stop()
        await close_db()
        logger.info("Listener service stopped cleanly")


if __name__ == "__main__":
    asyncio.run(main())
