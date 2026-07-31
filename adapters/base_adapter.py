"""
Base adapter interface for the Lab Analyzer Integration Platform.

All protocol adapters (ASTM, HL7, Raw) must implement this interface.
The connection manager and normalizer only interact with BaseAdapter —
they never import concrete adapter classes directly.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class ParsedResult:
    """
    A single analyte result from an analyzer.

    Maps to the `results` table row.
    """
    test_code: str                       # e.g. WBC, RBC, HGB, HCT, PLT
    value: Optional[float] = None
    unit: Optional[str] = None
    reference_range_low: Optional[float] = None
    reference_range_high: Optional[float] = None
    flag: Optional[str] = None           # H / L / HH / LL / A / None


@dataclass
class ParsedMessage:
    """
    A fully parsed message from the analyzer, representing one sample transmission.

    Maps to one `samples` row + N `results` rows.
    """
    sample_id: str                                    # analyzer's own sample ID
    patient_id: Optional[str] = None
    order_id: Optional[str] = None
    sample_type: Optional[str] = None
    collected_at: Optional[datetime] = None
    results: list[ParsedResult] = field(default_factory=list)

    # Set by the normalizer after DB insert:
    raw_message_id: Optional[str] = None
    analyzer_id: Optional[str] = None


class BaseAdapter(ABC):
    """
    Abstract base class for all protocol adapters.

    Subclasses must implement:
      - parse(): Convert raw bytes from the wire to a list of ParsedMessage objects.
      - get_ack(): Return the ACK byte sequence to send back to the analyzer
                   after receiving a frame (protocol-dependent).
      - get_protocol_name(): Return a human-readable protocol name string.

    Adapters are stateful — a single instance is held per active analyzer connection,
    so state can be maintained across frames within a session (e.g. ASTM message state).
    """

    def __init__(self, analyzer_id: str):
        self.analyzer_id = analyzer_id

    @abstractmethod
    async def parse(self, raw_frame: bytes) -> list[ParsedMessage]:
        """
        Parse raw bytes received from the analyzer wire.

        Args:
            raw_frame: Raw bytes exactly as received from the socket.

        Returns:
            List of ParsedMessage objects. May be empty if the frame is a
            control byte (ENQ, EOT) rather than a data-bearing frame.

        Raises:
            AdapterParseError: On malformed frames that cannot be recovered from.
        """
        ...

    @abstractmethod
    def get_ack(self) -> bytes:
        """
        Return the ACK byte(s) to send back to the analyzer.
        Called by the connection manager after each received frame.
        Protocol-specific: ASTM uses 0x06, HL7 uses MLLP ACK message, etc.
        """
        ...

    @abstractmethod
    def get_protocol_name(self) -> str:
        """Return a human-readable protocol name, e.g. 'ASTM E1394', 'HL7 v2.x MLLP', 'Raw Capture'."""
        ...

    def reset(self) -> None:
        """
        Reset adapter state between messages/sessions.
        Override in stateful adapters (e.g. ASTM multi-frame sessions).
        Default implementation is a no-op.
        """
        pass


class AdapterParseError(Exception):
    """
    Raised by an adapter when a raw frame cannot be parsed.
    The connection manager catches this, logs it, and marks the raw_message
    row as parse_error=<message> without crashing the connection loop.
    """

    def __init__(self, message: str, raw_frame: bytes):
        super().__init__(message)
        self.raw_frame = raw_frame
