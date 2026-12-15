"""OCPP 2.0.1 Edition 4 block A - security, the ISO 15118 certificate cases.

Edition 4 added TC_A_12_CS to 2.0.1, so this module is its home and the 2.1 list
reuses the body below. The case is small on the wire but it turns on one detail
that is easy to get wrong: a V2G certificate signing request is an elliptic curve
request, and when the station has a SECC id the common name carries it.
"""

from __future__ import annotations

from pathlib import Path

from .. import tls, x509
from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

BLOCK = "A"
DOC = "OCPP 2.0.1 Part 6, Edition 4 (2025-12-03)"


def _reported_secc_ids(ctx: CaseContext) -> list[str]:
    """The ISO15118Ctrlr.SeccId values the station put in its own report."""
    found: list[str] = []
    for frame in ctx.cp_calls("NotifyReport"):
        for entry in (frame.payload or {}).get("reportData") or []:
            variable = entry.get("variable") or {}
            if variable.get("name") == "SeccId":
                found.append(str(entry.get("variableAttribute", [{}])[0].get("value") or entry.get("value") or ""))
            elif entry.get("variableName") == "SeccId":
                found.append(str(entry.get("variableValue") or ""))
    return [value for value in found if value]


async def run_a_12_cs(ctx: CaseContext) -> None:
    """Memory state RenewV2GChargingStationCertificate, executed once."""
    await common.booted(ctx)
    report = await ctx.send("GetBaseReport", {"requestId": 12, "reportBase": "FullInventory"})
    ctx.check_equal("A12: the station accepts a FullInventory report request", report.get("status"), "Accepted")
    await ctx.settle(0.5)
    secc_ids = _reported_secc_ids(ctx)
    ctx.check(
        "A12: the station reports its ISO15118Ctrlr.SeccId in the report",
        bool(secc_ids),
        f"seccIds={secc_ids} reports={len(ctx.cp_calls('NotifyReport'))}",
    )
    secc_id = secc_ids[0] if secc_ids else ""

    trigger = await ctx.send("TriggerMessage", {"requestedMessage": "SignV2GCertificate"})
    ctx.check_equal("A12: TriggerMessageResponse.status is Accepted", trigger.get("status"), "Accepted")
    await ctx.settle(0.4)

    requests = ctx.cp_calls("SignCertificate")
    ctx.check(
        "A12: a SignCertificateRequest follows with certificateType V2GCertificate",
        bool(requests) and (requests[-1].payload or {}).get("certificateType") == "V2GCertificate",
        f"SignCertificateRequests={[f.payload for f in requests]}",
    )
    if not requests:
        return
    payload = requests[-1].payload or {}
    ctx.check_schema("SignCertificateRequest", payload, label="A12: the SignCertificateRequest matches the 2.0.1 schema")
    try:
        csr = x509.csr_in(payload.get("csr") or "")
    except x509.X509Error as exc:
        ctx.fail("A12: the csr field holds a PEM certificate signing request", str(exc))
        return
    ctx.check("A12: the csr field holds a PEM certificate signing request", True)
    ctx.check(
        "A12: the CSR key is elliptic curve, at least 256 bits",
        csr.key_type == "EC" and csr.key_bits >= 256,
        f"key is {csr.key_type} {csr.key_bits} bits",
    )
    ctx.check_equal("A12: the CSR names the SECC id in its common name", csr.common_name, secc_id)

    chain = (tls.CERT_DIR / "chain-valid.pem").read_text(encoding="utf-8")
    signed = await ctx.send(
        "CertificateSigned", {"certificateChain": chain, "certificateType": "V2GCertificate"}
    )
    ctx.check_equal("A12: CertificateSignedResponse.status is Accepted", signed.get("status"), "Accepted")
    installed = ctx.cp.installed.get("V2GCertificate") or []
    ctx.check(
        "A12: the station keeps the renewed certificate as a V2G certificate",
        bool(installed),
        f"V2GCertificate={[cert.common_name for cert in installed]}",
    )


@case(
    id="TC_A_12_CS",
    block=BLOCK,
    title="Update Charging Station Certificate by request of CSMS - Success - V2G Certificate",
    part6=f"{DOC}, TC_A_12_CS",
    purpose="The station renews its V2G certificate: a SECC id in the CSR, then a chain it accepts.",
    requirements="A02.FR.02, A02.FR.03, A02.FR.06, A02.FR.13, A02.FR.15, F06.FR.04, F06.FR.05, F06.FR.10",
    preconditions="the station reports ISO15118Ctrlr.SeccId",
    assertions=(
        "the station reports its ISO15118Ctrlr.SeccId in the report",
        "TriggerMessageResponse.status is Accepted",
        "a SignCertificateRequest follows with certificateType V2GCertificate",
        "the CSR key is elliptic curve, at least 256 bits",
        "the CSR names the SECC id in its common name",
        "CertificateSignedResponse.status is Accepted",
        "the station keeps the renewed certificate as a V2G certificate",
    ),
    fault=FaultSpec(
        name="v2g_csr_without_secc_id",
        description="Answers a V2G certificate request with the station CSR instead of one naming the SECC id.",
        expected_case="TC_A_12_CS",
        expected_check="A12: the CSR names the SECC id in its common name",
    ),
    notes="The reference station has one SECC id, so the document's repeat over every reported seccId runs once.",
)
async def tc_a_12_cs(ctx: CaseContext) -> None:
    await run_a_12_cs(ctx)
