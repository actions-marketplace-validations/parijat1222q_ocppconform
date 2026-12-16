# Coverage: charge-point cases of OCPP 1.6 Test case document OCTT, 2025-09

Source: https://openchargealliance.org/wp-content/uploads/2025/09/CompliancyTestTool-TestCaseDocument.pdf

107 charge-point cases in the document: 107 implemented, 0 excluded, 0 not implemented.

| Case | Title | Status | Reason |
| --- | --- | --- | --- |
| TC_001_CS | Cold Boot Charge Point | implemented |  |
| TC_002_CS | Cold Boot Charge Point - Pending | implemented |  |
| TC_003_CS | Regular Charging Session - Plugin First | implemented |  |
| TC_004_1_CS | Regular Charging Session – Identification First | implemented |  |
| TC_004_2_CS | Regular Charging Session – Identification First - ConnectionTimeOut | implemented |  |
| TC_005_1_CS | EV Side Disconnected - StopTransactionOnEVSideDisconnect = true - | implemented |  |
| TC_005_2_CS | EV Side Disconnected - StopTransactionOnEVSideDisconnect = true - | implemented |  |
| TC_005_3_CS | EV Side Disconnected - StopTransactionOnEVSideDisconnect = false - | implemented |  |
| TC_007_1_CS | Regular Start Charging Session – Cached Id | implemented |  |
| TC_007_2_CS | Remote Start Charging Session – Cached Id | implemented |  |
| TC_008_1_CS | Regular Start Charging Session – Id in Local Authorization List | implemented |  |
| TC_008_2_CS | Remote Start Charging Session – Id in Local Authorization List | implemented |  |
| TC_010_CS | Remote Start Charging Session – Cable Plugged in First | implemented |  |
| TC_011_1_CS | Remote Start Charging Session – Remote Start First | implemented |  |
| TC_011_2_CS | Remote Start Charging Session – Time Out | implemented |  |
| TC_012_CS | Remote Stop Charging Session | implemented |  |
| TC_013_CS | Hard Reset Without transaction | implemented |  |
| TC_014_CS | Soft Reset Without Transaction | implemented |  |
| TC_015_CS | Hard Reset With Transaction | implemented |  |
| TC_016_CS | Soft Reset With Transaction | implemented |  |
| TC_017_1_CS | Unlock connector - no charging session running (Not fixed cable) | implemented |  |
| TC_017_2_CS | Unlock connector - no charging session running (Fixed cable) | implemented |  |
| TC_018_1_CS | Unlock Connector - With Charging Session (Not fixed cable) | implemented |  |
| TC_018_2_CS | Unlock Connector - With Charging Session (Fixed cable) | implemented |  |
| TC_019_CS | Retrieve configuration | implemented |  |
| TC_021_CS | Change/set Configuration | implemented |  |
| TC_023_4_CS | Start local Charging Session – Authorize invalid | implemented |  |
| TC_023_5_CS | Start remote Charging Session – Authorize invalid | implemented |  |
| TC_024_CS | Start Charging Session - Lock Failure | implemented |  |
| TC_026_CS | Remote Start Charging Session – Rejected | implemented |  |
| TC_027_CS | Remote start transaction - connector id shall not be 0 | implemented |  |
| TC_028_CS | Remote Stop Transaction – Rejected | implemented |  |
| TC_030_CS | Unlock Connector – Unlock Failure | implemented |  |
| TC_031_CS | Unlock Connector – Unknown Connector | implemented |  |
| TC_032_1_CS | Power failure boot charging point - configured to stop transaction(s) before going down | implemented |  |
| TC_032_2_CS | Power failure boot charging point-configured to stop transaction(s) | implemented |  |
| TC_034_CS | Power Failure with Unavailable Status | implemented |  |
| TC_036_CS | Connection Loss During Transaction | implemented |  |
| TC_037_1_CS | Offline Start Transaction - Valid IdTag | implemented |  |
| TC_037_2_CS | Offline Start Transaction - Invalid IdTag - StopTransactionOnInvalidId = false | implemented |  |
| TC_037_3_CS | Offline Start Transaction - Invalid IdTag - StopTransactionOnInvalidId = true | implemented |  |
| TC_038_CS | Offline Stop Transaction | implemented |  |
| TC_039_CS | Offline Transaction | implemented |  |
| TC_040_1_CS | Configuration key - NotSupported | implemented |  |
| TC_040_2_CS | Configuratoin key - Invalid value | implemented |  |
| TC_041_CS | Fault Behavior | implemented |  |
| TC_042_1_CS | Get Local List Version (not supported) | implemented |  |
| TC_042_2_CS | Get Local List Version (empty) | implemented |  |
| TC_043_1_CS | Send Local Authorization List - NotSupported | implemented |  |
| TC_043_2_CS | Send Local Authorization List - VersionMismatch | implemented |  |
| TC_043_3_CS | Send Local Authorization List - Failed | implemented |  |
| TC_043_CS | Send Local Authorization List | implemented |  |
| TC_044_1_CS | Firmware Update - Download and Install | implemented |  |
| TC_044_2_CS | Firmware Update - Download Failed | implemented |  |
| TC_044_3_CS | Firmware Update - Installation Failed | implemented |  |
| TC_045_1_CS | Get Diagnostics | implemented |  |
| TC_045_2_CS | Get Diagnostics - Upload Failed | implemented |  |
| TC_046_1_CS | Reservation of a Connector - Local start transaction | implemented |  |
| TC_046_2_CS | Reservation of a Connector - Remote start transaction | implemented |  |
| TC_047_CS | Reservation of a Connector - Expire | implemented |  |
| TC_048_1_CS | Reservation of a Connector - Faulted | implemented |  |
| TC_048_2_CS | Reservation of a Connector - Occupied | implemented |  |
| TC_048_3_CS | Reservation of a Connector - Unavailable | implemented |  |
| TC_048_4_CS | Reservation of a Connector - Rejected | implemented |  |
| TC_049_CS | Reservation of a Charge Point - Transaction | implemented |  |
| TC_050_1_CS | Reservation of a Charge Point - Faulted | implemented |  |
| TC_050_2_CS | Reservation of a Charge Point - Occupied | implemented |  |
| TC_050_3_CS | Reservation of a Charge Point - Unavailable | implemented |  |
| TC_050_4_CS | Reservation of a Charge Point - Rejected | implemented |  |
| TC_051_CS | Cancel Reservation | implemented |  |
| TC_052_CS | Cancel Reservation - Rejected | implemented |  |
| TC_053_1_CS | Use a reserved Connector with parentIdTag – Local | implemented |  |
| TC_053_2_CS | Use a reserved Connector with parentIdTag – Remote | implemented |  |
| TC_054_CS | Trigger Message | implemented |  |
| TC_055_CS | Trigger Message - Rejected | implemented |  |
| TC_056_CS | Central Smart Charging - TxDefaultProfile | implemented |  |
| TC_057_CS | Central Smart Charging - TxProfile | implemented |  |
| TC_058_1_CS | Central Smart Charging - No ongoing transaction | implemented |  |
| TC_058_2_CS | Central Smart Charging - Wrong transactionId | implemented |  |
| TC_059_CS | Remote Start Transaction with Charging Profile | implemented |  |
| TC_060_CS | Remote Start Transaction with Charging Profile - Rejected | implemented |  |
| TC_061_1_CS | Clear Authorization Data in Authorization Cache – Local | implemented |  |
| TC_061_2_CS | Clear Authorization Data in Authorization Cache – Remote | implemented |  |
| TC_062_CS | Data Transfer to a Charge Point | implemented |  |
| TC_066_CS | Get Composite Schedule | implemented |  |
| TC_067_CS | Clear Charging Profile | implemented |  |
| TC_068_CS | Stop transaction - IdTag in StopTransaction matches IdTag in StartTransaction | implemented |  |
| TC_069_CS | Stop transaction - ParentIdTag in StopTransaction matches ParentIdTag in StartTransaction | implemented |  |
| TC_070_CS | Sampled Meter Values | implemented |  |
| TC_071_CS | Clock-aligned Meter Values | implemented |  |
| TC_072_CS | Stacking Charging Profiles | implemented |  |
| TC_073_CS | Update Charge Point Password for HTTP Basic Authentication | implemented |  |
| TC_074_CS | Update Charge Point Certificate by request of Central System | implemented |  |
| TC_075_1_CS | Install a certificate on the Charge Point - ManufacturerRootCertificate | implemented |  |
| TC_075_2_CS | Install a certificate on the Charge Point - CentralSystemRootCertificate | implemented |  |
| TC_076_CS | Delete a specific certificate from the Charge Point | implemented |  |
| TC_077_CS | Invalid ChargePointCertificate Security Event | implemented |  |
| TC_078_CS | Invalid CentralSystemCertificate Security Event | implemented |  |
| TC_079_CS | Get Security Log | implemented |  |
| TC_080_CS | Secure Firmware Update | implemented |  |
| TC_081_CS | Secure Firmware Update - Invalid Signature | implemented |  |
| TC_082_CS | Central Smart Charging - TxDefaultProfile - with ongoing transaction | implemented |  |
| TC_083_CS | Upgrade security profile | implemented |  |
| TC_084_CS | Downgrade security profile - Rejected | implemented |  |
| TC_085_CS | Basic Authentication - Valid username/password combination | implemented |  |
| TC_086_CS | TLS - server-side certificate - Valid certificate | implemented |  |
| TC_087_CS | TLS - Client-side certificate - valid certificate | implemented |  |
