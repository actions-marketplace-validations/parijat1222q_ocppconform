"""The reference charge point on OCPP 2.1.

2.1 keeps the 2.0.1 message shapes this station already speaks and adds messages;
none of the 2.0.1 actions were removed. So the 2.1 station is the 2.0.1 station on
the ``ocpp2.1`` subprotocol with the larger action set, and the behaviour that
differs is added per case as the 2.1 blocks are built.

The action list comes from the official 2.1 JSON schemas (one Request schema per
action), not from a hand-kept list, so it is the document's set and not ours.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .device_model import VARIABLES_21
from .cp import CSMS_ACTIONS, ChargePointConfig, ReferenceChargePoint
from .faults import Faults
from .schema import SCHEMA21_DIR

SUBPROTOCOL21 = "ocpp2.1"
ACTIONS_PATH = Path(__file__).parent / "part21_actions.json"


def actions21() -> dict[str, Any]:
    return json.loads(ACTIONS_PATH.read_text(encoding="utf-8"))


def action_names() -> list[str]:
    return [row["name"] for row in actions21()["actions"]]


def new_in_21() -> list[str]:
    return [row["name"] for row in actions21()["actions"] if row["new_in_2_1"]]


#: Every action 2.1 defines, so the station has a handler slot for each of them.
#: The schema files say which actions exist, not which side sends them, so this is
#: the full set rather than "what the CSMS may send": each 2.1 case records the
#: direction it drives from part 6, and an action the CSMS never sends simply never
#: arrives. Registering a slot for it changes no behaviour.
ACTIONS_21: tuple[str, ...] = tuple(CSMS_ACTIONS) + tuple(
    name for name in new_in_21() if name not in CSMS_ACTIONS
)


@dataclass
class ChargePoint21Config(ChargePointConfig):
    """The 2.0.1 structural facts, on the 2.1 subprotocol."""

    subprotocol: str = SUBPROTOCOL21


class ReferenceChargePoint21(ReferenceChargePoint):
    """A 2.1 charge point: the same station, on the 2.1 subprotocol and message set."""

    csms_actions = ACTIONS_21
    schema_directory = SCHEMA21_DIR
    #: The 2.1 cases still send payloads the 2.1 schema rejects, so this station cannot yet
    #: refuse what its own suite sends without failing cases that are about something else.
    #: Measured by turning it on: ReserveNow and RequestStartTransaction send an ``evse``
    #: object where the 2.1 schema has ``evseId`` (16 messages, block H), SetDERControl sends
    #: ``priority``, ``duration`` and ``startTime`` the schema does not have (14, block R),
    #: SetNetworkProfile omits ``ocppTransport`` (4, block A), SetDisplayMessage sends
    #: ``message`` as a list where the schema has one object (2, block O), and the CSMS does
    #: not implement NotifyDisplayMessages (10, block O). The 2.0.1 cases are checked against
    #: their schemas frame by frame and that station holds the CSMS to them; bringing the 2.1
    #: cases up to theirs is the same job on the other list, and it is its own round.
    validates_inbound_payloads = True
    # 2.1 schedules carry the operation mode and the discharge limit of each period.
    schedule_operation_mode = True
    certificate_hash_has_responder_url = False
    der_variables = True
    extra_variables = VARIABLES_21

    def __init__(self, config: ChargePoint21Config | None = None, faults: Faults | None = None) -> None:
        super().__init__(config or ChargePoint21Config(), faults)
        # 2.1 requires eventNotificationType on every monitor a report carries; 2.0.1
        # has no such field. The monitors the station was born with were created
        # before this line, so they are switched over too.
        self.monitors.event_notification = True
        for monitor in self.monitors.monitors.values():
            monitor.event_notification = True
