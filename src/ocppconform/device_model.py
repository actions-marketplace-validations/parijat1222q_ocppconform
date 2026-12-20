"""The reference charge point's device model.

OCPP 2.0.1 moves almost all charge-point configuration into a component/variable
model, so the configuration cases (Part 6 block B) and the behaviour cases
(blocks C to G) both need one.  This module holds the model and the two
operations the CSMS can perform on it - ``GetVariables`` and ``SetVariables`` -
plus the base report, and it is also where the charge point reads the switches
that decide how it behaves (``TxStartPoint``, ``AuthEnabled``, ``OfflineThreshold``
and the rest).

The variable list is a working subset of the variables OCPP 2.0.1 defines.  It
covers the components and variables the implemented cases touch, including the
mandatory variables TC_B_53_CS asks for, with the data types, instances,
mutability, units, limits and value lists the specification gives them.  It is
not the complete variable set of a real product, and ``docs/COVERAGE.md`` says
so rather than implying completeness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

DATA_TYPES = (
    "string",
    "integer",
    "boolean",
    "dateTime",
    "decimal",
    "MemberList",
    "OptionList",
    "SequenceList",
)

#: Data types whose value is a list of names, and therefore need ``valuesList``.
LIST_TYPES = ("MemberList", "OptionList", "SequenceList")

CONNECTOR_STATUS_VALUES = "Available, Occupied, Reserved, Unavailable, Faulted"
MEASURANDS = (
    "Energy.Active.Import.Register, Energy.Active.Export.Register, Power.Active.Import, "
    "Current.Import, Voltage, Temperature, SoC, Frequency"
)


@dataclass(frozen=True)
class Component:
    """A component plus the instance that identifies it."""

    name: str
    evse_id: int | None = None
    connector_id: int | None = None
    #: 2.1 addresses some components by instance, such as NetworkConfiguration
    #: slots; 2.0.1 never sends one, so this stays None there.
    instance: str | None = None

    def to_json(self) -> dict:
        out: dict = {"name": self.name}
        if self.instance is not None:
            out["instance"] = self.instance
        if self.evse_id is not None:
            evse: dict = {"id": self.evse_id}
            if self.connector_id is not None:
                evse["connectorId"] = self.connector_id
            out["evse"] = evse
        return out

    @classmethod
    def from_json(cls, payload: dict | None) -> "Component":
        payload = payload or {}
        evse = payload.get("evse") or {}
        return cls(
            name=payload.get("name") or "",
            evse_id=evse.get("id"),
            connector_id=evse.get("connectorId"),
            instance=payload.get("instance"),
        )

    def describe(self) -> str:
        if self.instance is not None:
            return f"{self.name}[{self.instance}]"
        if self.evse_id is None:
            return self.name
        if self.connector_id is None:
            return f"{self.name}[evse {self.evse_id}]"
        return f"{self.name}[evse {self.evse_id} connector {self.connector_id}]"


@dataclass(frozen=True)
class VariableKey:
    component: Component
    variable: str
    instance: str | None = None


@dataclass
class VariableEntry:
    key: VariableKey
    data_type: str
    mutability: str  # ReadOnly | ReadWrite | WriteOnly
    values: dict[str, str] = field(default_factory=dict)  # attributeType -> value
    supports_monitoring: bool = False
    unit: str | None = None
    min_limit: int | None = None
    max_limit: int | None = None
    values_list: tuple[str, ...] = ()
    persistent: bool = True
    constant: bool = False

    def actual(self) -> str:
        return self.values.get("Actual", "")


ATTRIBUTE_TYPES = ("Actual", "Target", "MinSet", "MaxSet")


def value_matches(data_type: str, value) -> bool:
    """Whether ``value`` is a valid literal for ``data_type``."""
    if value is None:
        return False
    text = str(value)
    if data_type == "integer":
        try:
            int(text)
        except ValueError:
            return False
        return True
    if data_type == "decimal":
        try:
            float(text)
        except ValueError:
            return False
        return True
    if data_type == "boolean":
        return text.lower() in ("true", "false")
    if data_type == "dateTime":
        try:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return False
        return True
    if data_type in LIST_TYPES:
        return all(part.strip() for part in text.split(",")) if text else False
    return isinstance(value, str)


def normalise(data_type: str, value) -> str:
    if data_type == "boolean":
        return str(value).lower()
    return str(value)


def V(  # noqa: N802 - a compact table entry reads better than a long constructor
    component: str,
    variable: str,
    data_type: str,
    mutability: str,
    value: str,
    *,
    instance: str | None = None,
    unit: str | None = None,
    maximum: int | None = None,
    values: str | None = None,
    monitoring: bool = False,
    evse: int | None = None,
    connector: int | None = None,
) -> tuple:
    return (
        Component(component, evse, connector),
        variable,
        instance,
        data_type,
        mutability,
        value,
        unit,
        maximum,
        tuple(part.strip() for part in values.split(",")) if values else (),
        monitoring,
    )


#: One NetworkConfiguration component per connection slot, addressed by the
#: component's instance. OCPP 2.1 added the component instance; 2.0.1 has no such
#: component, so these entries only exist for a station configured with slots.
NETWORK_VARIABLES: tuple[tuple, ...] = (
    V("NetworkConfiguration", "OcppCsmsUrl", "string", "ReadWrite", "wss://csms.example.org/CP001"),
    V("NetworkConfiguration", "OcppVersion", "OptionList", "ReadWrite", "OCPP21", values="OCPP20,OCPP21"),
    V("NetworkConfiguration", "OcppTransport", "OptionList", "ReadWrite", "JSON", values="JSON"),
    V(
        "NetworkConfiguration",
        "OcppInterface",
        "OptionList",
        "ReadWrite",
        "Wired0",
        values="Wired0,Wired1,Wired2,Wired3,Wireless50,Wireless100,Wireless200,Wireless300",
    ),
    V("NetworkConfiguration", "MessageTimeout", "integer", "ReadWrite", "30", unit="s"),
    V("NetworkConfiguration", "SecurityProfile", "integer", "ReadWrite", "1", maximum=3),
    V("NetworkConfiguration", "Identity", "string", "ReadWrite", "CP001"),
    V("NetworkConfiguration", "BasicAuthPassword", "string", "WriteOnly", ""),
)

#: Station-level variables.  Covers the mandatory table of TC_B_53_CS.
DEFAULTS: tuple[tuple, ...] = (
    # ChargingStation
    V("ChargingStation", "Model", "string", "ReadOnly", "ReferenceCP"),
    V("ChargingStation", "VendorName", "string", "ReadOnly", "ocppconform"),
    V("ChargingStation", "SerialNumber", "string", "ReadOnly", "SN-0001"),
    V("ChargingStation", "FirmwareVersion", "string", "ReadOnly", "1.0.0"),
    V(
        "ChargingStation",
        "AvailabilityState",
        "OptionList",
        "ReadOnly",
        "Available",
        values=CONNECTOR_STATUS_VALUES,
        monitoring=True,
    ),
    V("ChargingStation", "Available", "boolean", "ReadOnly", "true"),
    V("ChargingStation", "SupplyPhases", "integer", "ReadOnly", "3"),
    # OCPP communication
    V("OCPPCommCtrlr", "HeartbeatInterval", "integer", "ReadWrite", "300", unit="s"),
    V("OCPPCommCtrlr", "OfflineThreshold", "integer", "ReadWrite", "300", unit="s", monitoring=True),
    V("OCPPCommCtrlr", "MessageAttempts", "integer", "ReadWrite", "3", instance="TransactionEvent"),
    V("OCPPCommCtrlr", "MessageAttemptInterval", "integer", "ReadWrite", "5", instance="TransactionEvent", unit="s"),
    V("OCPPCommCtrlr", "MessageAttempts", "integer", "ReadWrite", "3"),
    V("OCPPCommCtrlr", "MessageAttemptInterval", "integer", "ReadWrite", "5", unit="s"),
    V("OCPPCommCtrlr", "NetworkProfileConnectionAttempts", "integer", "ReadWrite", "3"),
    V(
        "OCPPCommCtrlr",
        "NetworkConfigurationPriority",
        "SequenceList",
        "ReadWrite",
        "1",
        values="1,2,3,4,5",
        monitoring=True,
    ),
    V("OCPPCommCtrlr", "ActiveNetworkProfile", "integer", "ReadOnly", "1"),
    V("OCPPCommCtrlr", "MessageTimeout", "integer", "ReadOnly", "30", instance="Default", unit="s"),
    V("OCPPCommCtrlr", "WebSocketPingInterval", "integer", "ReadWrite", "30", unit="s"),
    # The thresholds a local load balancing profile is checked against (Q09).
    V("V2XChargingCtrlr", "V2XLocalLoadBalancing", "integer", "ReadWrite", "2000", instance="UpperThreshold"),
    V("V2XChargingCtrlr", "V2XLocalLoadBalancing", "integer", "ReadWrite", "1000", instance="LowerThreshold"),
    V("V2XChargingCtrlr", "V2XLocalLoadBalancing", "integer", "ReadWrite", "200", instance="UpperOffset"),
    V("V2XChargingCtrlr", "V2XLocalLoadBalancing", "integer", "ReadWrite", "300", instance="LowerOffset"),
    V(
        "OCPPCommCtrlr",
        "FileTransferProtocols",
        "MemberList",
        "ReadOnly",
        "HTTPS",
        values="FTP,FTPS,HTTP,HTTPS,SFTP",
        monitoring=True,
    ),
    V("OCPPCommCtrlr", "ResetRetryInterval", "integer", "ReadWrite", "30", unit="s"),
    V("OCPPCommCtrlr", "ResetRetries", "integer", "ReadWrite", "3"),
    V("OCPPCommCtrlr", "UnlockOnEVSideDisconnect", "boolean", "ReadWrite", "true"),
    V("OCPPCommCtrlr", "RetryBackOffWaitMinimum", "integer", "ReadWrite", "1", unit="s"),
    V("OCPPCommCtrlr", "RetryBackOffRandomRange", "integer", "ReadWrite", "0", unit="s"),
    V("OCPPCommCtrlr", "RetryBackOffRepeatTimes", "integer", "ReadWrite", "3"),
    V("OCPPCommCtrlr", "FieldsToBeLogged", "MemberList", "ReadWrite", "State,MeterValue", values="State,MeterValue"),
    # Security
    V("SecurityCtrlr", "BasicAuthPassword", "string", "WriteOnly", "ocppconform-Test-2026"),
    V("SecurityCtrlr", "SecurityProfile", "integer", "ReadOnly", "1"),
    V("SecurityCtrlr", "Identity", "string", "ReadOnly", "CP001"),
    V("SecurityCtrlr", "OrganizationName", "string", "ReadWrite", "ocppconform"),
    V("SecurityCtrlr", "CertificateEntries", "integer", "ReadOnly", "1", maximum=10),
    V("SecurityCtrlr", "AdditionalRootCertificateCheck", "boolean", "ReadWrite", "false"),
    V("SecurityCtrlr", "CertSigningWaitMinimum", "integer", "ReadWrite", "5", unit="s"),
    V("SecurityCtrlr", "CertSigningRepeatTimes", "integer", "ReadWrite", "1"),
    # Authorization
    V("AuthCtrlr", "AuthEnabled", "boolean", "ReadWrite", "true"),
    V("AuthCtrlr", "AuthorizeRemoteStart", "boolean", "ReadWrite", "true"),
    V("AuthCtrlr", "LocalAuthorizeOffline", "boolean", "ReadWrite", "true"),
    V("AuthCtrlr", "LocalPreAuthorize", "boolean", "ReadWrite", "false"),
    V("AuthCacheCtrlr", "DisablePostAuthorize", "boolean", "ReadWrite", "false"),
    V("AuthCtrlr", "MasterPassGroupId", "string", "ReadWrite", ""),
    V("AuthCtrlr", "OfflineTxForUnknownIdEnabled", "boolean", "ReadWrite", "false"),
    V("AuthCtrlr", "DisableRemoteAuthorization", "boolean", "ReadWrite", "false"),
    # Authorization cache
    V("AuthCacheCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
    V("AuthCacheCtrlr", "LifeTime", "integer", "ReadWrite", "3600", unit="s"),
    V("AuthCacheCtrlr", "Policy", "string", "ReadWrite", "FullCache"),
    V("AuthCacheCtrlr", "Storage", "integer", "ReadOnly", "10"),
    V("AuthCacheCtrlr", "Available", "boolean", "ReadOnly", "true"),
    # ISO 15118 plug and charge. The document addresses ISO15118Ctrlr per EVSE; the
    # reference station keeps one set of values for the whole station and says so,
    # rather than pretending to a per-EVSE model it does not have.
    V("ISO15118Ctrlr", "PnCEnabled", "boolean", "ReadWrite", "true"),
    V("ISO15118Ctrlr", "CentralContractValidationAllowed", "boolean", "ReadWrite", "false"),
    V("ISO15118Ctrlr", "ContractCertificateInstallationEnabled", "boolean", "ReadWrite", "true"),
    V("ISO15118Ctrlr", "ContractValidationOffline", "boolean", "ReadWrite", "true"),
    V("ISO15118Ctrlr", "V2GCertificateInstallationEnabled", "boolean", "ReadWrite", "true"),
    # The station's SECC identity: the id it reports here is the one a V2G
    # certificate signing request has to name in its common name.
    V("ISO15118Ctrlr", "SeccId", "string", "ReadOnly", "NL-SECC-0001"),
    V("ISO15118Ctrlr", "CountryName", "string", "ReadWrite", "NL"),
    V("ISO15118Ctrlr", "OrganizationName", "string", "ReadWrite", "ocppconform"),
    # Local authorization list
    # The reference station declares smart charging and the amp rate unit: these are its own
    # capabilities, so they are configuration, not an assumption about the specification.
    V("SmartChargingCtrlr", "Enabled", "boolean", "ReadOnly", "true"),
    V("SmartChargingCtrlr", "RateUnit", "string", "ReadOnly", "A"),
    V("LocalAuthListCtrlr", "DisablePostAuthorize", "boolean", "ReadWrite", "false"),
    V("LocalAuthListCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
    V("LocalAuthListCtrlr", "Available", "boolean", "ReadOnly", "true"),
    V("LocalAuthListCtrlr", "Entries", "integer", "ReadOnly", "0"),
    V("LocalAuthListCtrlr", "ItemsPerMessage", "integer", "ReadWrite", "10"),
    V("LocalAuthListCtrlr", "BytesPerMessage", "integer", "ReadWrite", "1000"),
    V("LocalAuthListCtrlr", "Storage", "integer", "ReadOnly", "100"),
    # Transactions
    V("TxCtrlr", "EVConnectionTimeOut", "integer", "ReadWrite", "30", unit="s"),
    V("TxCtrlr", "StopTxOnEVSideDisconnect", "boolean", "ReadWrite", "true"),
    V("TxCtrlr", "StopTxOnInvalidId", "boolean", "ReadWrite", "true"),
    V("TxCtrlr", "TxBeforeAcceptedEnabled", "boolean", "ReadWrite", "false"),
    V(
        "TxCtrlr",
        "TxStartPoint",
        "MemberList",
        "ReadWrite",
        "Authorized",
        values="ParkingBayOccupancy,EVConnected,Authorized,DataSigned,PowerPathClosed,EnergyTransfer",
    ),
    V(
        "TxCtrlr",
        "TxStopPoint",
        "MemberList",
        "ReadWrite",
        "Authorized",
        values="ParkingBayOccupancy,EVConnected,Authorized,DataSigned,PowerPathClosed,EnergyTransfer",
    ),
    V("TxCtrlr", "MaxEnergyOnInvalidId", "integer", "ReadWrite", "0", unit="Wh"),
    # Meter values
    V("SampledDataCtrlr", "TxStartedMeasurands", "MemberList", "ReadWrite", "Energy.Active.Import.Register",
      values=MEASURANDS, maximum=8),
    V("SampledDataCtrlr", "TxUpdatedMeasurands", "MemberList", "ReadWrite", "Energy.Active.Import.Register",
      values=MEASURANDS, maximum=8),
    V("SampledDataCtrlr", "TxEndedMeasurands", "MemberList", "ReadWrite", "Energy.Active.Import.Register",
      values=MEASURANDS, maximum=8),
    V("SampledDataCtrlr", "TxUpdatedInterval", "integer", "ReadWrite", "60", unit="s"),
    V("SampledDataCtrlr", "TxEndedInterval", "integer", "ReadWrite", "60", unit="s"),
    V("SampledDataCtrlr", "ClockAlignedDataInterval", "integer", "ReadWrite", "0", unit="s"),
    V("SampledDataCtrlr", "SignReadings", "boolean", "ReadWrite", "false"),
    V("AlignedDataCtrlr", "Interval", "integer", "ReadWrite", "0", unit="s"),
    V("AlignedDataCtrlr", "Measurands", "MemberList", "ReadWrite", "Energy.Active.Import.Register",
      values=MEASURANDS, maximum=8),
    V("AlignedDataCtrlr", "TxEndedInterval", "integer", "ReadWrite", "60", unit="s"),
    V("AlignedDataCtrlr", "TxEndedMeasurands", "MemberList", "ReadWrite", "Energy.Active.Import.Register",
      values=MEASURANDS, maximum=8),
    # Clock
    V("ClockCtrlr", "DateTime", "dateTime", "ReadOnly", "2026-01-01T00:00:00Z"),
    V("ClockCtrlr", "TimeSource", "SequenceList", "ReadWrite", "Heartbeat",
      values="Heartbeat,NTP,GPS,RealTimeClock,MobileNetwork,RadioTimeTransmitter"),
    V("ClockCtrlr", "NextTimeOffsetTransitionDateTime", "dateTime", "ReadWrite", ""),
    V("ClockCtrlr", "TimeOffset", "string", "ReadWrite", "+00:00"),
    V("ClockCtrlr", "TimeZone", "string", "ReadWrite", "UTC"),
    # Message size limits
    V("DeviceDataCtrlr", "BytesPerMessage", "integer", "ReadOnly", "1000", instance="GetReport"),
    V("DeviceDataCtrlr", "BytesPerMessage", "integer", "ReadOnly", "1000", instance="GetVariables"),
    V("DeviceDataCtrlr", "BytesPerMessage", "integer", "ReadOnly", "1000", instance="SetVariables"),
    V("DeviceDataCtrlr", "ItemsPerMessage", "integer", "ReadOnly", "50", instance="GetReport"),
    V("DeviceDataCtrlr", "ItemsPerMessage", "integer", "ReadOnly", "10", instance="GetVariables"),
    V("DeviceDataCtrlr", "ItemsPerMessage", "integer", "ReadOnly", "10", instance="SetVariable"),
    # Monitoring, smart charging, firmware, logs, display, reservation, tariff
    V("MonitoringCtrlr", "MonitoringBase", "string", "ReadWrite", "All"),
    V("MonitoringCtrlr", "ActiveMonitoringBase", "string", "ReadOnly", "All"),
    V("MonitoringCtrlr", "OfflineQueuingSeverity", "integer", "ReadWrite", "1"),
    V("SmartChargingCtrlr", "Enabled", "boolean", "ReadWrite", "true"),
    V("SmartChargingCtrlr", "ChargingProfileMaxStackLevel", "integer", "ReadWrite", "20"),
    V("SmartChargingCtrlr", "LoadBalancingSupported", "boolean", "ReadOnly", "false"),
    V("SmartChargingCtrlr", "LimitChangeSignificance", "integer", "ReadWrite", "10", unit="%"),
    V("FirmwareManagement", "AvailableVersion", "string", "ReadOnly", "1.0.0"),
    V("FirmwareManagement", "InstallationMethod", "MemberList", "ReadOnly", "Install", values="Install,Download"),
    V("LogCtrlr", "LogLevel", "integer", "ReadWrite", "1"),
    V("LogCtrlr", "LogRotation", "boolean", "ReadWrite", "false"),
    V("DisplayMessageCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
    V("ReservationCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
    V("ReservationCtrlr", "Available", "boolean", "ReadOnly", "true"),
    #: Whether the station may reserve an EVSE the CSMS did not name. Part 6 calls
    #: it ReservationNonEvseSpecific; the 2.0.1 device model calls it NonEvseSpecific.
    V("ReservationCtrlr", "NonEvseSpecific", "boolean", "ReadWrite", "false"),
    V("TariffCostCtrlr", "Currency", "string", "ReadWrite", "EUR"),
    V("TariffCostCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
)

#: Per-EVSE and per-connector variables.
EVSE_VARIABLES = (
    V("EVSE", "AvailabilityState", "OptionList", "ReadOnly", "Available", values=CONNECTOR_STATUS_VALUES, monitoring=True),
    V("EVSE", "Available", "boolean", "ReadOnly", "true"),
    V("EVSE", "Power", "decimal", "ReadOnly", "22000", unit="W", maximum=22000, monitoring=True),
    V("EVSE", "SupplyPhases", "integer", "ReadOnly", "3"),
)
#: The DER controller's configuration, a 2.1 component (R01.FR.01). A station that
#: does not offer DER control does not report it, so these are added only on the
#: 2.1 station.
DER_VARIABLES = (
    V("DCDERCtrlr", "MaxW", "decimal", "ReadOnly", "11000", unit="W"),
    V("DCDERCtrlr", "MaxVA", "decimal", "ReadOnly", "11000", unit="VA"),
    V("DCDERCtrlr", "MaxVar", "decimal", "ReadOnly", "5000", unit="var"),
    V("DCDERCtrlr", "MaxVarNeg", "decimal", "ReadOnly", "-5000", unit="var"),
    V("DCDERCtrlr", "MaxChargeRateW", "decimal", "ReadOnly", "11000", unit="W"),
    V("DCDERCtrlr", "MaxChargeRateVA", "decimal", "ReadOnly", "11000", unit="VA"),
    V("DCDERCtrlr", "OverExcitedW", "decimal", "ReadOnly", "5000", unit="W"),
    V("DCDERCtrlr", "OverExcitedPF", "decimal", "ReadOnly", "0.9"),
    V("DCDERCtrlr", "UnderExcitedW", "decimal", "ReadOnly", "-5000", unit="W"),
    V("DCDERCtrlr", "UnderExcitedPF", "decimal", "ReadOnly", "-0.9"),
    V("DCDERCtrlr", "ReactiveSusceptance", "decimal", "ReadOnly", "0.1"),
    V("DCDERCtrlr", "ModesSupported", "string", "ReadOnly", "FixedVar,FixedPF"),
    V("DCDERCtrlr", "InverterManufacturer", "string", "ReadOnly", "ocppconform"),
    V("DCDERCtrlr", "InverterModel", "string", "ReadOnly", "reference-inverter"),
    V("DCDERCtrlr", "InverterSwVersion", "string", "ReadOnly", "1.0.0"),
    V("DCDERCtrlr", "InverterHwVersion", "string", "ReadOnly", "1.0.0"),
)

CONNECTOR_VARIABLES = (
    V("Connector", "AvailabilityState", "OptionList", "ReadOnly", "Available", values=CONNECTOR_STATUS_VALUES, monitoring=True),
    V("Connector", "Available", "boolean", "ReadOnly", "true"),
    V("Connector", "ConnectorType", "string", "ReadOnly", "cType2"),
    V("Connector", "SupplyPhases", "integer", "ReadOnly", "3"),
)

#: The variables TC_B_53_CS requires a FullInventory report to contain.
MANDATORY_VARIABLES: tuple[tuple[str, str, str | None], ...] = (
    ("AlignedDataCtrlr", "Interval", None),
    ("AlignedDataCtrlr", "Measurands", None),
    ("AlignedDataCtrlr", "TxEndedInterval", None),
    ("AlignedDataCtrlr", "TxEndedMeasurands", None),
    ("AuthCtrlr", "AuthorizeRemoteStart", None),
    ("AuthCtrlr", "LocalAuthorizeOffline", None),
    ("AuthCtrlr", "LocalPreAuthorize", None),
    ("AuthCacheCtrlr", "DisablePostAuthorize", None),
    ("ChargingStation", "AvailabilityState", None),
    ("ChargingStation", "Available", None),
    ("ChargingStation", "SupplyPhases", None),
    ("ClockCtrlr", "DateTime", None),
    ("ClockCtrlr", "TimeSource", None),
    ("Connector", "AvailabilityState", None),
    ("Connector", "Available", None),
    ("Connector", "ConnectorType", None),
    ("Connector", "SupplyPhases", None),
    ("DeviceDataCtrlr", "BytesPerMessage", "GetReport"),
    ("DeviceDataCtrlr", "BytesPerMessage", "GetVariables"),
    ("DeviceDataCtrlr", "BytesPerMessage", "SetVariables"),
    ("DeviceDataCtrlr", "ItemsPerMessage", "GetReport"),
    ("DeviceDataCtrlr", "ItemsPerMessage", "GetVariables"),
    ("DeviceDataCtrlr", "ItemsPerMessage", "SetVariable"),
    ("EVSE", "AvailabilityState", None),
    ("EVSE", "Available", None),
    ("EVSE", "Power", None),
    ("EVSE", "SupplyPhases", None),
    ("OCPPCommCtrlr", "FileTransferProtocols", None),
    ("OCPPCommCtrlr", "MessageTimeout", "Default"),
    ("OCPPCommCtrlr", "MessageAttemptInterval", "TransactionEvent"),
    ("OCPPCommCtrlr", "MessageAttempts", "TransactionEvent"),
    ("OCPPCommCtrlr", "NetworkConfigurationPriority", None),
    ("OCPPCommCtrlr", "NetworkProfileConnectionAttempts", None),
    ("OCPPCommCtrlr", "OfflineThreshold", None),
    ("OCPPCommCtrlr", "ResetRetries", None),
    ("OCPPCommCtrlr", "UnlockOnEVSideDisconnect", None),
    ("SampledDataCtrlr", "TxEndedInterval", None),
    ("SampledDataCtrlr", "TxEndedMeasurands", None),
    ("SampledDataCtrlr", "TxStartedMeasurands", None),
    ("SampledDataCtrlr", "TxUpdatedInterval", None),
    ("SampledDataCtrlr", "TxUpdatedMeasurands", None),
    ("SecurityCtrlr", "CertificateEntries", None),
    ("SecurityCtrlr", "OrganizationName", None),
    ("SecurityCtrlr", "SecurityProfile", None),
)


#: Variables that only the 2.1 station declares. Kept out of DEFAULTS so a 2.0.1
#: station reports exactly the components and variables 2.0.1 defines.
VARIABLES_21 = (
    # The id band the station keeps for its own external-constraint profiles (K01).
    V("SmartChargingCtrlr", "MaxExternalConstraintsId", "integer", "ReadWrite", "0"),
    # The tariff mechanism is a 2.1 feature; the instance names which part is enabled.
    V("TariffCostCtrlr", "Enabled", "boolean", "ReadOnly", "true", instance="Tariff"),
    V("TariffCostCtrlr", "Enabled", "boolean", "ReadOnly", "true", instance="Cost"),
    # Battery swapping: the state of charge a swap targets, and the most a battery may be charged to (S01).
    V("BatterySwapCtrlr", "Available", "boolean", "ReadOnly", "true"),
    V("BatterySwapCtrlr", "TargetSoc", "integer", "ReadWrite", "80"),
    V("BatterySwapCtrlr", "MaxSoc", "integer", "ReadWrite", "90"),
    # The custom triggers this station reports to the CSMS (F03).
    V("CustomizationCtrlr", "CustomTriggers", "string", "ReadOnly", "ocppconform-diagnostics"),
    # An integrated payment terminal: what it authorizes, who settles, and who gives the receipt (C21).
    V("PaymentCtrlr", "Enabled", "boolean", "ReadWrite", "false"),
    V("PaymentCtrlr", "AuthorizationAmount", "decimal", "ReadWrite", "50.00"),
    V("PaymentCtrlr", "AuthorizeDirectPayment", "boolean", "ReadWrite", "false"),
    V("PaymentCtrlr", "SettlementByCSMS", "boolean", "ReadWrite", "false"),
    V("PaymentCtrlr", "ReceiptByCSMS", "boolean", "ReadWrite", "false"),
    V("PaymentCtrlr", "IncrementalAuthorizationAmount", "decimal", "ReadWrite", "0"),
    V("PaymentCtrlr", "IncrementalAuthorizationThreshold", "decimal", "ReadWrite", "0"),
    # Whether a tariff the station cannot process is flagged, and what it does then (I08).
    V("TariffCostCtrlr", "Problem", "boolean", "ReadOnly", "false"),
    V("TariffCostCtrlr", "HandleFailedTariff", "string", "ReadWrite", "Deauthorize", instance="Tariff"),
    # Whether the station reports a running cost during a transaction, and how often.
    V("TariffCostCtrlr", "Enabled", "boolean", "ReadWrite", "false", instance="RunningCost"),
    V("TariffCostCtrlr", "Interval", "integer", "ReadWrite", "0", instance="Cost"),
    # How many prices one group of a tariff may carry.
    V("TariffCostCtrlr", "MaxElements", "integer", "ReadOnly", "3", instance="Tariff"),
    # Whether a tariff may carry conditions on its prices.
    V("TariffCostCtrlr", "ConditionsSupported", "boolean", "ReadOnly", "false", instance="Tariff"),
)


class DeviceModel:
    """Component/variable storage plus the Get/Set operations on it."""

    def __init__(
        self,
        connectors: tuple[tuple[int, int], ...] = ((1, 1), (1, 2)),
        overrides: dict[tuple[str, str], str] | None = None,
        instance_overrides: dict[tuple[str, str, str], str] | None = None,
        network_slots: tuple[int, ...] = (),
        connector_types: tuple[str, ...] = (),
        der_variables: bool = False,
        extra_variables: tuple = (),
    ) -> None:
        self.connectors = connectors
        self._entries: dict[VariableKey, VariableEntry] = {}
        for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in DEFAULTS:
            key = VariableKey(component, variable, instance)
            self._entries[key] = VariableEntry(
                key=key,
                data_type=data_type,
                mutability=mutability,
                values={"Actual": value},
                unit=unit,
                max_limit=maximum,
                values_list=values,
                supports_monitoring=monitoring,
            )
        if der_variables:
            for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in DER_VARIABLES:
                key = VariableKey(component, variable, instance)
                self._entries[key] = VariableEntry(
                    key=key,
                    data_type=data_type,
                    mutability=mutability,
                    values={"Actual": value},
                    unit=unit,
                    max_limit=maximum,
                    values_list=values,
                    supports_monitoring=monitoring,
                )
        for evse_id in sorted({connector[0] for connector in connectors}):
            # A battery cartridge sits in every slot, and the CSMS can read how full it is (S02).
            key = VariableKey(Component("BatteryCartridge", evse_id), "SoC")
            self._entries.setdefault(
                key,
                VariableEntry(
                    key=key,
                    data_type="integer",
                    mutability="ReadOnly",
                    values={"Actual": "20"},
                    supports_monitoring=True,
                ),
            )
        for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in extra_variables:
            key = VariableKey(component, variable, instance)
            self._entries[key] = VariableEntry(
                key=key,
                data_type=data_type,
                mutability=mutability,
                values={"Actual": value},
                unit=unit,
                max_limit=maximum,
                values_list=values,
                supports_monitoring=monitoring,
            )
        evse_ids = sorted({evse for evse, _connector in connectors})
        for evse_id in evse_ids:
            for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in EVSE_VARIABLES:
                instance_component = Component(component.name, evse_id, None)
                key = VariableKey(instance_component, variable, instance)
                self._entries[key] = VariableEntry(
                    key=key,
                    data_type=data_type,
                    mutability=mutability,
                    values={"Actual": value},
                    unit=unit,
                    max_limit=maximum,
                    values_list=values,
                    supports_monitoring=monitoring,
                )
        for evse_id, connector_id in connectors:
            for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in CONNECTOR_VARIABLES:
                instance_component = Component(component.name, evse_id, connector_id)
                key = VariableKey(instance_component, variable, instance)
                self._entries[key] = VariableEntry(
                    key=key,
                    data_type=data_type,
                    mutability=mutability,
                    values={"Actual": value},
                    unit=unit,
                    max_limit=maximum,
                    values_list=values,
                    supports_monitoring=monitoring,
                )
        for index, (evse_id, connector_id) in enumerate(connectors):
            if index >= len(connector_types) or not connector_types[index]:
                continue
            key = VariableKey(Component("Connector", evse_id, connector_id), "ConnectorType")
            entry = self._entries.get(key)
            if entry is not None:
                entry.values["Actual"] = connector_types[index]
        for slot in network_slots:
            for component, variable, instance, data_type, mutability, value, unit, maximum, values, monitoring in NETWORK_VARIABLES:
                slot_component = Component(component.name, None, None, instance=str(slot))
                key = VariableKey(slot_component, variable, instance)
                self._entries[key] = VariableEntry(
                    key=key,
                    data_type=data_type,
                    mutability=mutability,
                    values={"Actual": value},
                    unit=unit,
                    max_limit=maximum,
                    values_list=values,
                    supports_monitoring=monitoring,
                )
        for (component, variable), value in (overrides or {}).items():
            key = VariableKey(Component(component), variable)
            entry = self._entries.get(key)
            if entry is None:
                raise KeyError(f"no variable {component}.{variable} to override")
            entry.values["Actual"] = value
        for (component, variable, instance), value in (instance_overrides or {}).items():
            key = VariableKey(Component(component), variable, instance)
            entry = self._entries.get(key)
            if entry is None:
                raise KeyError(f"no variable {component}.{variable} with instance {instance} to override")
            entry.values["Actual"] = value

    # ------------------------------------------------------------------ access
    def entries(self) -> list[VariableEntry]:
        return list(self._entries.values())

    def find(self, component: Component, variable: str, instance: str | None = None) -> VariableEntry | None:
        return self._entries.get(VariableKey(component, variable, instance))

    def component_known(self, component: Component) -> bool:
        return any(key.component == component for key in self._entries)

    def _station_entry(self, component: str, variable: str, instance: str | None = None) -> VariableEntry | None:
        return self._entries.get(VariableKey(Component(component), variable, instance))

    def get_value(self, component: str, variable: str, default: str = "", instance: str | None = None) -> str:
        entry = self._station_entry(component, variable, instance)
        return entry.actual() if entry else default

    def get_int(self, component: str, variable: str, default: int = 0, instance: str | None = None) -> int:
        try:
            return int(self.get_value(component, variable, str(default), instance))
        except ValueError:
            return default

    def get_bool(self, component: str, variable: str, default: bool = False) -> bool:
        return self.get_value(component, variable, str(default)).lower() == "true"

    def get_list(self, component: str, variable: str) -> list[str]:
        raw = self.get_value(component, variable)
        return [part.strip() for part in raw.split(",") if part.strip()]

    def set_value(self, component: str, variable: str, value: str, instance: str | None = None) -> None:
        entry = self._station_entry(component, variable, instance)
        if entry is not None:
            entry.values["Actual"] = value

    def set_component_value(self, component: Component, variable: str, value: str) -> None:
        """Set a variable on a component that names its instance, such as one connector.

        set_value names a station-level component only, so a per-connector variable had no
        writer at all: Connector.AvailabilityState stayed at its default and GetVariables
        answered "Available" for a connector the station had taken out of service, while the
        status notifications said Unavailable. One store, written by the status report.
        """
        entry = self._entries.get(VariableKey(component, variable, None))
        if entry is not None:
            entry.values["Actual"] = value

    # -------------------------------------------------------------- operations
    def _items_limit(self, instance: str) -> int:
        return self.get_int("DeviceDataCtrlr", "ItemsPerMessage", 0, instance=instance)

    def get_variables(self, request: dict) -> list[dict]:
        """Answer a GetVariablesRequest payload; returns getVariableResult entries."""
        items = request.get("getVariableData") or []
        limit = self._items_limit("GetVariables")
        results = []
        for index, item in enumerate(items):
            component = Component.from_json(item.get("component"))
            variable = (item.get("variable") or {}).get("name") or ""
            instance = (item.get("variable") or {}).get("instance")
            attribute_type = item.get("attributeType", "Actual")
            result = {
                "attributeType": attribute_type,
                "component": component.to_json(),
                "variable": {"name": variable},
            }
            if instance:
                result["variable"]["instance"] = instance
            if limit and index >= limit:
                # Too many values in one request: the station may answer every
                # entry or only the first ItemsPerMessage; the rest are rejected.
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "TooManyElements"}
                results.append(result)
                continue
            entry = self.find(component, variable, instance)
            if not self.component_known(component):
                result["attributeStatus"] = "UnknownComponent"
            elif entry is None:
                result["attributeStatus"] = "UnknownVariable"
            elif entry.mutability == "WriteOnly":
                # A WriteOnly variable can be written but not read.
                result["attributeStatus"] = "NotSupportedAttributeType"
            elif attribute_type not in entry.values:
                result["attributeStatus"] = "NotSupportedAttributeType"
            else:
                result["attributeStatus"] = "Accepted"
                result["attributeValue"] = entry.values[attribute_type]
            results.append(result)
        return results

    def set_variables(self, request: dict) -> list[dict]:
        """Answer a SetVariablesRequest payload; returns setVariableResult entries."""
        items = request.get("setVariableData") or []
        limit = self._items_limit("SetVariable")
        results = []
        for index, item in enumerate(items):
            component = Component.from_json(item.get("component"))
            variable = (item.get("variable") or {}).get("name") or ""
            instance = (item.get("variable") or {}).get("instance")
            attribute_type = item.get("attributeType", "Actual")
            value = item.get("attributeValue")
            result = {
                "attributeType": attribute_type,
                "component": component.to_json(),
                "variable": {"name": variable},
            }
            if instance:
                result["variable"]["instance"] = instance
            if limit and index >= limit:
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "TooManyElements"}
                results.append(result)
                continue
            entry = self.find(component, variable, instance)
            if not self.component_known(component):
                result["attributeStatus"] = "UnknownComponent"
            elif entry is None:
                result["attributeStatus"] = "UnknownVariable"
            elif entry.mutability == "ReadOnly" or entry.constant:
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "ReadOnly"}
            elif attribute_type not in entry.values:
                result["attributeStatus"] = "NotSupportedAttributeType"
            elif value == "":
                # An empty attributeValue means the variable has no value: the CSMS uses it to
                # blank a setting it can no longer supply (Q09).
                entry.values[attribute_type] = ""
                result["attributeStatus"] = "Accepted"
            elif not value_matches(entry.data_type, value):
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "InvalidValue"}
            elif (
                component.name == "BatterySwapCtrlr"
                and variable in ("TargetSoc", "MaxSoc")
                and not self._battery_soc_allowed(variable, value, entry)
            ):
                # A target above the maximum, or a maximum below the target, is not a setting (S01.FR.02).
                result["attributeStatus"] = "Rejected"
                result["attributeStatusInfo"] = {"reasonCode": "InvalidValue"}
            else:
                entry.values[attribute_type] = normalise(entry.data_type, value)
                result["attributeStatus"] = "Accepted"
            results.append(result)
        return results

    def _battery_soc_allowed(self, variable: str, value, entry: VariableEntry) -> bool:
        """Whether a state-of-charge setting keeps the target at or below the maximum (S01.FR.02)."""
        faults = getattr(self, "faults", None)
        if faults is not None and faults.on("battery_soc_limits_ignored"):
            return True
        try:
            wanted = int(str(value))
        except (TypeError, ValueError):
            return False
        other_name = "MaxSoc" if variable == "TargetSoc" else "TargetSoc"
        other = self._station_entry("BatterySwapCtrlr", other_name)
        try:
            other_value = int(other.actual()) if other is not None else None
        except (TypeError, ValueError):
            other_value = None
        if other_value is None:
            return True
        if variable == "TargetSoc":
            return wanted <= other_value
        return wanted >= other_value

    # -------------------------------------------------------------- base report
    def _render(self, entry: VariableEntry) -> dict:
        """One reportData entry: the variable, its attributes and its characteristics."""
        attribute: dict = {"type": "Actual", "mutability": entry.mutability}
        if entry.mutability != "WriteOnly":
            attribute["value"] = entry.actual()
        if entry.persistent:
            attribute["persistent"] = True
        if entry.constant:
            attribute["constant"] = True
        characteristics: dict = {
            "dataType": entry.data_type,
            "supportsMonitoring": entry.supports_monitoring,
        }
        if entry.unit:
            characteristics["unit"] = entry.unit
        if entry.min_limit is not None:
            characteristics["minLimit"] = entry.min_limit
        if entry.max_limit is not None:
            characteristics["maxLimit"] = entry.max_limit
        if entry.values_list:
            # OCPP 2.0.1 types valuesList as a comma-separated string.
            characteristics["valuesList"] = ",".join(entry.values_list)
        variable: dict = {"name": entry.key.variable}
        if entry.key.instance:
            variable["instance"] = entry.key.instance
        return {
            "component": entry.key.component.to_json(),
            "variable": variable,
            "variableAttribute": [attribute],
            "variableCharacteristics": characteristics,
        }

    def report_data_for(self, entries: list[VariableEntry]) -> list[dict]:
        """Report entries for a chosen set of variables, in the report order."""
        ordered = sorted(
            entries,
            key=lambda e: (e.key.component.name, e.key.component.evse_id or 0, e.key.variable, e.key.instance or ""),
        )
        return [self._render(entry) for entry in ordered]

    def report_data(self, report_base: str = "FullInventory") -> list[dict]:
        entries = list(self._entries.values())
        if report_base == "ConfigurationInventory":
            entries = [entry for entry in entries if entry.mutability != "ReadOnly"]
        return self.report_data_for(entries)

    def report_variable_names(self) -> set[tuple[str, str, str | None]]:
        return {(e.key.component.name, e.key.variable, e.key.instance) for e in self._entries.values()}

    # ------------------------------------------------------------------ helper
    def describe(self) -> str:
        return (
            f"{len(self._entries)} variables across "
            f"{len({e.key.component.name for e in self._entries.values()})} component types"
        )


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
