"""OCPP 2.1 block A - Security (charge-point side), first cases.

The 2.1 document keeps the 2.0.1 security expectations for basic authentication and
TLS, so these cases drive the same reference station behaviour and assert the same
things. Where the 2.1 document adds a case that 2.0.1 does not have, it is added
here rather than borrowed.
"""

from __future__ import annotations

from ..cases import _common as common
from ..case import CaseContext
from ..faults import FaultSpec
from . import case21

BLOCK = "A"


@case21(
    id="TC_A_01_CS",
    block=BLOCK,
    title="Basic Authentication - Valid username/password combination",
    purpose="A security profile 1 charging station authenticates the WebSocket upgrade with HTTP Basic credentials.",
    requirements="A00.FR.202, A00.FR.203, A00.FR.204, A00.FR.205, A00.FR.301, A00.FR.302, A00.FR.304",
    preconditions="SecurityCtrlr.BasicAuthPassword configured, security profile 1",
    assertions=(
        "the upgrade request carries an Authorization header using the Basic scheme",
        "Authorization username equals the identity in the URL",
        "BasicAuthPassword is 16 to 40 characters",
        "BasicAuthPassword uses only allowed characters",
    ),
    fault=FaultSpec(
        name="basic_auth_wrong_username",
        description="Connects with an HTTP Basic username that is not the charging station identity in the URL.",
        expected_case="TC_A_01_CS",
        expected_check="Authorization username equals the identity in the URL",
    ),
)
async def tc_a_01_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    session = ctx.csms.session
    if session is None:
        ctx.fail("the charging station connected", "no session")
        return
    auth = session.basic_auth
    ctx.check(
        "the upgrade request carries a Basic Authorization header",
        auth.present and auth.scheme_ok,
        f"Authorization header was {auth.raw!r}",
    )
    ctx.check_equal("Authorization username equals the identity in the URL", auth.username, session.identity)
    ctx.check(
        "BasicAuthPassword is 16 to 40 characters",
        auth.password_length_ok,
        f"password length was {len(auth.password or '')}",
    )
    ctx.check(
        "BasicAuthPassword uses only allowed characters",
        auth.charset_ok,
        "password contains characters outside the identifierString set",
    )
