"""
Exponential Backoff Reconnect Logic
======================================
Per-analyzer reconnect manager. Each analyzer gets its own independent backoff
state so that one offline analyzer does not block or affect reconnect timing of others.

Backoff parameters:
  - Initial delay: 2 seconds
  - Max delay:     120 seconds (2 minutes)
  - Multiplier:    2x per retry
  - Jitter:        ±10% of current delay (prevents thundering herd)
  - Max retries:   None (retries indefinitely until connected or cancelled)
"""

import asyncio
import logging
import random

logger = logging.getLogger(__name__)


class ReconnectManager:
    """
    Manages exponential backoff state for a single analyzer connection.

    Usage:
        rm = ReconnectManager(analyzer_id="...", analyzer_name="Meril CelQuant")
        while True:
            try:
                await connect()
                rm.reset()  # connection succeeded — reset backoff
                await read_loop()
            except ConnectionError:
                await rm.wait()  # blocks for the backoff duration
    """

    def __init__(
        self,
        analyzer_id: str,
        analyzer_name: str,
        initial_delay: float = 2.0,
        max_delay: float = 120.0,
        multiplier: float = 2.0,
        jitter_pct: float = 0.1,
    ):
        self.analyzer_id   = analyzer_id
        self.analyzer_name = analyzer_name
        self._initial_delay = initial_delay
        self._max_delay     = max_delay
        self._multiplier    = multiplier
        self._jitter_pct    = jitter_pct

        self._current_delay = initial_delay
        self._attempt       = 0

    @property
    def attempt(self) -> int:
        return self._attempt

    @property
    def current_delay(self) -> float:
        return self._current_delay

    def reset(self) -> None:
        """Reset backoff state after a successful connection."""
        if self._attempt > 0:
            logger.info(
                "Analyzer reconnected — backoff reset",
                extra={
                    "analyzer_id": self.analyzer_id,
                    "analyzer_name": self.analyzer_name,
                    "attempts_taken": self._attempt,
                },
            )
        self._current_delay = self._initial_delay
        self._attempt = 0

    async def wait(self) -> None:
        """
        Wait for the current backoff delay, then advance the backoff state.
        Call this before retrying a failed connection.
        """
        self._attempt += 1
        jitter = self._current_delay * self._jitter_pct * (random.random() * 2 - 1)
        sleep_time = max(0.1, self._current_delay + jitter)

        logger.warning(
            "Analyzer connection failed — retrying",
            extra={
                "analyzer_id": self.analyzer_id,
                "analyzer_name": self.analyzer_name,
                "attempt": self._attempt,
                "retry_in_seconds": round(sleep_time, 2),
            },
        )

        await asyncio.sleep(sleep_time)

        # Advance backoff for next failure
        self._current_delay = min(self._current_delay * self._multiplier, self._max_delay)
