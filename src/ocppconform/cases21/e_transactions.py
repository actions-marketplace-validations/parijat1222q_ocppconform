"""OCPP 2.1 block E - transactions, the ISO 15118 session end.

The 2.1 document asks for what the Edition 4 2.0.1 case asks for, so the body
lives once, in ``cases/e_edition4.py``, and this list keeps its own identity and
its own fault name.
"""

from __future__ import annotations

from ..case import CaseContext
from ..cases.e_edition4 import _config, run_e_46_cs
from ..faults import FaultSpec
from . import case21

BLOCK = "E"


@case21(
    id="TC_E_46_CS",
    block=BLOCK,
    title="End of charging process 15118",
    purpose="The EV ending its ISO 15118 session ends the transaction only where TxStopPoint says so.",
    requirements="E15.FR.04, E15.FR.05",
    preconditions="EVConnectedPreSession, Authorized15118, EnergyTransferStarted",
    assertions=(
        "the TransactionEventRequest ends the transaction",
        "the event names StopAuthorized",
        "the stopped reason is StoppedByEV",
        "the charging state is EVConnected",
        "the TransactionEventRequest only updates the transaction",
        "the transaction stays open when no configured stop point ends it",
    ),
    fault=FaultSpec(
        name="session_stop_keeps_transaction_21",
        description="Reports the EV's session end as an update even where TxStopPoint ends the transaction.",
        expected_case="TC_E_46_CS",
        expected_check="E46: the TransactionEventRequest ends the transaction",
        station_switch="session_stop_keeps_transaction",
    ),
    configure=_config("Authorized,PowerPathClosed,EnergyTransfer"),
    notes="Both branches of the document's tool validation run in this case, as in the 2.0.1 case.",
)
async def tc_e_46_cs(ctx: CaseContext) -> None:
    await run_e_46_cs(ctx)
