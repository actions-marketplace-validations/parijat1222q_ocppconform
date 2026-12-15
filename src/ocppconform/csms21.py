"""The CSMS peer for the OCPP 2.1 cases.

The 2.0.1 mock CSMS already answers the messages the station sends, and 2.1 adds
to that set rather than replacing it. This peer exists to fix the subprotocol and
to give 2.1 cases somewhere to add their own handlers.
"""

from __future__ import annotations

from dataclasses import dataclass

from .cp21 import SUBPROTOCOL21
from .csms import CsmsConfig, MockCSMS


@dataclass
class Csms21Config(CsmsConfig):
    subprotocols: tuple[str, ...] = (SUBPROTOCOL21,)


class MockCSMS21(MockCSMS):
    """A mock CSMS that speaks ocpp2.1."""

    def __init__(self, config: Csms21Config | None = None, **kwargs) -> None:
        super().__init__(config or Csms21Config(), **kwargs)
