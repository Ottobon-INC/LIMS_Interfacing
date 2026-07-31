"""
Analyzer Connection Manager
==============================
Core of the listener service. Manages async TCP connections to all configured
analyzers concurrently using asyncio.

Connection modes (per analyzer config):
  'client' — middleware opens connection TO the analyzer (asyncio.open_connection)
             Used when the analyzer holds a static IP + listens on a fixed port.
             Most likely for Meril CelQuant Edge (static IP 10.0.0.25, port 5800).

  'server' — middleware listens; the analyzer connects IN to middleware
             (asyncio.start_server on a local port)
             Less common — some analyzers dial out on connection trigger.

Per-analyzer lifecycle:
  1. Load config from DB (or config.yaml on startup)
  2. Instantiate adapter via AdapterDispatcher
  3. Open TCP connection (client or server mode)
  4. Start reader loop: read chunk → log to raw_messages → dispatch to adapter → normalize → persist
  5. On disconnect/error: exponential backoff → reconnect (independent per analyzer)
  6. On reconnect: reset adapter state, update analyzer status in DB

This module is the ONLY place that interacts with raw sockets.
All protocol logic is delegated to adapters.
"""

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import aiosqlite

from analyzer_listener_service.dispatcher import AdapterDispatcher
from analyzer_listener_service.reconnect import ReconnectManager
from normalizer.normalizer import Normalizer
from normalizer.schema import NormalizedSample, NormalizedResult

logger = logging.getLogger(__name__)

# Max bytes to read per socket.recv call
READ_CHUNK_SIZE = 4096

# Timeout for socket reads — if no data for this many seconds, check connection health
READ_TIMEOUT_SECONDS = 30.0


@dataclass
class AnalyzerConfig:
    """Runtime config for a single analyzer, loaded from DB or config.yaml."""
    id: str
    name: str
    model: str
    vendor: str
    ip_address: str
    port: int
    connection_mode: str        # 'client' | 'server'
    protocol_type: str          # 'astm' | 'hl7' | 'raw'
    baud_rate: Optional[int] = None
    lab_id: str = "lab-1234"
    enabled: bool = True


@dataclass
class AnalyzerConnection:
    """Live connection state for a single analyzer."""
    config: AnalyzerConfig
    task: Optional[asyncio.Task] = None
    status: str = "offline"    # 'online' | 'offline' | 'error'
    connected_at: Optional[datetime] = None
    reader: Optional[asyncio.StreamReader] = None
    writer: Optional[asyncio.StreamWriter] = None
    reconnect_manager: ReconnectManager = field(init=False)
    dispatcher: AdapterDispatcher = field(init=False)

    def __post_init__(self):
        self.reconnect_manager = ReconnectManager(
            analyzer_id=self.config.id,
            analyzer_name=self.config.name,
        )
        self.dispatcher = AdapterDispatcher()


