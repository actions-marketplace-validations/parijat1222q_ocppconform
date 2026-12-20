"""OCPP 2.0.1 Edition 4 block D - the Local Authorization List.

Block D is one store seen from two messages: ``SendLocalList`` writes it and
``GetLocalListVersion`` reads the version that stamps it. The CSMS owns the
data, so every case here is the CSMS pushing a list and then asking what the
station kept.

Three things separate a station that implements this from one that only answers
the messages. A Full update replaces the list and takes the version it was
sent, even a lower one, because the CSMS is saying "this is the whole list, as
of version N". A Differential update is applied on top of what is there and
needs a version higher than the current one, or the station answers
VersionMismatch and changes nothing. An entry with no ``idTokenInfo`` in a
differential update removes that token rather than adding it.

The list lives in non-volatile memory, so it survives a reboot; and a station
whose local list is disabled has no version to report, which is version 0 and
not the version it still remembers.
"""

from __future__ import annotations

from dataclasses import replace

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "D"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"

#: Three idTokens the CSMS pushes in these cases. They are ISO14443 cards, the
#: type a station reads at the reader; the values carry no meaning beyond being
#: different from each other.
TOKEN_A = "04A1B2C3D4E5F6"
TOKEN_B = "04B2C3D4E5F6A1"
TOKEN_C = "04C3D4E5F6A1B2"


def _d(case_id, title, purpose, requirements, assertions, fault, *, preconditions="", notes=""):
    return case(
        id=case_id,
        block=BLOCK,
        title=title,
        part6=f"{DOC}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        configure=_local_list_config,
        notes=notes,
    )


def _local_list_config(config):
    """Configuration State: the station implements and enables the local list."""
    variables = dict(config.variables)
    variables[("LocalAuthListCtrlr", "Enabled")] = "true"
    variables[("LocalAuthListCtrlr", "Available")] = "true"
    return replace(config, variables=variables)


def _data(token: str, status: str = "Accepted") -> dict:
    return {"idToken": {"idToken": token, "type": "ISO14443"}, "idTokenInfo": {"status": status}}


async def _seed(ctx: CaseContext, version: int, tokens: list[str]) -> None:
    """Memory State IdTokenLocalAuthList: the station holds a list at a known version.

    The version asked for is raised above the one the station already reports, and the version
    it used is returned so every follow-up update is derived from it. A station in service can
    hold the list at any version its operator left it at, and a Differential update whose
    version is not above that one is refused (D01.FR.19), so a case that pinned 5 would fail on
    its own setup line against a station at 17 and the failure would read as the station
    refusing a valid request. Which updates may carry a version that is not higher is D_01's
    question and is not settled here.
    """
    current = await _version(ctx)
    if isinstance(current, int) and current >= version:
        version = current + 1
    response = await ctx.send(
        "SendLocalList",
        {
            "versionNumber": version,
            "updateType": "Full",
            "localAuthorizationList": [_data(token) for token in tokens],
        },
    )
    ctx.check_equal(f"setup: the station accepts a Full list at version {version}", response.get("status"), "Accepted")
    return version


async def _version(ctx: CaseContext) -> object:
    response = await ctx.send("GetLocalListVersion", {})
    return response.get("versionNumber")


def _tokens(ctx: CaseContext) -> set[str]:
    """The tokens the station actually holds, read from the station itself."""
    return set(ctx.cp.auth.local_list.entries)


