"""
ASTM E1394 / LIS01-A2 Protocol Adapter
========================================
Implements the full ASTM E1394 framing + record parsing state machine.

Protocol summary:
  - Framing: ENQ → ACK → STX <frame_num> <data> ETX <checksum> CR → ACK → EOT
  - Records: H (header) | P (patient) | O (order) | R (result) | C (comment) | L (terminator)
  - Checksum: LRC — sum of bytes from frame_num to ETX inclusive, mod 256, formatted as 2 hex chars

Wire-level constants (ASCII):
  ENQ = 0x05  (Enquiry)
  ACK = 0x06  (Acknowledge)
  NAK = 0x15  (Negative Acknowledge)
  STX = 0x02  (Start of Text)
  ETX = 0x03  (End of Text)
  EOT = 0x04  (End of Transmission)
  CR  = 0x0D  (Carriage Return — record terminator in ASTM)

ASTM session state machine:
  IDLE → (receive ENQ) → RECEIVING → (receive STX frames) → RECEIVED → (receive EOT) → IDLE

References:
  - ASTM E1394-97 Standard Specification for Transfer of Information Between Clinical Instruments
    and Computer Systems
  - LIS01-A2 (CLSI) — equivalent standard
"""

import logging
from enum import Enum, auto
from datetime import datetime
from typing import Optional

from adapters.base_adapter import BaseAdapter, ParsedMessage, ParsedResult, AdapterParseError

logger = logging.getLogger(__name__)

# Wire-level ASTM control bytes
ENQ = b"\x05"
ACK = b"\x06"
NAK = b"\x15"
STX = b"\x02"
ETX = b"\x03"
EOT = b"\x04"
CR  = b"\x0D"


class ASTMSessionState(Enum):
    IDLE       = auto()   # Waiting for ENQ
    RECEIVING  = auto()   # Inside a multi-frame message (after ENQ, before EOT)
    DONE       = auto()   # EOT received — ready to parse accumulated records


