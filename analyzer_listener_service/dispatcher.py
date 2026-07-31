"""
Protocol Adapter Dispatcher
==============================
Routes raw frames from an analyzer connection to the correct adapter instance.
Instantiates adapters via AdapterFactory based on each analyzer's config.

This is intentionally a thin layer — it just maps analyzer_id → adapter instance.
All protocol logic lives in the adapters themselves.
"""

import logging
from typing import Optional

from adapters import AdapterFactory, BaseAdapter

logger = logging.getLogger(__name__)


class AdapterDispatcher:
    """
    Maintains a registry of active adapter instances, one per analyzer connection.

    Adapters are stateful (e.g. ASTM session state) so we hold one instance
    per active analyzer — not per message.
    """

    def __init__(self):
        self._adapters: dict[str, BaseAdapter] = {}

    def get_or_create(self, analyzer_id: str, protocol_type: str) -> BaseAdapter:
        """
        Return the existing adapter for this analyzer, or create a new one.

        Args:
            analyzer_id:   UUID of the analyzer
            protocol_type: One of 'astm', 'hl7', 'raw'
        """
        if analyzer_id not in self._adapters:
            adapter = AdapterFactory.get(protocol_type, analyzer_id)
            self._adapters[analyzer_id] = adapter
            logger.info(
                "Adapter instantiated",
                extra={
                    "analyzer_id": analyzer_id,
                    "protocol_type": protocol_type,
                    "adapter": adapter.get_protocol_name(),
                },
            )
        return self._adapters[analyzer_id]

    def reset(self, analyzer_id: str) -> None:
        """Reset adapter state for an analyzer (call on reconnect)."""
        adapter = self._adapters.get(analyzer_id)
        if adapter:
            adapter.reset()
            logger.debug(
                "Adapter state reset",
                extra={"analyzer_id": analyzer_id},
            )

    def remove(self, analyzer_id: str) -> None:
        """Remove adapter for a disconnected analyzer."""
        self._adapters.pop(analyzer_id, None)

    def get(self, analyzer_id: str) -> Optional[BaseAdapter]:
        """Return the adapter for an analyzer, or None if not found."""
        return self._adapters.get(analyzer_id)
