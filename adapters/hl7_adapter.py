"""
HL7 v2.x MLLP Protocol Adapter — STUB
========================================
MLLP (Minimal Lower Layer Protocol) framing:
  Start block: 0x0B (VT)
  End block:   0x1C (FS) + 0x0D (CR)

HL7 message type for lab results: ORU^R01 (Observation Result Unsolicited)

Status: STUB — implement after ASTM adapter is proven against real device.

Implementation checklist (fill in when HL7 is confirmed on-site):
  [ ] MLLP frame extraction (VT ... FS CR)
  [ ] HL7 v2.x segment parsing (MSH, PID, OBR, OBX)
  [ ] OBX-5 result value + OBX-6 units + OBX-7 reference range + OBX-8 flag
  [ ] MSH-9 message type validation (ORU^R01)
  [ ] ACK message construction (MSH + MSA)
  [ ] python-hl7 library integration (already in requirements.txt)

References:
  - HL7 v2.5.1 Chapter 7 (Observation Reporting)
  - python-hl7 docs: https://python-hl7.readthedocs.io/
"""

import logging
from adapters.base_adapter import BaseAdapter, ParsedMessage, AdapterParseError

logger = logging.getLogger(__name__)

# MLLP framing bytes
MLLP_START = b"\x0B"       # VT (Vertical Tab) — start block character
MLLP_END   = b"\x1C\x0D"  # FS (File Separator) + CR — end block character


class HL7Adapter(BaseAdapter):
    """
    HL7 v2.x MLLP adapter — STUB.

    This class is intentionally incomplete. It correctly handles MLLP framing
    detection and logs the raw HL7 message, but returns an empty result list
    until the full OBX parser is implemented.

    Replace the NotImplementedError in _parse_hl7_message() with the full
    ORU^R01 segment parser when HL7 is confirmed as the device protocol.
    """

    def __init__(self, analyzer_id: str):
        super().__init__(analyzer_id)
        self._buffer = b""  # accumulation buffer for MLLP framing across chunks

    def get_protocol_name(self) -> str:
        return "HL7 v2.x MLLP (STUB)"

    def get_ack(self) -> bytes:
        """
        HL7 MLLP ACK is a full HL7 ACK message wrapped in MLLP framing.
        Placeholder — returns a minimal valid ACK. Replace with dynamic ACK
        once MSH parsing is implemented (ACK must echo MSH-9, MSH-10, etc.)
        """
        ack_hl7 = (
            b"MSH|^~\\&|LIS|LAB|ANALYZER|LAB|"
            + b"20240101120000||ACK^R01|1|P|2.5\r"
            + b"MSA|AA|1\r"
        )
        return MLLP_START + ack_hl7 + MLLP_END

    def reset(self) -> None:
        self._buffer = b""

    async def parse(self, raw_frame: bytes) -> list[ParsedMessage]:
        """
        Accumulate MLLP frames and extract HL7 messages.
        Returns empty list (stub — no OBX parsing yet).
        """
        self._buffer += raw_frame
        messages: list[ParsedMessage] = []

        # Extract complete MLLP frames from the buffer
        while MLLP_START in self._buffer and MLLP_END in self._buffer:
            start = self._buffer.find(MLLP_START)
            end   = self._buffer.find(MLLP_END)

            if end < start:
                # Malformed: FS+CR before VT — discard up to VT
                self._buffer = self._buffer[start:]
                break

            # Extract the HL7 message between MLLP delimiters
            hl7_raw = self._buffer[start + 1 : end]
            self._buffer = self._buffer[end + len(MLLP_END):]

            try:
                hl7_text = hl7_raw.decode("ascii", errors="replace")
                logger.info(
                    "HL7 MLLP frame received (STUB — not parsed into results)",
                    extra={
                        "analyzer_id": self.analyzer_id,
                        "message_type": self._extract_message_type(hl7_text),
                        "char_count": len(hl7_text),
                    },
                )
                # TODO: call self._parse_hl7_message(hl7_text) when implemented
            except Exception as exc:
                logger.error(
                    "HL7 MLLP frame decode error",
                    extra={"analyzer_id": self.analyzer_id, "error": str(exc)},
                )

        return messages  # empty until full implementation

    def _extract_message_type(self, hl7_text: str) -> str:
        """Quickly extract MSH-9 (message type) for logging. Does not fully parse."""
        try:
            for line in hl7_text.splitlines():
                if line.startswith("MSH"):
                    fields = line.split("|")
                    return fields[8] if len(fields) > 8 else "UNKNOWN"
        except Exception:
            pass
        return "UNKNOWN"

    def _parse_hl7_message(self, hl7_text: str) -> list[ParsedMessage]:
        """
        TODO: Implement full ORU^R01 parsing.

        Steps:
          1. Use python-hl7 library: msg = hl7.parse(hl7_text)
          2. Validate MSH-9 = 'ORU^R01'
          3. Extract PID-3 (patient ID), PID-5 (name), PID-7 (DOB)
          4. Extract OBR-4 (order code), OBR-14 (specimen received time)
          5. For each OBX segment:
             - OBX-3 = test code (LOINC or local)
             - OBX-5 = result value
             - OBX-6 = units
             - OBX-7 = reference range
             - OBX-8 = abnormal flags (H/L/A/HH/LL)
             - OBX-11 = result status (F=final, P=preliminary)
          6. Build ParsedResult + ParsedMessage objects
          7. Return list of ParsedMessage
        """
        raise NotImplementedError(
            "HL7Adapter._parse_hl7_message() is not yet implemented. "
            "Implement after on-site protocol confirmation. "
            "See implementation checklist in hl7_adapter.py docstring."
        )