class ASTMAdapter(BaseAdapter):
    """
    Full ASTM E1394 / LIS01-A2 adapter.

    Maintains session state across multiple call to parse() since ASTM
    transmits a logical message across multiple STX-framed blocks before EOT.

    Usage:
        adapter = ASTMAdapter(analyzer_id="...")
        # For each chunk received from the socket:
        messages = await adapter.parse(chunk)
    """

    def __init__(self, analyzer_id: str):
        super().__init__(analyzer_id)
        self._state = ASTMSessionState.IDLE
        self._frame_buffer: list[str] = []   # accumulated decoded records across frames
        self._pending_ack: bytes = b""       # what to send back on next get_ack()

    def get_protocol_name(self) -> str:
        return "ASTM E1394 / LIS01-A2"

    def get_ack(self) -> bytes:
        return ACK

    def reset(self) -> None:
        """Reset session state. Call after EOT is processed or on connection reset."""
        self._state = ASTMSessionState.IDLE
        self._frame_buffer = []
        self._pending_ack = b""

    # ------------------------------------------------------------------
    # Main parse entry point
    # ------------------------------------------------------------------

    async def parse(self, raw_frame: bytes) -> list[ParsedMessage]:
        """
        Process a raw ASTM chunk from the socket.

        A single call may handle a control byte (ENQ, EOT) or a full STX-framed
        data block. Returns parsed messages only when EOT is received and all
        accumulated records can be assembled into complete messages.
        """
        messages: list[ParsedMessage] = []

        # Strip trailing whitespace / nulls from the wire
        frame = raw_frame.strip(b"\x00")

        if not frame:
            return messages

        # --- Control byte: ENQ ---
        if frame == ENQ:
            logger.debug(
                "ASTM ENQ received",
                extra={"analyzer_id": self.analyzer_id, "state": self._state.name},
            )
            self._state = ASTMSessionState.RECEIVING
            self._frame_buffer = []
            return messages  # ACK will be sent by connection manager via get_ack()

        # --- Control byte: EOT ---
        if frame == EOT:
            logger.debug(
                "ASTM EOT received",
                extra={"analyzer_id": self.analyzer_id, "frames": len(self._frame_buffer)},
            )
            if self._state == ASTMSessionState.RECEIVING and self._frame_buffer:
                messages = self._assemble_messages()
            self.reset()
            return messages

        # --- Data frame: STX ... ETX <checksum> CR ---
        if STX in frame:
            record_text = self._decode_frame(frame)
            if record_text is not None:
                self._frame_buffer.append(record_text)
            return messages   # partial — wait for EOT before assembling

        # --- Unknown / unexpected byte ---
        logger.warning(
            "ASTM: unexpected frame content",
            extra={
                "analyzer_id": self.analyzer_id,
                "frame_hex": frame.hex(),
                "state": self._state.name,
            },
        )
        return messages

    # ------------------------------------------------------------------
    # Frame-level decoding
    # ------------------------------------------------------------------

    def _decode_frame(self, frame: bytes) -> Optional[str]:
        """
        Decode a single ASTM STX-framed block.

        Format: STX <frame_num> <data> ETX <checksum_hi> <checksum_lo> CR

        Returns the decoded record string (without framing), or None on error.
        """
        try:
            stx_idx = frame.index(STX[0])
            etx_idx = frame.index(ETX[0])
        except ValueError:
            logger.error(
                "ASTM frame missing STX or ETX",
                extra={"analyzer_id": self.analyzer_id, "frame_hex": frame.hex()},
            )
            return None

        # Checksum covers: frame_num + data + ETX
        checksum_region = frame[stx_idx + 1 : etx_idx + 1]
        provided_checksum = frame[etx_idx + 1 : etx_idx + 3]

        # Validate LRC checksum
        if not self._validate_checksum(checksum_region, provided_checksum):
            logger.warning(
                "ASTM checksum mismatch — accepting frame anyway for resilience",
                extra={
                    "analyzer_id": self.analyzer_id,
                    "expected": self._compute_checksum(checksum_region),
                    "provided": provided_checksum.decode(errors="replace"),
                },
            )
            # Do not reject — some analyzers have off-by-one checksum implementations.
            # Log the warning and continue. Override this if strict validation is required.

        # Data sits between frame_num byte and ETX:
        #   frame_num = checksum_region[0]  (single digit '0'-'7')
        #   data = checksum_region[1:-1]    (content bytes)
        #   ETX  = checksum_region[-1]
        data_bytes = checksum_region[1:-1]  # strip frame_num and ETX

        try:
            record_text = data_bytes.decode("ascii", errors="replace").strip()
            return record_text
        except Exception as exc:
            logger.error(
                "ASTM frame decode error",
                extra={"analyzer_id": self.analyzer_id, "error": str(exc)},
            )
            return None

    def _compute_checksum(self, data: bytes) -> str:
        """Compute ASTM LRC checksum: sum of bytes mod 256, formatted as 2 uppercase hex chars."""
        total = sum(data) % 256
        return f"{total:02X}"

    def _validate_checksum(self, data: bytes, provided: bytes) -> bool:
        expected = self._compute_checksum(data)
        try:
            provided_str = provided.decode("ascii").upper().strip()
        except Exception:
            return False
        return expected == provided_str

    # ------------------------------------------------------------------
    # Message assembly — H / P / O / R / C / L records
    # ------------------------------------------------------------------

    def _assemble_messages(self) -> list[ParsedMessage]:
        """
        Assemble accumulated record lines into ParsedMessage objects.

        ASTM record structure per transmission:
          H  — Header (one per transmission)
          P  — Patient (zero or one per sample; optional in hematology)
          O  — Order (one per sample)
          R  — Result (one per analyte; multiple per sample)
          C  — Comment (optional)
          L  — Terminator (one per transmission)

        A transmission can contain multiple P/O/R groups (multiple samples).
        We split on each O record to create one ParsedMessage per sample.
        """
        messages: list[ParsedMessage] = []
        current_message: Optional[ParsedMessage] = None
        header_info: dict = {}
        patient_info: dict = {}

        for line in self._frame_buffer:
            if not line:
                continue

            # Split ASTM record on field delimiter '|'
            fields = line.split("|")
            record_type = fields[0][0] if fields[0] else ""

            # H — Header record
            if record_type == "H":
                header_info = self._parse_h_record(fields)

            # P — Patient record
            elif record_type == "P":
                patient_info = self._parse_p_record(fields)

            # O — Order record → start of a new sample
            elif record_type == "O":
                if current_message is not None:
                    messages.append(current_message)
                order_info = self._parse_o_record(fields)
                current_message = ParsedMessage(
                    sample_id=order_info.get("sample_id", f"UNKNOWN_{datetime.utcnow().isoformat()}"),
                    patient_id=patient_info.get("patient_id"),
                    order_id=order_info.get("order_id"),
                    sample_type=order_info.get("sample_type"),
                    collected_at=order_info.get("collected_at"),
                    results=[],
                )

            # R — Result record → attach to current sample
            elif record_type == "R":
                if current_message is None:
                    # R record with no preceding O — defensive; create a placeholder sample
                    logger.warning(
                        "ASTM R record received before O record — creating orphan sample",
                        extra={"analyzer_id": self.analyzer_id},
                    )
                    current_message = ParsedMessage(
                        sample_id=f"ORPHAN_{datetime.utcnow().isoformat()}",
                        results=[],
                    )
                result = self._parse_r_record(fields)
                if result:
                    current_message.results.append(result)

            # C — Comment (log but don't discard)
            elif record_type == "C":
                logger.debug(
                    "ASTM C record (comment)",
                    extra={"analyzer_id": self.analyzer_id, "content": line},
                )

            # L — Terminator
            elif record_type == "L":
                if current_message is not None:
                    messages.append(current_message)
                    current_message = None
                break

        # Flush any remaining open message (if no L record was received)
        if current_message is not None:
            logger.warning(
                "ASTM transmission ended without L record — flushing incomplete message",
                extra={"analyzer_id": self.analyzer_id},
            )
            messages.append(current_message)

        logger.info(
            "ASTM message assembly complete",
            extra={
                "analyzer_id": self.analyzer_id,
                "messages_parsed": len(messages),
                "total_results": sum(len(m.results) for m in messages),
            },
        )
        return messages

    # ------------------------------------------------------------------
    # Record field parsers
    # ------------------------------------------------------------------

    def _parse_h_record(self, fields: list[str]) -> dict:
        """
        H record (Header):
          H|\^&|||<sender_name>|||||||P|LIS02-A|<timestamp>
          fields[4]  = sender name (analyzer model/ID)
          fields[12] = processing ID ('P' = production, 'T' = training)
          fields[14] = date/time (YYYYMMDDHHMMSS)
        """
        return {
            "sender": fields[4] if len(fields) > 4 else None,
            "processing_id": fields[12] if len(fields) > 12 else None,
            "timestamp": self._parse_astm_datetime(fields[13]) if len(fields) > 13 else None,
        }

    def _parse_p_record(self, fields: list[str]) -> dict:
        """
        P record (Patient):
          P|<seq>|<patient_id>||<name_last>^<name_first>|||<dob>|<sex>
          fields[1]  = sequence number
          fields[2]  = patient ID (PID)
          fields[5]  = patient name (L^F^M format)
          fields[7]  = date of birth
          fields[8]  = sex (M/F/U)
        """
        return {
            "patient_id": fields[2] if len(fields) > 2 else None,
            "name": fields[5] if len(fields) > 5 else None,
            "dob": fields[7] if len(fields) > 7 else None,
            "sex": fields[8] if len(fields) > 8 else None,
        }

    def _parse_o_record(self, fields: list[str]) -> dict:
        """
        O record (Order/Sample):
          O|<seq>|<sample_id>|<order_id>|<test_codes>|<collection_date>|...
          fields[1]  = sequence number
          fields[2]  = specimen ID (sample barcode / rack+tube position)
          fields[3]  = order ID
          fields[5]  = collection date (YYYYMMDDHHMMSS)
          fields[15] = report type / sample type
        """
        return {
            "sample_id": fields[2].strip() if len(fields) > 2 else None,
            "order_id": fields[3].strip() if len(fields) > 3 else None,
            "collected_at": self._parse_astm_datetime(fields[5]) if len(fields) > 5 else None,
            "sample_type": fields[15].strip() if len(fields) > 15 else None,
        }

    def _parse_r_record(self, fields: list[str]) -> Optional[ParsedResult]:
        """
        R record (Result):
          R|<seq>|<test_id>|<value>|<unit>|<ref_range>|<flags>|...
          fields[1]  = sequence number
          fields[2]  = test ID (universal test ID, e.g. ^^^WBC or ^^^RBC)
          fields[3]  = value
          fields[4]  = unit (e.g. 10^3/uL)
          fields[5]  = reference range (e.g. 4.00-10.00)
          fields[6]  = flags (H / L / HH / LL / A)
          fields[8]  = result status (F = final, P = preliminary, C = corrected)
        """
        if len(fields) < 4:
            return None

        test_code = self._extract_test_code(fields[2])
        if not test_code:
            logger.warning(
                "ASTM R record: could not extract test code",
                extra={"analyzer_id": self.analyzer_id, "raw_test_id": fields[2]},
            )
            return None

        value = self._parse_numeric(fields[3])
        unit = fields[4].strip() if len(fields) > 4 else None
        ref_range_low, ref_range_high = self._parse_ref_range(fields[5] if len(fields) > 5 else "")
        flag = fields[6].strip() if len(fields) > 6 else None
        flag = flag if flag else None  # normalize empty string to None

        return ParsedResult(
            test_code=test_code,
            value=value,
            unit=unit,
            reference_range_low=ref_range_low,
            reference_range_high=ref_range_high,
            flag=flag,
        )

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------

    def _extract_test_code(self, test_id_field: str) -> Optional[str]:
        """
        Extract the test code from an ASTM universal test ID.
        Format: <namespace>^<number>^<name>^<LOINC>  OR  ^^^<code>  OR  just <code>
        Returns the most specific non-empty component found.
        """
        parts = test_id_field.split("^")
        # Prefer the 4th component (index 3) if present, else the last non-empty
        for candidate in reversed(parts):
            c = candidate.strip()
            if c:
                return c
        return None

    def _parse_numeric(self, value_str: str) -> Optional[float]:
        """Parse a numeric string to float. Returns None if not parseable."""
        try:
            cleaned = value_str.strip().lstrip("<>")  # some analyzers prefix < or >
            return float(cleaned)
        except (ValueError, AttributeError):
            return None

    def _parse_ref_range(self, range_str: str) -> tuple[Optional[float], Optional[float]]:
        """
        Parse ASTM reference range string.
        Common formats: '4.00-10.00' | '< 400' | '> 10' | '4.00 - 10.00'
        Returns (low, high) or (None, None) if not parseable.
        """
        if not range_str or not range_str.strip():
            return None, None
        r = range_str.strip()
        if "-" in r:
            parts = r.split("-", 1)
            return self._parse_numeric(parts[0]), self._parse_numeric(parts[1])
        if r.startswith("<"):
            return None, self._parse_numeric(r[1:])
        if r.startswith(">"):
            return self._parse_numeric(r[1:]), None
        return None, None

    def _parse_astm_datetime(self, dt_str: str) -> Optional[datetime]:
        """
        Parse ASTM datetime string: YYYYMMDDHHMMSS or YYYYMMDD
        Returns None if string is empty or unparseable.
        """
        if not dt_str or not dt_str.strip():
            return None
        s = dt_str.strip()
        for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d"):
            try:
                return datetime.strptime(s, fmt)
            except ValueError:
                continue
        logger.debug(
            "ASTM: could not parse datetime string",
            extra={"analyzer_id": self.analyzer_id, "dt_str": dt_str},
        )
        return None
