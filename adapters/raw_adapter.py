"""
Raw Frame Capture / Passthrough Adapter
=========================================
Use this adapter for:
  1. Any analyzer with an UNKNOWN or UNCONFIRMED protocol (start here on-site)
  2. Protocol debugging / reverse engineering
  3. Compliance logging independent of parsing

Behavior:
  - Logs ALL received bytes to:
      a) The raw_messages DB table (via normalizer — done by connection manager)
      b) A binary capture file on disk: raw_captures/<analyzer_id>_<timestamp>.bin
  - Returns zero ParsedMessage objects (never attempts parsing)
  - Sends no ACK (returns empty bytes) — override if the device needs an ACK to continue

On-site workflow:
  1. Deploy with protocol_type = 'raw' for the new analyzer
  2. Let the device transmit for a few cycles
  3. Download the capture: GET /raw-messages/{analyzer_id}
  4. Also retrieve the .bin file from the server
  5. Open in a hex editor / Wireshark / protocol analyzer
  6. Identify framing: look for 0x05 (ENQ), 0x02/0x03 (STX/ETX), 0x0B/0x1C (MLLP)
  7. Update protocol_type in config.yaml to 'astm' or 'hl7'
  8. Redeploy — no code changes required
"""

import asyncio
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from adapters.base_adapter import BaseAdapter, ParsedMessage

logger = logging.getLogger(__name__)

# Default capture directory — override via RAW_CAPTURE_DIR env var
DEFAULT_CAPTURE_DIR = Path(os.getenv("RAW_CAPTURE_DIR", "./raw_captures"))


class RawAdapter(BaseAdapter):
    """
    Passthrough raw frame capture adapter.

    Every byte received is logged. Nothing is parsed. Nothing is sent back
    (configurable via send_ack flag if the device requires an echo to keep sending).
    """

    def __init__(self, analyzer_id: str, send_ack: bool = False):
        super().__init__(analyzer_id)
        self._send_ack = send_ack
        self._capture_path = self._open_capture_file()
        self._byte_count = 0

    def get_protocol_name(self) -> str:
        return "Raw Capture (protocol unconfirmed)"

    def get_ack(self) -> bytes:
        """
        By default, return no ACK (empty bytes).
        Set send_ack=True in constructor if the device needs a response to continue transmitting.
        """
        return b"\x06" if self._send_ack else b""

    def reset(self) -> None:
        """Close current capture file and open a new one for the next session."""
        self._capture_path = self._open_capture_file()
        self._byte_count = 0

    async def parse(self, raw_frame: bytes) -> list[ParsedMessage]:
        """
        Log raw bytes to disk capture file.
        The connection manager is responsible for persisting to raw_messages DB table.
        Returns empty list — no parsing performed.
        """
        if not raw_frame:
            return []

        # Write to disk capture file
        await self._write_capture(raw_frame)

        self._byte_count += len(raw_frame)

        logger.info(
            "Raw frame captured",
            extra={
                "analyzer_id": self.analyzer_id,
                "byte_count": len(raw_frame),
                "total_bytes_this_session": self._byte_count,
                "hex_preview": raw_frame[:64].hex(),  # first 64 bytes in hex
                "ascii_preview": raw_frame[:64].decode("ascii", errors="replace"),
                "capture_file": str(self._capture_path),
            },
        )

        return []  # Intentional — no parsing in raw mode

    # ------------------------------------------------------------------
    # Capture file management
    # ------------------------------------------------------------------

    def _open_capture_file(self) -> Path:
        """Create a timestamped binary capture file for this session."""
        DEFAULT_CAPTURE_DIR.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        filename = f"{self.analyzer_id}_{timestamp}.bin"
        path = DEFAULT_CAPTURE_DIR / filename
        logger.info(
            "Raw capture file opened",
            extra={"analyzer_id": self.analyzer_id, "path": str(path)},
        )
        return path

    async def _write_capture(self, data: bytes) -> None:
        """Append raw bytes to the capture file (async-safe via asyncio executor)."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._sync_write, data)

    def _sync_write(self, data: bytes) -> None:
        """Synchronous file write (runs in thread pool)."""
        try:
            with open(self._capture_path, "ab") as f:
                # Write a timestamped record per frame for easier analysis
                ts = datetime.now(timezone.utc).isoformat().encode()
                f.write(b"=== " + ts + b" ===\n")
                f.write(data)
                f.write(b"\n")
        except OSError as e:
            logger.error(
                "Raw capture file write error",
                extra={"analyzer_id": self.analyzer_id, "error": str(e)},
            )
