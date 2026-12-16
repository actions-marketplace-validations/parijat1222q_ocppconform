"""Case registry.  Cases are grouped by Part 6 block, then by table number."""

from __future__ import annotations

from ..case import CASES, Case
from . import (  # noqa: F401  (imported for their registration side effect)
    a_edition4,
    a_security,
    b_provisioning,
    c_authorization,
    c_edition4,
    d_local_list,
    e_edition4,
    e_transactions,
    f_remote_control,
    g_availability,
    h_reservation,
    i_tariff,
    j_meter_values,
    k_charging_profiles,
    k_edition4,
    l_firmware,
    m_certificates,
    m_edition4,
    n_diagnostics,
    n_monitoring,
    o_display,
    p_custom_data,
    p_data_transfer,
    shared_core,
)

BLOCK_TITLES = {
    "A": "A - Security",
    "B": "B - Provisioning",
    "C": "C - Authorization",
    "D": "D - Local Authorization List Management",
    "E": "E - Transactions",
    "F": "F - Remote Control",
    "G": "G - Availability",
    "X": "X - extensions (not Part 6 cases)",
}


def _table_number(case: Case) -> int:
    digits = "".join(ch for ch in case.table if ch.isdigit())
    return int(digits) if digits else 9999


def all_cases() -> list[Case]:
    return sorted(CASES, key=lambda case: (case.block or "Z", _table_number(case), case.id))


def find(case_ids: list[str]) -> list[Case]:
    cases = {case.id: case for case in all_cases()}
    missing = [cid for cid in case_ids if cid not in cases]
    if missing:
        raise KeyError(f"unknown case id(s): {', '.join(missing)}")
    return [cases[cid] for cid in case_ids]


def by_block() -> dict[str, list[Case]]:
    out: dict[str, list[Case]] = {}
    for case in all_cases():
        out.setdefault(case.block or "?", []).append(case)
    return out