class AnalyzerConnectionManager:
    """
    Manages all active analyzer TCP connections.

    Usage (from FastAPI lifespan or standalone service entry point):
        db_conn = await init_db()
        manager = AnalyzerConnectionManager(db_conn)
        await manager.start(analyzer_configs)
        # runs indefinitely until cancelled
    """

    def __init__(self, db_conn: aiosqlite.Connection):
        self._db_conn = db_conn
        self._normalizer = Normalizer(db_conn)
        self._connections: dict[str, AnalyzerConnection] = {}
        self._server_instances: dict[str, asyncio.AbstractServer] = {}

    # ------------------------------------------------------------------
    # Startup / Shutdown
    # ------------------------------------------------------------------

    async def start(self, analyzer_configs: list[AnalyzerConfig]) -> None:
        """
        Start connection tasks for all enabled analyzers.
        This coroutine returns immediately — tasks run in the background.
        """
        for config in analyzer_configs:
            if config.enabled:
                await self.connect_analyzer(config)

    async def stop(self) -> None:
        """Cancel all connection tasks and close server instances."""
        for conn in self._connections.values():
            if conn.task and not conn.task.done():
                conn.task.cancel()
        for server in self._server_instances.values():
            server.close()
            await server.wait_closed()
        self._connections.clear()
        self._server_instances.clear()
        logger.info("AnalyzerConnectionManager stopped all connections")

    # ------------------------------------------------------------------
    # Analyzer connect / disconnect
    # ------------------------------------------------------------------

    async def connect_analyzer(self, config: AnalyzerConfig) -> None:
        """Start the connection loop task for a single analyzer."""
        if config.id in self._connections:
            existing = self._connections[config.id]
            if existing.task and not existing.task.done():
                logger.warning(
                    "Analyzer already connected — skipping duplicate connect",
                    extra={"analyzer_id": config.id},
                )
                return

        conn = AnalyzerConnection(config=config)
        self._connections[config.id] = conn

        if config.connection_mode == "client":
            conn.task = asyncio.create_task(
                self._client_connection_loop(conn),
                name=f"analyzer_{config.id}_client",
            )
        elif config.connection_mode == "server":
            conn.task = asyncio.create_task(
                self._server_connection_loop(conn),
                name=f"analyzer_{config.id}_server",
            )
        else:
            logger.error(
                "Unknown connection_mode — defaulting to 'client'",
                extra={"analyzer_id": config.id, "mode": config.connection_mode},
            )
            conn.task = asyncio.create_task(
                self._client_connection_loop(conn),
                name=f"analyzer_{config.id}_client_fallback",
            )

    async def force_reconnect(self, analyzer_id: str) -> bool:
        """
        Cancel existing task and restart connection loop for the given analyzer.
        Called by POST /analyzers/{id}/reconnect endpoint.
        Returns True if analyzer found, False otherwise.
        """
        conn = self._connections.get(analyzer_id)
        if not conn:
            return False

        if conn.task and not conn.task.done():
            conn.task.cancel()
            try:
                await conn.task
            except asyncio.CancelledError:
                pass

        conn.reconnect_manager.reset()
        await self.connect_analyzer(conn.config)
        logger.info(
            "Force reconnect triggered",
            extra={"analyzer_id": analyzer_id},
        )
        return True

    def get_status(self, analyzer_id: str) -> Optional[dict]:
        """Return connection status dict for a given analyzer."""
        conn = self._connections.get(analyzer_id)
        if not conn:
            return None
        return {
            "analyzer_id": analyzer_id,
            "status": conn.status,
            "connected_at": conn.connected_at.isoformat() if conn.connected_at else None,
            "reconnect_attempt": conn.reconnect_manager.attempt,
            "next_retry_in": round(conn.reconnect_manager.current_delay, 1),
        }

    def list_statuses(self) -> list[dict]:
        """Return status dicts for all managed analyzers."""
        return [self.get_status(aid) for aid in self._connections]

    # ------------------------------------------------------------------
    # Client mode: middleware → analyzer
    # ------------------------------------------------------------------

    async def _client_connection_loop(self, conn: AnalyzerConnection) -> None:
        """
        Connection loop for 'client' mode.
        Connects TO the analyzer at its static IP:port.
        Retries on failure with exponential backoff.
        """
        config = conn.config
        logger.info(
            "Starting client connection loop",
            extra={
                "analyzer_id": config.id,
                "target": f"{config.ip_address}:{config.port}",
                "protocol": config.protocol_type,
            },
        )

        while True:
            try:
                reader, writer = await asyncio.open_connection(config.ip_address, config.port)
                conn.reader = reader
                conn.writer = writer
                conn.connected_at = datetime.now(timezone.utc)
                await self._update_analyzer_status(config.id, "online")
                conn.status = "online"
                conn.reconnect_manager.reset()

                logger.info(
                    "Analyzer connected (client mode)",
                    extra={
                        "analyzer_id": config.id,
                        "analyzer_name": config.name,
                        "target": f"{config.ip_address}:{config.port}",
                        "protocol": config.protocol_type,
                    },
                )

                await self._read_loop(conn)

            except asyncio.CancelledError:
                logger.info(
                    "Connection task cancelled",
                    extra={"analyzer_id": config.id},
                )
                await self._update_analyzer_status(config.id, "offline")
                conn.status = "offline"
                break

            except (ConnectionRefusedError, OSError, TimeoutError) as exc:
                conn.status = "error"
                await self._update_analyzer_status(config.id, "error")
                logger.warning(
                    "Analyzer connection failed",
                    extra={
                        "analyzer_id": config.id,
                        "error": str(exc),
                        "target": f"{config.ip_address}:{config.port}",
                    },
                )
                await conn.reconnect_manager.wait()

            except Exception as exc:
                conn.status = "error"
                await self._update_analyzer_status(config.id, "error")
                logger.exception(
                    "Unexpected error in analyzer connection loop",
                    extra={"analyzer_id": config.id, "error": str(exc)},
                )
                await conn.reconnect_manager.wait()

            finally:
                if conn.writer:
                    try:
                        conn.writer.close()
                        await conn.writer.wait_closed()
                    except Exception:
                        pass
                    conn.writer = None
                    conn.reader = None
                conn.dispatcher.reset(config.id)

    # ------------------------------------------------------------------
    # Server mode: analyzer → middleware
    # ------------------------------------------------------------------

    async def _server_connection_loop(self, conn: AnalyzerConnection) -> None:
        """
        Connection loop for 'server' mode.
        Listens on a local port for the analyzer to connect in.
        """
        config = conn.config
        logger.info(
            "Starting server listener",
            extra={
                "analyzer_id": config.id,
                "listen_port": config.port,
                "protocol": config.protocol_type,
            },
        )

        async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            peer = writer.get_extra_info("peername")
            logger.info(
                "Analyzer connected (server mode — inbound)",
                extra={"analyzer_id": config.id, "peer": str(peer)},
            )
            conn.reader = reader
            conn.writer = writer
            conn.connected_at = datetime.now(timezone.utc)
            conn.status = "online"
            await self._update_analyzer_status(config.id, "online")
            conn.reconnect_manager.reset()

            try:
                await self._read_loop(conn)
            finally:
                conn.status = "offline"
                await self._update_analyzer_status(config.id, "offline")
                writer.close()

        try:
            server = await asyncio.start_server(
                handle_client,
                host="0.0.0.0",
                port=config.port,
            )
            self._server_instances[config.id] = server
            async with server:
                await server.serve_forever()
        except asyncio.CancelledError:
            logger.info(
                "Server listener cancelled",
                extra={"analyzer_id": config.id},
            )
        except Exception as exc:
            logger.exception(
                "Server listener error",
                extra={"analyzer_id": config.id, "error": str(exc)},
            )

    # ------------------------------------------------------------------
    # Read loop (shared by client + server mode)
    # ------------------------------------------------------------------

    async def _read_loop(self, conn: AnalyzerConnection) -> None:
        """
        Core receive loop. Reads chunks from the socket, logs to DB, dispatches to adapter.
        Runs until the connection is closed or an error occurs.
        """
        config = conn.config
        adapter = conn.dispatcher.get_or_create(config.id, config.protocol_type)

        while True:
            try:
                raw_chunk = await asyncio.wait_for(
                    conn.reader.read(READ_CHUNK_SIZE),
                    timeout=READ_TIMEOUT_SECONDS,
                )
            except asyncio.TimeoutError:
                # No data for READ_TIMEOUT_SECONDS — connection may be stale
                # Send a keepalive or just continue (analyzer may be idle between samples)
                logger.debug(
                    "Read timeout — connection idle",
                    extra={"analyzer_id": config.id},
                )
                continue

            # Empty read = connection closed by remote
            if not raw_chunk:
                logger.info(
                    "Analyzer connection closed (EOF)",
                    extra={"analyzer_id": config.id},
                )
                break

            # 1. Persist raw bytes to DB BEFORE parsing (compliance/audit requirement)
            # The Normalizer expects string for sqlite, so convert it if it's bytes
            # Actually, raw_chunk is bytes. Let's decode it for SQLite or store as hex
            try:
                raw_str = raw_chunk.decode('utf-8', errors='replace')
            except:
                raw_str = raw_chunk.hex()
                
            raw_message_id = await self._normalizer.persist_raw_message(
                analyzer_id=config.id,
                message_type="inbound",
                raw_content=raw_str,
            )

            # 2. Dispatch to adapter for parsing
            try:
                messages = await adapter.parse(raw_chunk)
            except Exception as exc:
                logger.error(
                    "Adapter parse error",
                    extra={
                        "analyzer_id": config.id,
                        "protocol": config.protocol_type,
                        "error": str(exc),
                        "raw_hex": raw_chunk[:64].hex(),
                    },
                )
                messages = []

            # 3. Send ACK back to analyzer (protocol-specific)
            ack = adapter.get_ack()
            if ack and conn.writer:
                try:
                    conn.writer.write(ack)
                    await conn.writer.drain()
                    # Log outbound ACK to raw_messages
                    await self._normalizer.persist_raw_message(
                        analyzer_id=config.id,
                        message_type="outbound",
                        raw_content=ack.decode('utf-8', errors='replace'),
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to send ACK",
                        extra={"analyzer_id": config.id, "error": str(exc)},
                    )

            # 4. Convert ParsedMessage → NormalizedSample and persist
            for message in messages:
                try:
                    normalized = NormalizedSample(
                        analyzer_id=config.id,
                        sample_id=message.sample_id,
                        patient_id=message.patient_id,
                        order_id=message.order_id,
                        sample_type=message.sample_type,
                        collected_at=message.collected_at,
                        received_at=datetime.now(timezone.utc),
                        raw_message_id=raw_message_id,
                        results=[
                            NormalizedResult(
                                test_code=r.test_code,
                                value=r.value,
                                unit=r.unit,
                                reference_range_low=r.reference_range_low,
                                reference_range_high=r.reference_range_high,
                                flag=r.flag,
                            )
                            for r in (message.results or [])
                        ],
                    )
                    await self._normalizer.persist_sample(normalized, raw_message_id)
                    logger.info(
                        "Sample persisted",
                        extra={"analyzer_id": config.id, "sample_id": message.sample_id},
                    )
                except Exception as exc:
                    logger.error(
                        "Failed to persist parsed message",
                        extra={
                            "analyzer_id": config.id,
                            "error": str(exc),
                        },
                    )

    # ------------------------------------------------------------------
    # DB helpers
    # ------------------------------------------------------------------

    async def _update_analyzer_status(self, analyzer_id: str, status: str) -> None:
        """Update the analyzer's status column in the DB."""
        try:
            await self._db_conn.execute(
                "UPDATE analyzers SET status = ? WHERE id = ?",
                (status, analyzer_id),
            )
            await self._db_conn.commit()
        except Exception as exc:
            logger.warning(
                "Failed to update analyzer status in DB",
                extra={"analyzer_id": analyzer_id, "status": status, "error": str(exc)},
            )
