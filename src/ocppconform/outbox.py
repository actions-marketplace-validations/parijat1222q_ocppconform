"""The offline message queue and the retry policy of the reference charge point.

OCPP 2.0.1 lets a charge point keep talking while the connection is down: the
messages it could not send wait in a queue, and when the connection comes back
they are sent in order, marked ``offline: true`` where the message has such a
field.  Separately, a message that is sent but never answered is retried a
configured number of times before the charge point gives up.

Both are configuration, not invention: ``MessageAttempts``,
``MessageAttemptInterval``, ``MessageAttemptsTransactionEvent``,
``MessageAttemptIntervalTransactionEvent``, ``RetryBackOffWaitMinimum`` and
``OfflineThreshold`` are device-model variables, and the cases set them to small
values so a test that would take minutes on hardware runs in seconds.
"""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class QueuedMessage:
    action: str
    payload: dict
    #: True when the message was produced while the connection was down.
    offline: bool = False
    transaction_id: str | None = None
    queued_at: float = field(default_factory=time.monotonic)
    attempts: int = 0

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "offline": self.offline,
            "transaction_id": self.transaction_id,
            "attempts": self.attempts,
            "queued_at": round(self.queued_at, 3),
        }


class Outbox:
    """FIFO of messages waiting for the connection to come back."""

    def __init__(self) -> None:
        self._items: deque[QueuedMessage] = deque()
        #: Everything ever queued, so a case can assert what was queued.
        self.history: list[QueuedMessage] = []

    def put(self, action: str, payload: dict, *, offline: bool, transaction_id: str | None = None) -> QueuedMessage:
        message = QueuedMessage(action=action, payload=payload, offline=offline, transaction_id=transaction_id)
        self._items.append(message)
        self.history.append(message)
        return message

    def peek(self) -> QueuedMessage | None:
        return self._items[0] if self._items else None

    def pop(self) -> QueuedMessage | None:
        return self._items.popleft() if self._items else None

    def __len__(self) -> int:
        return len(self._items)

    def actions(self) -> list[str]:
        return [item.action for item in self._items]

    def count(self, action: str) -> int:
        return sum(1 for item in self._items if item.action == action)

    def has_transaction_messages(self, transaction_id: str | None = None) -> bool:
        for item in self._items:
            if item.action != "TransactionEvent":
                continue
            if transaction_id is None:
                return True
            if item.transaction_id == transaction_id:
                return True
        return False

    def clear(self) -> None:
        self._items.clear()