# ---------------------------------------------------------------------------
# D01 - SendLocalList
# ---------------------------------------------------------------------------
@_d(
    "TC_D_01_CS",
    "Send Local Authorization List - Full",
    "A Full update replaces the list and takes the version it was sent, even when that version is lower "
    "than the one the station already had.",
    "D01_FR_02, D01_FR_15",
    (
        "a Full update with a lower version number is accepted",
        "GetLocalListVersion returns the version that was sent",
        "the list holds only the token the Full update carried",
    ),
    FaultSpec(
        name="local_list_full_update_keeps_version",
        description="Replaces the list on a Full update but keeps the higher version number it already had.",
        expected_case="TC_D_01_CS",
        expected_check="D01: GetLocalListVersion returns the version that was sent",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    lower = seeded - 2
    response = await ctx.send(
        "SendLocalList",
        {"versionNumber": lower, "updateType": "Full", "localAuthorizationList": [_data(TOKEN_C)]},
    )
    ctx.check_equal("D01: a Full update with a lower version number is accepted", response.get("status"), "Accepted")
    ctx.check_equal("D01: GetLocalListVersion returns the version that was sent", await _version(ctx), lower)
    ctx.check(
        "D01: the list holds only the token the Full update carried",
        _tokens(ctx) == {TOKEN_C},
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_02_CS",
    "Send Local Authorization List - Differential Update",
    "A Differential update adds its entries to the list the station already holds and stamps the new version.",
    "D01_FR_02, D01_FR_16",
    (
        "the differential update is accepted",
        "GetLocalListVersion returns the version that was sent",
        "the token from the differential update is in the list",
        "the entry the list already held is still there",
    ),
    FaultSpec(
        name="local_list_differential_replaces_list",
        description="Treats a Differential update as a Full one and drops the entries it already held.",
        expected_case="TC_D_02_CS",
        expected_check="D02: the entry the list already held is still there",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_02_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A])
    higher = seeded + 1
    response = await ctx.send(
        "SendLocalList",
        {"versionNumber": higher, "updateType": "Differential", "localAuthorizationList": [_data(TOKEN_B)]},
    )
    ctx.check_equal("D02: the differential update is accepted", response.get("status"), "Accepted")
    ctx.check_equal("D02: GetLocalListVersion returns the version that was sent", await _version(ctx), higher)
    ctx.check(
        "D02: the token from the differential update is in the list",
        TOKEN_B in _tokens(ctx),
        f"tokens={sorted(_tokens(ctx))}",
    )
    ctx.check(
        "D02: the entry the list already held is still there",
        TOKEN_A in _tokens(ctx),
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_03_CS",
    "Send Local Authorization List - Differential Remove",
    "In a Differential update an entry with no idTokenInfo removes that token and leaves the rest alone.",
    "D01_FR_02, D01_FR_17",
    (
        "the differential update is accepted",
        "GetLocalListVersion returns the version that was sent",
        "the token sent without idTokenInfo is removed",
        "the other entry is still in the list",
    ),
    FaultSpec(
        name="local_list_removal_ignored",
        description="Adds an entry without idTokenInfo to the list instead of removing the token.",
        expected_case="TC_D_03_CS",
        expected_check="D03: the token sent without idTokenInfo is removed",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_03_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    response = await ctx.send(
        "SendLocalList",
        {
            "versionNumber": seeded + 1,
            "updateType": "Differential",
            "localAuthorizationList": [{"idToken": {"idToken": TOKEN_A, "type": "ISO14443"}}],
        },
    )
    ctx.check_equal("D03: the differential update is accepted", response.get("status"), "Accepted")
    ctx.check_equal("D03: GetLocalListVersion returns the version that was sent", await _version(ctx), seeded + 1)
    ctx.check(
        "D03: the token sent without idTokenInfo is removed",
        TOKEN_A not in _tokens(ctx),
        f"tokens={sorted(_tokens(ctx))}",
    )
    ctx.check(
        "D03: the other entry is still in the list",
        TOKEN_B in _tokens(ctx),
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_04_CS",
    "Send Local Authorization List - Full with empty list",
    "A Full update that carries no list empties the station's list and leaves the version where it was.",
    "D01_FR_02, D01_FR_04",
    (
        "the empty Full update is accepted",
        "the version number is unchanged",
        "the list is empty",
    ),
    FaultSpec(
        name="local_list_full_empty_ignored",
        description="Keeps the entries a Full update with an empty list should have removed.",
        expected_case="TC_D_04_CS",
        expected_check="D04: the list is empty",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_04_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    response = await ctx.send("SendLocalList", {"versionNumber": seeded, "updateType": "Full"})
    ctx.check_equal("D04: the empty Full update is accepted", response.get("status"), "Accepted")
    ctx.check_equal("D04: the version number is unchanged", await _version(ctx), seeded)
    ctx.check(
        "D04: the list is empty",
        _tokens(ctx) == set(),
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_05_CS",
    "Send Local Authorization List - Differential with empty list",
    "A Differential update that carries no list changes nothing but the version number.",
    "D01_FR_02, D01_FR_05",
    (
        "the empty differential update is accepted",
        "GetLocalListVersion returns the version that was sent",
        "the entries are still in the list",
    ),
    FaultSpec(
        name="local_list_differential_empty_clears",
        description="Empties the list when a differential update carries no entries.",
        expected_case="TC_D_05_CS",
        expected_check="D05: the entries are still in the list",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_05_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    response = await ctx.send("SendLocalList", {"versionNumber": seeded + 1, "updateType": "Differential"})
    ctx.check_equal("D05: the empty differential update is accepted", response.get("status"), "Accepted")
    ctx.check_equal("D05: GetLocalListVersion returns the version that was sent", await _version(ctx), seeded + 1)
    ctx.check(
        "D05: the entries are still in the list",
        _tokens(ctx) == {TOKEN_A, TOKEN_B},
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_06_CS",
    "Send Local Authorization List - VersionMismatch",
    "A Differential update whose version is lower than the station's is refused, and nothing changes.",
    "D01_FR_19",
    (
        "the response status is VersionMismatch",
        "the version number is unchanged",
        "the token in the refused update is not in the list",
    ),
    FaultSpec(
        name="local_list_version_mismatch_accepted",
        description="Accepts a differential update whose version number is lower than the current one.",
        expected_case="TC_D_06_CS",
        expected_check="D06: the response status is VersionMismatch",
    ),
    preconditions="the station implements the Local Authorization List and holds a list at version 5",
)
async def run_d_06_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    seeded = await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    response = await ctx.send(
        "SendLocalList",
        {"versionNumber": seeded - 1, "updateType": "Differential", "localAuthorizationList": [_data(TOKEN_C)]},
    )
    ctx.check_equal("D06: the response status is VersionMismatch", response.get("status"), "VersionMismatch")
    ctx.check_equal("D06: the version number is unchanged", await _version(ctx), seeded)
    ctx.check(
        "D06: the token in the refused update is not in the list",
        TOKEN_C not in _tokens(ctx),
        f"tokens={sorted(_tokens(ctx))}",
    )


@_d(
    "TC_D_07_CS",
    "Send Local Authorization List - Persistent over reboot",
    "The list and its version live in non-volatile memory: both are still there after a reboot.",
    "D01_FR_10",
    (
        "ResetResponse.status is Accepted",
        "the station boots with reason RemoteReset",
        "GetLocalListVersion still reports the version the list had before the reboot",
        "the entries are still in the list after the reboot",
    ),
    FaultSpec(
        name="local_list_lost_on_reboot",
        description="Keeps the list in volatile memory and loses it on a reboot.",
        expected_case="TC_D_07_CS",
        expected_check="D07: GetLocalListVersion still reports the version the list had before the reboot",
    ),
    preconditions="the station implements the Local Authorization List and stores it in non-volatile memory",
)
async def run_d_07_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    boots = ctx.payloads("BootNotification")
    reset = await ctx.send("Reset", {"type": "Immediate"})
    ctx.check_equal("D07: ResetResponse.status is Accepted", reset.get("status"), "Accepted")
    deadline = 0.0
    while deadline < 3.0 and not any(b.get("reason") == "RemoteReset" for b in boots[1:]):
        await ctx.settle(0.1)
        deadline += 0.1
        boots = ctx.payloads("BootNotification")
    ctx.check(
        "D07: the station boots with reason RemoteReset",
        any(b.get("reason") == "RemoteReset" for b in boots[1:]),
        f"reasons {[b.get('reason') for b in boots]}",
    )
    await ctx.settle(0.4)
    ctx.check_equal(
        "D07: GetLocalListVersion still reports the version the list had before the reboot", await _version(ctx), 5
    )
    ctx.check(
        "D07: the entries are still in the list after the reboot",
        _tokens(ctx) == {TOKEN_A, TOKEN_B},
        f"tokens={sorted(_tokens(ctx))}",
    )


# ---------------------------------------------------------------------------
# D02 - GetLocalListVersion
# ---------------------------------------------------------------------------
@_d(
    "TC_D_08_CS",
    "Get Local List Version - Success",
    "GetLocalListVersion answers with the version of the list the station holds.",
    "D02_FR_01",
    (
        "GetLocalListVersion returns the version of the list the station holds",
    ),
    FaultSpec(
        name="get_local_list_version_zero",
        description="Answers GetLocalListVersion with version 0 whatever list it holds.",
        expected_case="TC_D_08_CS",
        expected_check="D08: GetLocalListVersion returns the version of the list the station holds",
    ),
    preconditions="the station implements the Local Authorization List",
)
async def run_d_08_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed(ctx, 5, [TOKEN_A, TOKEN_B])
    ctx.check_equal(
        "D08: GetLocalListVersion returns the version of the list the station holds", await _version(ctx), 5
    )


@_d(
    "TC_D_10_CS",
    "Get Local List Version - Function disabled",
    "With LocalAuthListCtrlr.Enabled false the station reports version 0, not the version it still remembers.",
    "D02_FR_03",
    (
        "setup: the local list is disabled",
        "GetLocalListVersion returns 0 while the local list is disabled",
    ),
    FaultSpec(
        name="local_list_version_ignores_disabled",
        description="Reports the stored list version while the local list is disabled.",
        expected_case="TC_D_10_CS",
        expected_check="D10: GetLocalListVersion returns 0 while the local list is disabled",
    ),
    preconditions="the station implements the Local Authorization List",
    notes="The station is given a list at version 5 first, so a station that simply forgot its version "
    "cannot pass by accident.",
)
async def run_d_10_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    await _seed(ctx, 5, [TOKEN_A])
    await common.configure(ctx, [("LocalAuthListCtrlr", "Enabled", "false")])
    ctx.check(
        "D10: setup: the local list is disabled",
        not ctx.cp.auth.local_list.enabled,
        f"enabled={ctx.cp.auth.local_list.enabled}",
    )
    ctx.check_equal("D10: GetLocalListVersion returns 0 while the local list is disabled", await _version(ctx), 0)
