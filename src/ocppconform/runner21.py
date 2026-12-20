"""Running the OCPP 2.1 cases.

The runner, the checks, the report and the JUnit file are the same as for 2.0.1;
only the station and the CSMS peer differ, so this module names those two classes
and nothing else.
"""

from __future__ import annotations

from dataclasses import fields

from . import coverage21
from .case import Case
from .cp21 import ChargePoint21Config, ReferenceChargePoint21
from .csms21 import Csms21Config, MockCSMS21
from .runner import SuiteRunner
from .schema import SCHEMA21_DIR


def station_config(config) -> ChargePoint21Config:
    """The configured station, as the 2.1 station class.

    A configuration file describes the station, not the subprotocol, so the 2.1 runner builds
    its station from the same settings the 2.0.1 runner does; only the subprotocol differs.
    """
    base = config.cp_config()
    # The subprotocol belongs to the 2.1 station class, not to the configuration file: copying the
    # 2.0.1 value over it would make a 2.1 run behave as a 2.0.1 station.
    values = {
        field.name: getattr(base, field.name)
        for field in fields(ChargePoint21Config)
        if field.name != "subprotocol"
    }
    return ChargePoint21Config(**values)


def csms_config(config) -> Csms21Config:
    """The configured CSMS, as the 2.1 CSMS class, for the same reason."""
    base = config.csms_config()
    values = {
        field.name: getattr(base, field.name)
        for field in fields(Csms21Config)
        if field.name != "subprotocols"
    }
    return Csms21Config(**values)


class SuiteRunner21(SuiteRunner):
    """The 2.0.1 runner against a 2.1 station and a 2.1 CSMS."""

    cp_class = ReferenceChargePoint21
    csms_class = MockCSMS21

    ocpp_version = "2.1"
    schema_directory = SCHEMA21_DIR
    #: The 2.1 cases check every message their body carried themselves, at the end of the
    #: body (``cases21/_schema_checks.py``), so the runner does not sweep them again.
    payload_sweep = False
    part6_document = coverage21.DOCUMENT

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("cp_config", ChargePoint21Config())
        kwargs.setdefault("csms_config", Csms21Config())
        super().__init__(**kwargs)

    def _coverage(self) -> dict:
        return coverage21.build([case.id for case in register_all()])


def register_all() -> list[Case]:
    from . import cases21

    return cases21.all_cases21()
