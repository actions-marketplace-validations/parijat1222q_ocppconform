"""Running the OCPP 2.1 cases.

The runner, the checks, the report and the JUnit file are the same as for 2.0.1;
only the station and the CSMS peer differ, so this module names those two classes
and nothing else.
"""

from __future__ import annotations

from .case import Case
from .cp21 import ChargePoint21Config, ReferenceChargePoint21
from .csms21 import Csms21Config, MockCSMS21
from .runner import SuiteRunner


class SuiteRunner21(SuiteRunner):
    """The 2.0.1 runner against a 2.1 station and a 2.1 CSMS."""

    cp_class = ReferenceChargePoint21
    csms_class = MockCSMS21

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("cp_config", ChargePoint21Config())
        kwargs.setdefault("csms_config", Csms21Config())
        super().__init__(**kwargs)


def register_all() -> list[Case]:
    from . import cases21

    return cases21.all_cases21()
