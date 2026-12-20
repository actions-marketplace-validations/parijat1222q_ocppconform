"""Part 6 block N - Diagnostics (charge-point side).

Log uploads (GetLog + LogStatusNotification) and the customer information
message (CustomerInformation, with report and clear flags)
NotifyCustomerInformation).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..case import CaseContext, case
from ..faults import FaultSpec
from . import _common as common

CERT_DIR = Path(__file__).resolve().parent.parent / "certs"

BLOCK = "N"
DOC = "Part 6 (2023-06-30)"


def _n(case_id, table, title, purpose, requirements, assertions, fault, *, configure=None, preconditions="", notes="",
       skips_payload_check=False):
    return case(
        id=case_id,
        block=BLOCK,
        table=table,
        title=title,
        part6=f"{DOC} {table}, {case_id}",
        purpose=purpose,
        requirements=requirements,
        preconditions=preconditions,
        assertions=assertions,
        fault=fault,
        configure=configure,
        notes=notes,
        skips_payload_check=skips_payload_check,
    )


def _fault(case_id: str, name: str, description: str, check: str) -> FaultSpec:
    return FaultSpec(name=name, description=description, expected_case=case_id, expected_check=check)


def _force(ctx: CaseContext, *names: str) -> None:
    from ..faults import Faults

    ctx.cp.faults = Faults(names=frozenset(set(names) | set(ctx.cp.faults.names)))


def _log_statuses(ctx: CaseContext) -> list[tuple]:
    return [(f.payload.get("status"), f.payload.get("requestId")) for f in ctx.cp_calls("LogStatusNotification")]


#: Said in the description of every case that clears customer information. The document's
#: cases ask for the clear, so the suite does it, but on a real station it removes records an
#: operator may care about and nothing in the run restores them.
NOTE = (
    " The request sets clear true, so on a station that stores customer records this deletes "
    "them, and nothing in the suite puts them back."
)


def _customer(ctx: CaseContext) -> list[dict]:
    return [f.payload or {} for f in ctx.cp_calls("NotifyCustomerInformation")]


async def _get_log(ctx: CaseContext, log_type: str, request_id: int = 1) -> dict:
    return await ctx.send(
        "GetLog",
        {"logType": log_type, "requestId": request_id, "log": {"remoteLocation": "ftp://logs.example/CP001"}},
    )


async def _started_history(ctx: CaseContext) -> None:
    """One finished transaction, so the station has customer data to report."""
    await common.booted(ctx)
    await common.energy_transfer_started(ctx)
    await common.stop_authorized(ctx)
    await ctx.settle(0.3)


@_n(
    "TC_N_25_CS", "Table 219", "Retrieve Log Information - Diagnostics Log - Success",
    "A diagnostics log upload reports Uploading then Uploaded with the request id.",
    "N01.FR.01, N01.FR.02, N01.FR.04, N01.FR.07, N01.FR.08, N01.FR.09, N01.FR.13",
    ("GetLogResponse status is Accepted with a filename", "LogStatusNotification reports Uploading then Uploaded for that requestId"),
    _fault("TC_N_25_CS", "log_upload_never_reports", "Accepts the log request but never reports the upload.",
           "LogStatusNotification reports Uploading then Uploaded for that requestId"),
)
async def tc_n_25_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _get_log(ctx, "DiagnosticsLog", 7)
    ctx.check_equal("GetLogResponse status is Accepted with a filename", response.get("status"), "Accepted")
    ctx.check("GetLogResponse status is Accepted with a filename", bool(response.get("filename")), f"response={response}")
    await ctx.settle(1.0)
    statuses = _log_statuses(ctx)
    ctx.check(
        "LogStatusNotification reports Uploading then Uploaded for that requestId",
        [s for s, _ in statuses][:2] == ["Uploading", "Uploaded"] and all(rid == 7 for _, rid in statuses),
        f"statuses={statuses}",
    )


@_n(
    "TC_N_26_CS", "Table 220", "Retrieve Log Information - Diagnostics Log - Upload failed",
    "A failed upload is reported with one of the failure statuses.",
    "N01.FR.01, N01.FR.02, N01.FR.04, N01.FR.07, N01.FR.08, N01.FR.10, N01.FR.13",
    ("LogStatusNotification reports Uploading", "then UploadFailure, BadMessage, NotSupportedOperation or PermissionDenied"),
    _fault("TC_N_26_CS", "log_upload_failure_hidden", "Reports Uploaded although the upload failed.",
           "then UploadFailure, BadMessage, NotSupportedOperation or PermissionDenied"),
)
async def tc_n_26_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _force(ctx, "log_upload_failed")
    await _get_log(ctx, "DiagnosticsLog", 8)
    await ctx.settle(1.0)
    statuses = [s for s, _ in _log_statuses(ctx)]
    ctx.check("LogStatusNotification reports Uploading", "Uploading" in statuses, f"statuses={statuses}")
    ctx.check_in(
        "then UploadFailure, BadMessage, NotSupportedOperation or PermissionDenied",
        statuses[-1] if statuses else None,
        ("UploadFailure", "BadMessage", "NotSupportedOperation", "PermissionDenied"),
    )
    if ctx.part6_edition >= 4:
        # Edition 4 turns the retry count into an assertion: the Uploading notification and the
        # final failure notification are each sent exactly 1 or 4 times for the requestId.
        # Edition 3 only said in a note that the station retries three times.
        final = statuses[-1] if statuses else "UploadFailure"
        counts = {status: sum(1 for sent in statuses if sent == status) for status in ("Uploading", final)}
        ctx.check(
            "N26: Uploading and the final failure are each sent exactly 1 or 4 times",
            all(count in (1, 4) for count in counts.values()),
            f"counts={counts} statuses={statuses}",
        )


@_n(
    "TC_N_35_CS", "Table 227", "Retrieve Log Information - Security Log - Success",
    "A security log upload reports Uploading then Uploaded.",
    "N01.FR.01, N01.FR.02, N01.FR.03, N01.FR.07, N01.FR.08, N01.FR.09, N01.FR.13",
    ("GetLogResponse status is Accepted", "LogStatusNotification reports Uploading then Uploaded for that requestId"),
    _fault("TC_N_35_CS", "security_log_upload_never_reports", "Never reports the security log upload.",
           "LogStatusNotification reports Uploading then Uploaded for that requestId"),
)
async def tc_n_35_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _get_log(ctx, "SecurityLog", 9)
    ctx.check_equal("GetLogResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    statuses = _log_statuses(ctx)
    ctx.check(
        "LogStatusNotification reports Uploading then Uploaded for that requestId",
        [s for s, _ in statuses][:2] == ["Uploading", "Uploaded"] and all(rid == 9 for _, rid in statuses),
        f"statuses={statuses}",
    )


@_n(
    "TC_N_36_CS", "Table 228", "Retrieve Log Information - Second Request",
    "A second log request while one is uploading cancels the first.",
    "N01.FR.01, N01.FR.02, N01.FR.03, N01.FR.07, N01.FR.08, N01.FR.09, N01.FR.12, N01.FR.13",
    ("the second GetLogResponse status is AcceptedCanceled", "LogStatusNotification reports AcceptedCanceled for the first requestId"),
    _fault("TC_N_36_CS", "second_log_request_not_canceled", "Starts a second upload without cancelling the first.",
           "the second GetLogResponse status is AcceptedCanceled"),
)
async def tc_n_36_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    _force(ctx, "log_upload_slow")
    await _get_log(ctx, "DiagnosticsLog", 11)
    second = await _get_log(ctx, "DiagnosticsLog", 12)
    ctx.check_equal("the second GetLogResponse status is AcceptedCanceled", second.get("status"), "AcceptedCanceled")
    await ctx.settle(1.0)
    statuses = _log_statuses(ctx)
    ctx.check(
        "LogStatusNotification reports AcceptedCanceled for the first requestId",
        any(status == "AcceptedCanceled" and rid == 11 for status, rid in statuses),
        f"statuses={statuses}",
    )
    if ctx.part6_edition >= 4:
        # Edition 4 numbers the two requests: the second upload reports Uploading and Uploaded
        # with its own requestId, not the cancelled one. Edition 3 said only "Same Id as the
        # GetLogRequest" and the case checked the cancellation alone.
        # The upload is slow by design, so the case waits for it to finish rather than
        # reading a window that may end before the last notification.
        await ctx.wait_until(
            lambda: any(status == "Uploaded" and rid == 12 for status, rid in _log_statuses(ctx)),
            timeout=10.0,
        )
        statuses = _log_statuses(ctx)
        ctx.check(
            "N36: the second upload reports Uploading and Uploaded for its own requestId",
            any(status == "Uploading" and rid == 12 for status, rid in statuses)
            and any(status == "Uploaded" and rid == 12 for status, rid in statuses),
            f"statuses={statuses}",
        )


@_n(
    "TC_N_27_CS", "Table 221", "Get Customer Information - Accepted + data",
    "The station reports the customer data it holds for the idToken.",
    "N09.FR.02, N09.FR.05",
    ("CustomerInformationResponse status is Accepted", "NotifyCustomerInformationRequest carries data"),
    _fault("TC_N_27_CS", "customer_information_empty", "Reports no data although the station has some.",
           "NotifyCustomerInformationRequest carries data"),
    preconditions="A transaction has taken place",
)
async def tc_n_27_cs(ctx: CaseContext) -> None:
    await _started_history(ctx)
    response = await ctx.send(
        "CustomerInformation",
        {"requestId": 1, "report": True, "clear": False, "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}},
    )
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    notes = _customer(ctx)
    ctx.check(
        "NotifyCustomerInformationRequest carries data",
        bool(notes) and bool(notes[-1].get("data")),
        f"notifications={notes}",
    )


@_n(
    "TC_N_28_CS", "Table 222", "Get Customer Information - Accepted + no data",
    "With nothing stored the station still reports, with tbc not true and no data: Table 222's "
    "post-scenario validation is that a message is sent indicating no data was found.",
    "N09.FR.02, N09.FR.06",
    ("CustomerInformationResponse status is Accepted",
     "NotifyCustomerInformationRequest has tbc not true",
     "NotifyCustomerInformationRequest carries no data"),
    _fault("TC_N_28_CS", "no_data_notification_missing", "Sends no notification when there is no data.",
           "NotifyCustomerInformationRequest has tbc not true"),
)
async def tc_n_28_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await ctx.send(
        "CustomerInformation",
        {"requestId": 2, "report": True, "clear": False, "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}},
    )
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    notes = _customer(ctx)
    ctx.check(
        "NotifyCustomerInformationRequest has tbc not true",
        bool(notes) and notes[-1].get("tbc") is not True,
        f"notifications={notes}",
    )
    # Table 222's post-scenario validation: "A message is sent indicating that no data is
    # found". The case is titled "Accepted + no data", so a station that answers with the
    # customer's data has to fail it, and tbc alone cannot tell the two apart.
    ctx.check(
        "NotifyCustomerInformationRequest carries no data",
        bool(notes) and not notes[-1].get("data"),
        f"notifications={notes}",
    )


async def _clear(ctx: CaseContext, *, report: bool, request_id: int, token: str | None = None) -> dict:
    payload: dict = {"requestId": request_id, "report": report}
    if token is not None:
        payload["idToken"] = {"idToken": token, "type": "ISO14443"}
    payload["clear"] = True
    return await ctx.send("CustomerInformation", payload)


@_n(
    "TC_N_30_CS", "Table 223", "Clear Customer Information - Clear and report + data",
    "Clearing with report sends the data that is being removed." + NOTE,
    "N10.FR.01, N10.FR.03",
    ("CustomerInformationResponse status is Accepted", "NotifyCustomerInformationRequest carries the data that was cleared"),
    _fault("TC_N_30_CS", "clear_report_missing", "Clears the data without reporting what was removed.",
           "NotifyCustomerInformationRequest carries the data that was cleared"),
    preconditions="A transaction has taken place",
)
async def tc_n_30_cs(ctx: CaseContext) -> None:
    await _started_history(ctx)
    response = await _clear(ctx, report=True, request_id=3, token=ctx.cp.cfg.valid_id_token)
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    notes = _customer(ctx)
    ctx.check("NotifyCustomerInformationRequest carries the data that was cleared", bool(notes) and bool(notes[-1].get("data")),
              f"notifications={notes}")
    if ctx.part6_edition >= 4:
        # Edition 4 adds step 8's "tbc Not true" and the post-scenario "All report parts have
        # been received": the last part must say the report is complete.
        ctx.check(
            "N30: the last NotifyCustomerInformationRequest does not set tbc",
            bool(notes) and not notes[-1].get("tbc"),
            f"tbc values={[note.get('tbc') for note in notes]}",
        )


@_n(
    "TC_N_31_CS", "Table 224", "Clear Customer Information - Clear and report + no data",
    "Clearing with report and nothing stored still sends a message saying there is no data." + NOTE,
    "N10.FR.01, N10.FR.04",
    ("CustomerInformationResponse status is Accepted", "a NotifyCustomerInformationRequest is sent with no data"),
    _fault("TC_N_31_CS", "clear_no_data_notification_missing", "Sends nothing when there was no data to clear.",
           "a NotifyCustomerInformationRequest is sent with no data"),
)
async def tc_n_31_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    response = await _clear(ctx, report=True, request_id=4, token=ctx.cp.cfg.valid_id_token)
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    notes = _customer(ctx)
    ctx.check("a NotifyCustomerInformationRequest is sent with no data", bool(notes) and not notes[-1].get("data"),
              f"notifications={notes}")


@_n(
    "TC_N_32_CS", "Table 225", "Clear Customer Information - Clear and no report",
    "Clearing without report sends no notification." + NOTE,
    "N10.FR.01, N10.FR.06",
    ("CustomerInformationResponse status is Accepted", "no NotifyCustomerInformationRequest is sent"),
    _fault("TC_N_32_CS", "clear_without_report_notifies", "Reports data although report was false.",
           "no NotifyCustomerInformationRequest is sent"),
    preconditions="A transaction has taken place",
)
async def tc_n_32_cs(ctx: CaseContext) -> None:
    await _started_history(ctx)
    before = len(_customer(ctx))
    response = await _clear(ctx, report=False, request_id=5, token=ctx.cp.cfg.valid_id_token)
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    ctx.check("no NotifyCustomerInformationRequest is sent", len(_customer(ctx)) == before,
              f"notifications={_customer(ctx)[before:]}")


@_n(
    "TC_N_62_CS", "Table 226", "Clear Customer Information - Clear and report - customerIdentifier",
    "Clearing by customerIdentifier reports the data and leaves nothing to report afterwards." + NOTE,
    "N10.FR.01, N10.FR.03",
    ("CustomerInformationResponse status is Accepted", "the report carries data",
     "a later CustomerInformation request reports no data"),
    _fault("TC_N_62_CS", "clear_keeps_data", "Answers Accepted but keeps the customer data.",
           "a later CustomerInformation request reports no data"),
    preconditions="A transaction has taken place",
)
async def tc_n_62_cs(ctx: CaseContext) -> None:
    await _started_history(ctx)
    response = await ctx.send(
        "CustomerInformation",
        {"requestId": 6, "report": True, "clear": True, "customerIdentifier": ctx.cp.cfg.valid_id_token},
    )
    ctx.check_equal("CustomerInformationResponse status is Accepted", response.get("status"), "Accepted")
    await ctx.settle(1.0)
    notes = _customer(ctx)
    ctx.check("the report carries data", bool(notes) and bool(notes[-1].get("data")), f"notifications={notes}")
    after = await ctx.send(
        "CustomerInformation",
        {"requestId": 7, "report": True, "clear": False, "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}},
    )
    await ctx.settle(1.0)
    ctx.check_equal("a later CustomerInformation request reports no data", after.get("status"), "Accepted")
    latest = _customer(ctx)[-1]
    ctx.check("a later CustomerInformation request reports no data", not latest.get("data"), f"notification={latest}")


async def run_n_63_cs(ctx: CaseContext) -> None:
    """Clear Customer Information - Clear and report - customerCertificate (2.1 only).

    The request names the customer by ``customerCertificate``. That field is in the OCPP 2.1
    message set and in ``part21_inventory.json``, and it is not in the vendored OCPP 2.0.1
    FINAL schema set or in ``part6_inventory.json``, so the case cannot run against a real
    2.0.1 station: it would be answered FormationViolation. It is registered in the 2.1 list
    only. If an Edition 4 schema set is ever vendored for 2.0.1 and it carries the field, the
    case returns to the 2.0.1 list as it stands.

    The request sets clear true, so on a station that stores customer records this deletes
    them, and nothing in the suite puts them back.
    """
    await common.booted(ctx)
    for certificate_type, name in (("V2GRootCertificate", "root-ca-1"), ("MORootCertificate", "mo-root")):
        response = await ctx.send(
            "InstallCertificate",
            {"certificateType": certificate_type, "certificate": (CERT_DIR / f"{name}.pem").read_text(encoding="utf-8")},
        )
        ctx.check_equal(f"setup: the {certificate_type} is installed", response.get("status"), "Accepted")
    ctx.check_equal(
        "setup: the station holds the contract certificate",
        ctx.cp.install_contract_certificate((CERT_DIR / "contract-cert-valid.pem").read_text(encoding="utf-8")),
        "Accepted",
    )
    hash_data = ctx.cp.contract_certificate_hash_data()[0]
    # One action carries both flags: report says what the station holds, clear removes it.
    first = await ctx.send(
        "CustomerInformation",
        {"requestId": 6301, "report": True, "clear": True, "customerCertificate": hash_data},
    )
    ctx.check_equal("N63: CustomerInformationResponse.status is Accepted", first.get("status"), "Accepted")
    await ctx.settle(0.3)
    first_reports = [payload for payload in _customer(ctx) if payload.get("requestId") == 6301]
    ctx.check(
        "N63: the first report carries the certificate data",
        any(payload.get("data") for payload in first_reports),
        f"reports={first_reports}",
    )
    second = await ctx.send(
        "CustomerInformation",
        {"requestId": 6302, "report": True, "clear": False, "customerCertificate": hash_data},
    )
    ctx.check_equal("N63: the second CustomerInformationResponse.status is Accepted", second.get("status"), "Accepted")
    await ctx.settle(0.3)
    second_reports = [payload for payload in _customer(ctx) if payload.get("requestId") == 6302]
    ctx.check(
        "N63: the second report carries no data",
        bool(second_reports) and all(not payload.get("data") for payload in second_reports),
        f"reports={second_reports}",
    )


@_n(
    "TC_N_29_CS", "Table 380", "Get Customer Information - Not Accepted",
    "A station that cannot process customer information requests answers Rejected, which is the status "
    "N09.FR.03 names and the one Table 380 has the OCTT answer.",
    "N09.FR.03",
    ("CustomerInformationResponse status is Rejected",),
    FaultSpec(
        name="customer_information_invalid_ignored",
        description="Answers Accepted although it cannot process the request.",
        expected_case="TC_N_29_CS",
        expected_check="CustomerInformationResponse status is Rejected",
        station_switch="customer_information_processed_anyway",
    ),
    configure=lambda config: replace(config, customer_information_supported=False),
    preconditions="the station is in a state where it cannot process customer information requests",
)
async def tc_n_29_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if getattr(ctx.cp.cfg, "customer_information_supported", True):
        ctx.skip(
            "the case needs a station that cannot process customer information; this one "
            "supports it, and a CSMS cannot take that capability away"
        )
    response = await ctx.send(
        "CustomerInformation",
        {"requestId": 29, "report": True, "clear": False, "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"}},
    )
    ctx.check_equal("CustomerInformationResponse status is Rejected", response.get("status"), "Rejected")


@_n(
    "TC_N_33_CS", "Table 227", "Clear Customer Information - Invalid",
    "A station that cannot process customer information requests answers a clear request Rejected, which "
    "is the status N10.FR.05 names.",
    "N10.FR.01, N10.FR.05",
    ("CustomerInformationResponse status is Rejected",),
    FaultSpec(
        name="clear_customer_information_invalid_ignored",
        description="Answers Accepted to a clear request it cannot process.",
        expected_case="TC_N_33_CS",
        expected_check="CustomerInformationResponse status is Rejected",
        station_switch="customer_information_processed_anyway",
    ),
    configure=lambda config: replace(config, customer_information_supported=False),
    preconditions="the station is in a state where it cannot process customer information requests",
)
async def tc_n_33_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if getattr(ctx.cp.cfg, "customer_information_supported", True):
        ctx.skip(
            "the case needs a station that cannot process customer information; this one "
            "supports it, and a CSMS cannot take that capability away"
        )
    response = await ctx.send(
        "CustomerInformation",
        {
            "requestId": 33,
            "report": True,
            "clear": True,
            "idToken": {"idToken": ctx.cp.cfg.valid_id_token, "type": "ISO14443"},
        },
    )
    ctx.check_equal("CustomerInformationResponse status is Rejected", response.get("status"), "Rejected")


@_n(
    "TC_N_34_CS", "Table 385", "Retrieve Log Information - Rejected",
    "With no log to upload the station rejects the request rather than accepting one it cannot serve.",
    "N01.FR.05",
    ("GetLogResponse status is Rejected",),
    FaultSpec(
        name="log_request_accepted_without_data",
        description="Accepts a log request although it has no log to upload.",
        expected_case="TC_N_34_CS",
        expected_check="GetLogResponse status is Rejected",
        station_switch="log_request_accepted_without_data",
    ),
    configure=lambda config: replace(config, log_upload_available=False),
    preconditions="no log information is available",
)
async def tc_n_34_cs(ctx: CaseContext) -> None:
    await common.booted(ctx)
    if getattr(ctx.cp.cfg, "log_upload_available", True):
        ctx.skip(
            "the case needs a station with no log to upload; this one has one, and a CSMS "
            "cannot take that capability away"
        )
    response = await _get_log(ctx, "DiagnosticsLog", request_id=34)
    ctx.check_equal("GetLogResponse status is Rejected", response.get("status"), "Rejected")
