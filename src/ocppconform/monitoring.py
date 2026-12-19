"""Variable monitoring on the charge point: the monitors, and the reports about them.

OCPP 2.0.1 lets the CSMS put a monitor on any device-model variable. A monitor
watches one variable and has a type that says what it watches for: a value above
or below a threshold, a change of at least a delta, or a periodic sample. When it
fires, the station reports a NotifyEvent with trigger Alerting (or Periodic).

This module is the store: which monitors exist, what a report has to contain, and
what the three monitoring base settings do to the set. The station keeps one of
these and the cases read it, so a report case can check both the message and the
station's own idea of its monitors.

The three bases are the document's own words: All keeps every monitor,
FactoryDefault keeps the preconfigured and hard-wired ones, and HardWiredOnly
drops everything the station was not born with.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from .device_model import Component

#: The monitor types, grouped the way the report's monitoringCriteria groups them.
THRESHOLD_TYPES = ("UpperThreshold", "LowerThreshold")
DELTA_TYPES = ("Delta", "TargetDeltaAbsolute", "TargetDeltaRelative")
PERIODIC_TYPES = ("Periodic", "PeriodicClockAligned")

CRITERIA_TYPES = {
    "ThresholdMonitoring": THRESHOLD_TYPES,
    "DeltaMonitoring": DELTA_TYPES,
    "PeriodicMonitoring": PERIODIC_TYPES,
}

#: Monitor config values, from the message set.
HARD_WIRED = "HardWired"
PRECONFIGURED = "Preconfigured"
CUSTOM = "Custom"

BASES = ("All", "FactoryDefault", "HardWiredOnly")

#: 2.1 asks each reported monitor to say what kind it is. It is not something the
#: CSMS sets (SetMonitoringData carries no such field), it follows from how the
#: monitor came to exist, which is what ``config`` already records.
EVENT_NOTIFICATION_TYPE = {
    HARD_WIRED: "HardWiredMonitor",
    PRECONFIGURED: "PreconfiguredMonitor",
    CUSTOM: "CustomMonitor",
}


@dataclass
class VariableMonitor:
    id: int
    component: Component
    variable: str
    type: str
    severity: int
    value: float
    config: str = CUSTOM
    #: 2.1 requires eventNotificationType on every reported monitor; 2.0.1 has no
    #: such field and rejects it. The station sets this per protocol.
    event_notification: bool = False

    def to_json(self) -> dict:
        # ``config`` is not in either document's VariableMonitoringType: it is the
        # station's own bookkeeping, and sending it is a schema violation in 2.0.1
        # and 2.1 alike.
        monitor = {
            "id": self.id,
            "transaction": False,
            "value": self.value,
            "type": self.type,
            "severity": self.severity,
        }
        if self.event_notification:
            monitor["eventNotificationType"] = EVENT_NOTIFICATION_TYPE.get(self.config, "CustomMonitor")
        return {
            "component": self.component.to_json(),
            "variable": {"name": self.variable},
            "variableMonitoring": [monitor],
        }


def _same_component(wanted: Component, actual: Component) -> bool:
    return (
        wanted.name == actual.name
        and (wanted.evse_id is None or wanted.evse_id == actual.evse_id)
        and (wanted.connector_id is None or wanted.connector_id == actual.connector_id)
    )


@dataclass
class MonitorStore:
    """Every monitor the station holds, plus the level and base that apply to them."""

    monitors: dict[int, VariableMonitor] = field(default_factory=dict)
    #: The monitors the station was born with, so FactoryDefault can restore them.
    factory: dict[int, VariableMonitor] = field(default_factory=dict)
    next_id: int = 1
    #: MonitoringCtrlr.ActiveMonitoringLevel: an event whose severity is above this
    #: level is reported, and one at or below it is not.
    level: int = 0
    base: str = "All"
    #: Whether a reported monitor carries eventNotificationType. The 2.1 station
    #: turns this on; 2.0.1 leaves it off because its schema has no such field.
    event_notification: bool = False

    # ------------------------------------------------------------------ writes
    def add(
        self,
        component: Component,
        variable: str,
        type: str,
        value: float,
        severity: int = 5,
        config: str = CUSTOM,
        monitor_id: int | None = None,
    ) -> VariableMonitor:
        if monitor_id is None:
            monitor_id = self.next_id
        self.next_id = max(self.next_id, monitor_id + 1)
        monitor = VariableMonitor(
            id=monitor_id,
            component=component,
            variable=variable,
            type=type,
            severity=severity,
            value=value,
            config=config,
            event_notification=self.event_notification,
        )
        self.monitors[monitor.id] = monitor
        return monitor

    def remove(self, monitor_id: int) -> VariableMonitor | None:
        return self.monitors.pop(monitor_id, None)

    def snapshot_factory(self) -> None:
        """Remember the monitors the station was born with (N04.FR.15)."""
        self.factory = {
            monitor_id: replace(monitor) for monitor_id, monitor in self.monitors.items() if monitor.config != CUSTOM
        }

    def apply_base(self, base: str, on=None) -> None:
        """Select a monitoring base: the monitors outside it are removed (N03.FR.05).

        FactoryDefault also puts back the monitors it keeps as they were configured,
        so a monitor the CSMS changed comes back with its original value and severity.
        """
        switch = on or (lambda name: False)
        self.base = base
        if base == "All":
            return
        keep = {HARD_WIRED} if base == "HardWiredOnly" else {HARD_WIRED, PRECONFIGURED}
        for monitor_id in [key for key, monitor in self.monitors.items() if monitor.config not in keep]:
            del self.monitors[monitor_id]
        if switch("factory_default_keeps_modified"):
            return
        for monitor_id, original in self.factory.items():
            if original.config in keep:
                self.monitors[monitor_id] = replace(original)

    def for_variable(self, component: Component, variable: str) -> list[VariableMonitor]:
        return [
            monitor
            for monitor in self.monitors.values()
            if monitor.variable == variable and _same_component(component, monitor.component)
        ]

    # ----------------------------------------------------------------- reports
    def select(self, criteria: list[str] | None, component_variables: list[dict] | None) -> list[VariableMonitor]:
        """The monitors a GetMonitoringReportRequest asks for (N02.FR.03 to N02.FR.11)."""
        wanted_types: tuple[str, ...] = ()
        for criterion in criteria or []:
            wanted_types += CRITERIA_TYPES.get(criterion, ())
        chosen = [
            monitor
            for monitor in self.monitors.values()
            if not wanted_types or monitor.type in wanted_types
        ]
        if component_variables:
            selected: list[VariableMonitor] = []
            for entry in component_variables:
                component = _component_from_json(entry.get("component") or {})
                variable = (entry.get("variable") or {}).get("name")
                for monitor in chosen:
                    if not _same_component(component, monitor.component):
                        continue
                    if variable is not None and monitor.variable != variable:
                        continue
                    if monitor not in selected:
                        selected.append(monitor)
            chosen = selected
        return sorted(chosen, key=lambda monitor: monitor.id)


def _component_from_json(data: dict) -> Component:
    evse = data.get("evse") or {}
    return Component(
        name=data.get("name", ""),
        evse_id=evse.get("id"),
        connector_id=evse.get("connectorId"),
        instance=data.get("instance"),
    )


def default_monitors(connectors: tuple[tuple[int, int], ...]) -> MonitorStore:
    """The monitors a station is born with: it watches its own availability.

    These are Preconfigured, so selecting FactoryDefault keeps them and
    HardWiredOnly drops them, which is the difference TC_N_06_CS turns on.
    """
    store = MonitorStore()
    store.add(Component("ChargingStation"), "AvailabilityState", "Delta", 1, severity=5, config=PRECONFIGURED)
    for evse_id in sorted({evse for evse, _connector in connectors}):
        store.add(Component("EVSE", evse_id), "AvailabilityState", "Delta", 1, severity=5, config=PRECONFIGURED)
    store.snapshot_factory()
    return store
