"""
Adapter package for the Lab Analyzer Integration Platform.

Each adapter handles a specific wire protocol:
  - ASTMAdapter: ASTM E1394 / LIS01-A2 (hematology analyzers, most common)
  - HL7Adapter:  HL7 v2.x over MLLP (stub — implement after ASTM is proven)
  - RawAdapter:  Passthrough capture/log mode (use for unknown/unconfirmed devices)

Selection is done via AdapterFactory using the analyzer's protocol_type config field.
"""

from adapters.base_adapter import BaseAdapter, ParsedResult, ParsedMessage
from adapters.astm_adapter import ASTMAdapter
from adapters.hl7_adapter import HL7Adapter
from adapters.raw_adapter import RawAdapter


class AdapterFactory:
    """
    Returns the correct adapter instance for a given protocol_type string.
    Falls back to RawAdapter for unknown/unconfirmed protocol types — never raises.
    """

    _registry: dict[str, type[BaseAdapter]] = {
        "astm": ASTMAdapter,
        "hl7": HL7Adapter,
        "raw": RawAdapter,
    }

    @classmethod
    def get(cls, protocol_type: str, analyzer_id: str) -> BaseAdapter:
        """
        Returns an adapter instance for the given protocol_type.

        Args:
            protocol_type: One of 'astm', 'hl7', 'raw'. Unknown values default to RawAdapter.
            analyzer_id:   UUID string of the analyzer (passed to adapter for logging context).
        """
        adapter_cls = cls._registry.get(protocol_type.lower(), RawAdapter)
        return adapter_cls(analyzer_id=analyzer_id)

    @classmethod
    def register(cls, protocol_type: str, adapter_cls: type[BaseAdapter]) -> None:
        """Register a custom adapter class for a new protocol type."""
        cls._registry[protocol_type.lower()] = adapter_cls


__all__ = [
    "BaseAdapter",
    "ParsedResult",
    "ParsedMessage",
    "ASTMAdapter",
    "HL7Adapter",
    "RawAdapter",
    "AdapterFactory",
]
