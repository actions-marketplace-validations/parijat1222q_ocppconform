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


def station_config(config) -> ChargePoint21Config:
    """The configured station, as the 2.1 station class.

    A configuration file describes the station, not the subprotocol, so the 2.1 runner builds
    its station from the same settings the 2.0.1 runner does; only the subprotocol differs.
    """
    base = config.cp_config()
    return ChargePoint21Config(
        **{field.name: getattr(base, field.name) for field in fields(ChargePoint21Config)}
    )


def csms_config(config) -> Csms21Config:
    """The configured CSMS, as the 2.1 CSMS class, for the same reason."""
    base = config.csms_config()
    return Csms21Config(**{field.name: getattr(base, field.name) for field in fields(Csms21Config)})


class SuiteRunner21(SuiteRunner):
    """The 2.0.1 runner against a 2.1 station and a 2.1 CSMS."""

    cp_class = ReferenceChargePoint21
    csms_class = MockCSMS21

    ocpp_version = "2.1"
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
