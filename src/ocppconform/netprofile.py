"""The network configuration slot this suite treats as its own.

A network profile is written with SetNetworkProfile, and neither edition has a message that
reads one back: there is no GetNetworkProfile, so a slot a case writes cannot be read and
cannot be restored. The suite therefore writes only a slot it declares as its own, and never
slot 2, which is the alternate or backup CSMS profile on many real charge points: a profile
written there is permanent, and a suite that treated slot 2 as spare would leave a real
station pointed at a listener that stopped answering when the case ended.

The README tells an operator to leave the reserved slot empty. A case that used it ends by
pointing it at the CSMS the station is actually connected to. That is not a restore - what
the slot held before is unknowable - but it leaves a working failover rather than a dead
URL, which is the most anyone can do without a read.
"""

from __future__ import annotations

#: The configuration slot this suite reserves for the profiles its cases install.
RESERVED_SLOT = 20


def _live_csms_url(ctx) -> str | None:
    """The URL the station is connected to, when the CSMS in use has one.

    A CSMS that is listening knows its own URL. A harness CSMS that answers messages without
    listening for a connection does not, and a case run against one has no URL to write.
    None says exactly that, rather than an empty string that would put a profile pointing
    nowhere into the slot and call the slot usable.
    """
    session = getattr(ctx.csms, "session", None)
    for candidate in (getattr(session, "url", None), getattr(ctx.csms, "url", None)):
        if candidate:
            return str(candidate).rstrip("/")
    return None


async def leave_slot_usable(ctx, slot: int = RESERVED_SLOT) -> None:
    """Point the suite's own slot at the CSMS the station is connected to.

    Not a restore: the prior contents of the slot cannot be read, so they cannot be put back.
    The best available end state is a working failover, so the slot names the CSMS the
    station is talking to now, with the station's own security profile, and a station that
    fails over to it still finds a CSMS that will accept the connection.

    A station that refuses the write keeps whatever it had. The case records that rather
    than failing: its own assertions are about what it set out to test, and a cleanup step
    that could turn a passing case red would be a check on the station's slot policy that no
    case claims to make.
    """
    base = _live_csms_url(ctx)
    if base is None:
        ctx.note(
            f"the CSMS this case ran against reports no URL of its own, so the reserved slot "
            f"{slot} could not be pointed at it. What the slot held before the case is not "
            "readable and nothing was written: a station tested this way keeps whatever the "
            "case left in the slot."
        )
        return
    session = getattr(ctx.csms, "session", None)
    identity = getattr(session, "identity", None) or ctx.cp.cfg.identity
    response = await ctx.send(
        "SetNetworkProfile",
        {
            "configurationSlot": slot,
            "connectionData": {
                "ocppTransport": "JSON",
                "messageTimeout": 30,
                "ocppCsmsUrl": f"{base}/{identity}",
                "securityProfile": int(ctx.cp.cfg.security_profile),
                "ocppInterface": "Wired0",
                "ocppVersion": "OCPP20",
            },
        },
    )
    status = (response or {}).get("status")
    if status != "Accepted":
        ctx.note(
            f"the reserved network slot {slot} could not be pointed at the CSMS the station "
            f"is connected to: SetNetworkProfile answered {status!r}. What the slot held "
            "before this case is not readable, so it has been left as the case left it."
        )
