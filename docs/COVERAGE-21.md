# Coverage: charge-point cases of OCPP 2.1 Part 6 (Edition 2, 2025-12-03)

Status: the case list is recorded; the cases are not built yet. Every row below
reads `not_implemented`, which is the honest state and the backlog for this work.

Source: https://openchargealliance.org/downloads/

578 charge-point cases in the document: 0 implemented, 0 excluded, 578 not implemented.

| Case | Title | Status | Reason |
| --- | --- | --- | --- |
| TC_A_01_CS | Basic Authentication - Valid username/password combination | not_implemented |  |
| TC_A_04_CS | TLS - server-side certificate - Valid certificate | not_implemented |  |
| TC_A_05_CS | TLS - server-side certificate - Invalid certificate | not_implemented |  |
| TC_A_06_CS | TLS - server-side certificate - TLS version too low | not_implemented |  |
| TC_A_07_CS | TLS - Client-side certificate - valid certificate | not_implemented |  |
| TC_A_09_CS | Update Charging Station Password for HTTP Basic Authentication - | not_implemented |  |
| TC_A_10_CS | Update Charging Station Password for HTTP Basic Authentication - | not_implemented |  |
| TC_A_11_CS | Update Charging Station Certificate by request of CSMS - Success - | not_implemented |  |
| TC_A_12_CS | Update Charging Station Certificate by request of CSMS - Success - | not_implemented |  |
| TC_A_14_CS | Update Charging Station Certificate by request of CSMS - Invalid | not_implemented |  |
| TC_A_15_CS | Update Charging Station Certificate by request of CSMS - | not_implemented |  |
| TC_A_23_CS | Update Charging Station Certificate by request of CSMS - | not_implemented |  |
| TC_A_19_CS | Upgrade Charging Station Security Profile - Accepted | not_implemented |  |
| TC_A_20_CS | Upgrade Charging Station Security Profile - No valid | not_implemented |  |
| TC_A_21_CS | Upgrade Charging Station Security Profile - No valid | not_implemented |  |
| TC_A_22_CS | Upgrade Charging Station Security Profile - Downgrade security | not_implemented |  |
| TC_B_01_CS | Cold Boot Charging Station - Accepted | not_implemented |  |
| TC_B_02_CS | Cold Boot Charging Station - Pending | not_implemented |  |
| TC_B_03_CS | Cold Boot Charging Station - Rejected | not_implemented |  |
| TC_B_30_CS | Cold Boot Charging Station - Pending/Rejected - SecurityError | not_implemented |  |
| TC_B_06_CS | Get Variables - single value | not_implemented |  |
| TC_B_07_CS | Get Variables - multiple values | not_implemented |  |
| TC_B_32_CS | Get Variables - Unknown component | not_implemented |  |
| TC_B_33_CS | Get Variables - Unknown variable | not_implemented |  |
| TC_B_34_CS | Get Variables - Not supported attribute type | not_implemented |  |
| TC_B_09_CS | Set Variables - single value | not_implemented |  |
| TC_B_10_CS | Set Variables - multiple values | not_implemented |  |
| TC_B_35_CS | Set Variables - Unknown component | not_implemented |  |
| TC_B_36_CS | Set Variables - Unknown variable | not_implemented |  |
| TC_B_37_CS | Set Variables - Not supported attribute type | not_implemented |  |
| TC_B_11_CS | Set Variables - invalidly formatted values | not_implemented |  |
| TC_B_39_CS | Set Variables - Read-only | not_implemented |  |
| TC_B_12_CS | Get Base Report - ConfigurationInventory | not_implemented |  |
| TC_B_13_CS | Get Base Report - FullInventory | not_implemented |  |
| TC_B_14_CS | Get Base Report - SummaryInventory | not_implemented |  |
| TC_B_15_CS | Get Base Report - Not Supported base report | not_implemented |  |
| TC_B_16_CS | Get Custom Report - with component criteria | not_implemented |  |
| TC_B_17_CS | Get Custom Report - with component/variable | not_implemented |  |
| TC_B_18_CS | Get Custom Report - with component criteria and | not_implemented |  |
| TC_B_19_CS | Get Custom Report - for unknown component criteria | not_implemented |  |
| TC_B_20_CS | Reset Charging Station - Without ongoing transaction - OnIdle | not_implemented |  |
| TC_B_21_CS | Reset Charging Station - With Ongoing Transaction - OnIdle | not_implemented |  |
| TC_B_22_CS | Reset Charging Station - With Ongoing Transaction - Immediate | not_implemented |  |
| TC_B_23_CS | Reset Charging Station - Unavailable persists reset | not_implemented |  |
| TC_B_24_CS | Reset Charging Station - Reserved persists reset | not_implemented |  |
| TC_B_41_CS | Reset Charging Station - With multiple ongoing transactions - OnIdle | not_implemented |  |
| TC_B_25_CS | Reset EVSE - Without ongoing transaction | not_implemented |  |
| TC_B_26_CS | Reset EVSE - With Ongoing Transaction - OnIdle | not_implemented |  |
| TC_B_27_CS | Reset EVSE - With Ongoing Transaction - Immediate | not_implemented |  |
| TC_B_28_CS | Reset EVSE - Not Supported | not_implemented |  |
| TC_B_29_CS | Reset EVSE - With ongoing transaction - Not Supported | not_implemented |  |
| TC_B_43_CS | Set new NetworkConnectionProfile - Rejected | not_implemented |  |
| TC_B_45_CS | Migrate to new ConnectionProfile - Success - Same CSMS Root | not_implemented |  |
| TC_B_46_CS | Migrate to new ConnectionProfile - Fallback mechanism - Same | not_implemented |  |
| TC_B_47_CS | Migrate to new ConnectionProfile - Fallback after | not_implemented |  |
| TC_B_49_CS | Migrate to new ConnectionProfile - Fallback after | not_implemented |  |
| TC_B_50_CS | Migrate to new ConnectionProfile - Success - New CSMS Root - New | not_implemented |  |
| TC_B_51_CS | Status change during offline period - > Offline Threshold | not_implemented |  |
| TC_B_52_CS | Status change during offline period - < Offline Threshold | not_implemented |  |
| TC_B_53_CS | Get Base Report - Test mandatory DM variables via FullInventory | not_implemented |  |
| TC_B_54_CS | Get Custom Report - with component/variable, but no instance | not_implemented |  |
| TC_B_55_CS | Get Custom Report - with component/variable/instance | not_implemented |  |
| TC_B_56_CS | Get Custom Report - with component/variable, but no evseId | not_implemented |  |
| TC_B_57_CS | Network Reconnection - After connection loss | not_implemented |  |
| TC_B_100_CS | Set new NetworkConnectionProfile - Identity and password | not_implemented |  |
| TC_B_101_CS | Reset ImmediateAndResume - TxResumptionTimeout 0 or | not_implemented |  |
| TC_B_102_CS | Reset ImmediateAndResume - With ongoing transaction - Energy | not_implemented |  |
| TC_B_103_CS | Reset ImmediateAndResume - With Ongoing Transaction - | not_implemented |  |
| TC_B_104_CS | Reset ImmediateAndResume - Without ongoing transaction | not_implemented |  |
| TC_B_105_CS | Set new NetworkConnectionProfile - Add new | not_implemented |  |
| TC_B_107_CS | Set new NetworkConnectionProfile - Add and remove slot from | not_implemented |  |
| TC_B_108_CS | Set new NetworkConnectionProfile - Prevent overwriting configured | not_implemented |  |
| TC_B_109_CS | Set new NetworkConnectionProfile - When changing | not_implemented |  |
| TC_B_110_CS | Set new NetworkConnectionProfile - No security downgrade to | not_implemented |  |
| TC_B_111_CS | Set new NetworkConnectionProfile - No security downgrade to | not_implemented |  |
| TC_B_112_CS | Set new NetworkConnectionProfile - AllowSecurityDowngrade is | not_implemented |  |
| TC_B_113_CS | Set new NetworkConnectionProfile - AllowSecurityDowngrade = | not_implemented |  |
| TC_C_02_CS | Local start transaction - Authorization Invalid/Unknown | not_implemented |  |
| TC_C_05_CS | Local start transaction - Authorization invalid - Cable lock | not_implemented |  |
| TC_C_04_CS | Local Stop Transaction - Different idToken | not_implemented |  |
| TC_C_06_CS | Local start transaction - Authorization Blocked | not_implemented |  |
| TC_C_07_CS | Local start transaction - Authorization Expired | not_implemented |  |
| TC_C_08_CS | Authorization through authorization cache - Accepted | not_implemented |  |
| TC_C_09_CS | Authorization through authorization cache - Invalid & Not Accepted | not_implemented |  |
| TC_C_10_CS | Authorization through authorization cache - Blocked | not_implemented |  |
| TC_C_11_CS | Authorization through authorization cache - Expired | not_implemented |  |
| TC_C_12_CS | Authorization through authorization cache - Invalid & Accepted | not_implemented |  |
| TC_C_13_CS | Authorization through authorization cache - Accepted but cable not | not_implemented |  |
| TC_C_14_CS | Authorization through authorization cache - GroupID equal to | not_implemented |  |
| TC_C_15_CS | Authorization through authorization cache - StopTxOnInvalidId = | not_implemented |  |
| TC_C_16_CS | Authorization through authorization cache - StopTxOnInvalidId = true | not_implemented |  |
| TC_C_17_CS | Authorization through authorization cache - StopTxOnInvalidId = | not_implemented |  |
| TC_C_18_CS | Authorization through authorization cache - StopTxOnInvalidId = | not_implemented |  |
| TC_C_57_CS | Authorization through authorization cache - | not_implemented |  |
| TC_C_27_CS | Online authorization through local authorization list - Accepted | not_implemented |  |
| TC_C_28_CS | Online authorization through local authorization list - Invalid & Not | not_implemented |  |
| TC_C_29_CS | Online authorization through local authorization list - Blocked | not_implemented |  |
| TC_C_30_CS | Online authorization through local authorization list - Expired | not_implemented |  |
| TC_C_31_CS | Online authorization through local authorization list - Invalid & | not_implemented |  |
| TC_C_58_CS | Online authorization through local authorization list - | not_implemented |  |
| TC_C_32_CS | Store Authorization Data in the Authorization Cache - Persistent over | not_implemented |  |
| TC_C_33_CS | Store Authorization Data in the Authorization Cache - Update on | not_implemented |  |
| TC_C_34_CS | Store Authorization Data in the Authorization Cache - Update on | not_implemented |  |
| TC_C_36_CS | Store Authorization Data in the Authorization Cache - | not_implemented |  |
| TC_C_37_CS | Clear Authorization Data in Authorization Cache - Accepted | not_implemented |  |
| TC_C_38_CS | Clear Authorization Data in Authorization Cache - Rejected | not_implemented |  |
| TC_C_39_CS | Authorization by GroupId - Success | not_implemented |  |
| TC_C_40_CS | Authorization by GroupId - Success with Local Authorization List | not_implemented |  |
| TC_C_41_CS | Authorization by GroupId - Success with Authorization Cache | not_implemented |  |
| TC_C_42_CS | Authorization by GroupId - Not stopped by GroupId | not_implemented |  |
| TC_C_43_CS | Authorization by GroupId - Invalid status with Local Authorization | not_implemented |  |
| TC_C_44_CS | Authorization by GroupId - Invalid status with Authorization Cache | not_implemented |  |
| TC_C_45_CS | Authorization by GroupId - Master pass - Not able to start transaction | not_implemented |  |
| TC_C_46_CS | Store Authorization Data in the Authorization Cache - | not_implemented |  |
| TC_C_47_CS | Stop Transaction with a Master Pass - With UI - All transactions | not_implemented |  |
| TC_C_48_CS | Stop Transaction with a Master Pass - With UI - With UI - Specific | not_implemented |  |
| TC_C_49_CS | Stop Transaction with a Master Pass - Without UI | not_implemented |  |
| TC_C_21_CS | Offline authorization through local authorization list - Accepted | not_implemented |  |
| TC_C_22_CS | Offline authorization through local authorization list - Invalid | not_implemented |  |
| TC_C_23_CS | Offline authorization through local authorization list - Blocked | not_implemented |  |
| TC_C_24_CS | Offline authorization through local authorization list - Expired | not_implemented |  |
| TC_C_25_CS | Offline authorization through local authorization list - Local | not_implemented |  |
| TC_C_26_CS | Offline Authorization - Unknown Id | not_implemented |  |
| TC_C_50_CS | Authorization using Contract Certificates 15118 - Online - Local | not_implemented |  |
| TC_C_51_CS | Authorization using Contract Certificates 15118 - Online - Local | not_implemented |  |
| TC_C_52_CS | Authorization using Contract Certificates 15118 - Online - Central | not_implemented |  |
| TC_C_53_CS | Authorization using Contract Certificates 15118 - Online - Central | not_implemented |  |
| TC_C_54_CS | Authorization using Contract Certificates 15118 - Offline - | not_implemented |  |
| TC_C_55_CS | Authorization using Contract Certificates 15118 - Offline - | not_implemented |  |
| TC_C_56_CS | Local start transaction - Authorization Unknown | not_implemented |  |
| TC_C_100_CS | Local start transaction - Authorization first - Cable plugin timeout | not_implemented |  |
| TC_C_103_CS | Authorization with prepaid card - success | not_implemented |  |
| TC_C_104_CS | Authorization with prepaid card - no credit | not_implemented |  |
| TC_C_105_CS | Integrated Payment Terminal - CSMS rejects authorization | not_implemented |  |
| TC_C_106_CS | Integrated Payment Terminal - Only Payment Terminal authorises | not_implemented |  |
| TC_C_107_CS | Integrated Payment Terminal - Payment Terminal and CSMS | not_implemented |  |
| TC_C_108_CS | Integrated Payment Terminal - VAT number validation | not_implemented |  |
| TC_C_109_CS | Integrated Payment Terminal - Cancelation prior to transaction - | not_implemented |  |
| TC_C_110_CS | Integrated Payment Terminal - Cancelation prior to transaction - | not_implemented |  |
| TC_C_111_CS | Integrated Payment Terminal - Cancelation prior to transaction - | not_implemented |  |
| TC_C_112_CS | Integrated Payment Terminal- Cancelation prior to transaction - | not_implemented |  |
| TC_C_113_CS | Integrated Payment Terminal - Cancelation after start of transaction | not_implemented |  |
| TC_C_114_CS | Settlement at end of transaction - settled by CS, receipt by CS | not_implemented |  |
| TC_C_115_CS | Settlement at end of transaction - settled by CSMS | not_implemented |  |
| TC_C_116_CS | Settlement at end of transaction - settled by CS, receipt by CSMS | not_implemented |  |
| TC_C_119_CS | Settlement - is rejected or fails - Failed | not_implemented |  |
| TC_C_120_CS | Settlement - is rejected or fails - Rejected | not_implemented |  |
| TC_C_121_CS | Incremental authorization - increasing enabled | not_implemented |  |
| TC_C_122_CS | Incremental authorization - increasing disabled | not_implemented |  |
| TC_C_123_CS | Ad hoc payment via stand-alone payment terminal - local cost | not_implemented |  |
| TC_C_124_CS | Ad hoc payment via stand-alone payment terminal - central cost | not_implemented |  |
| TC_C_127_CS | Ad hoc payment via static or dynamic QR code - no URL parameters | not_implemented |  |
| TC_C_128_CS | Ad hoc payment via static or dynamic QR code - URL parameter | not_implemented |  |
| TC_C_129_CS | Ad hoc payment via static or dynamic QR code - URL parameter | not_implemented |  |
| TC_C_130_CS | Ad hoc payment via static or dynamic QR code - URL parameter | not_implemented |  |
| TC_D_01_CS | Send Local Authorization List - Full | not_implemented |  |
| TC_D_02_CS | Send Local Authorization List - Differential Update | not_implemented |  |
| TC_D_03_CS | Send Local Authorization List - Differential Remove | not_implemented |  |
| TC_D_04_CS | Send Local Authorization List - Full with empy list | not_implemented |  |
| TC_D_05_CS | Send Local Authorization List - Differential with empty list | not_implemented |  |
| TC_D_06_CS | Send Local Authorization List - VersionMismatch | not_implemented |  |
| TC_D_07_CS | Send Local Authorization List - Persistent over reboot | not_implemented |  |
| TC_D_08_CS | Get Local List Version - Success | not_implemented |  |
| TC_D_10_CS | Get Local List Version - Function disabled | not_implemented |  |
| TC_E_01_CS | Start transaction options - PowerPathClosed | not_implemented |  |
| TC_E_02_CS | Start transaction options - EnergyTransfer | not_implemented |  |
| TC_E_09_CS | Start transaction options - EVConnected | not_implemented |  |
| TC_E_10_CS | Start transaction options - Authorized - Local | not_implemented |  |
| TC_E_13_CS | Start transaction options - Authorized - Remote | not_implemented |  |
| TC_E_11_CS | Start transaction options - DataSigned | not_implemented |  |
| TC_E_12_CS | Start transaction options - ParkingBayOccupied | not_implemented |  |
| TC_E_16_CS | Stop transaction options - Deauthorized - Invalid idToken | not_implemented |  |
| TC_E_17_CS | Stop transaction options - Deauthorized - EV side disconnect | not_implemented |  |
| TC_E_39_CS | Stop transaction options - Deauthorized - timeout | not_implemented |  |
| TC_E_03_CS | Local start transaction - Cable plugin first - Success | not_implemented |  |
| TC_E_04_CS | Local start transaction - Authorization first - Success | not_implemented |  |
| TC_E_05_CS | Local start transaction - Authorization first - Cable plugin timeout | not_implemented |  |
| TC_E_38_CS | Local start transaction - EV not ready | not_implemented |  |
| TC_E_52_CS | Local start transaction - Authorization first - | not_implemented |  |
| TC_E_06_CS | Local Stop Transaction - Accepted | not_implemented |  |
| TC_E_07_CS | Stop transaction options - PowerPathClosed - Local stop | not_implemented |  |
| TC_E_35_CS | Stop transaction options - PowerPathClosed - Remote stop | not_implemented |  |
| TC_E_37_CS | Stop transaction options - PowerPathClosed - EV side disconnect | not_implemented |  |
| TC_E_08_CS | Stop transaction options - EnergyTransfer stopped - StopAuthorized | not_implemented |  |
| TC_E_22_CS | Stop transaction options - EnergyTransfer stopped - SuspendedEV | not_implemented |  |
| TC_E_14_CS | Stop transaction options - EVDisconnected - Charging Station side | not_implemented |  |
| TC_E_20_CS | Stop transaction options - EVDisconnected - EV side (able to charge | not_implemented |  |
| TC_E_54_CS | Stop transaction options - EVDisconnected - EV side (not able to | not_implemented |  |
| TC_E_15_CS | Stop transaction options - StopAuthorized - Local | not_implemented |  |
| TC_E_21_CS | Stop transaction options - StopAuthorized - Remote | not_implemented |  |
| TC_E_19_CS | Stop transaction options - ParkingBayUnoccupied | not_implemented |  |
| TC_E_24_CS | Disconnect cable on EV-side - Deauthorize transaction - | not_implemented |  |
| TC_E_25_CS | Disconnect cable on EV-side - Deauthorize transaction - | not_implemented |  |
| TC_E_26_CS | Disconnect cable on EV-side - Suspend transaction | not_implemented |  |
| TC_E_27_CS | Disconnect cable on EV-side - Suspend transaction - Fixed cable | not_implemented |  |
| TC_E_28_CS | Check Transaction status - TransactionId unknown | not_implemented |  |
| TC_E_29_CS | Check Transaction status - Transaction with id ongoing - with | not_implemented |  |
| TC_E_30_CS | Check Transaction status - Transaction with id ongoing - without | not_implemented |  |
| TC_E_31_CS | Check Transaction status - Transaction with id ended - with message | not_implemented |  |
| TC_E_32_CS | Check Transaction status - Transaction with id ended - without | not_implemented |  |
| TC_E_33_CS | Check Transaction status - Without transactionId - with message in | not_implemented |  |
| TC_E_34_CS | Check Transaction status - Without transactionId - without message | not_implemented |  |
| TC_E_40_CS | Offline Behaviour - Connection loss during transaction | not_implemented |  |
| TC_E_41_CS | Retry sending transaction message when failed - Max retry count | not_implemented |  |
| TC_E_50_CS | Retry sending transaction message when failed - Max retry count | not_implemented |  |
| TC_E_42_CS | Retry sending transaction message when failed - Success before | not_implemented |  |
| TC_E_51_CS | Retry sending transaction message when failed - Success before | not_implemented |  |
| TC_E_43_CS | Offline Behaviour - Transaction during offline period | not_implemented |  |
| TC_E_44_CS | Offline Behaviour - Stop transaction during offline period | not_implemented |  |
| TC_E_45_CS | Offline Behaviour - Stop transaction during offline period - Same | not_implemented |  |
| TC_E_46_CS | End of charging process 15118 | not_implemented |  |
| TC_E_100_CS | Transactions with fixed cost, energy or time - CSMS specifies | not_implemented |  |
| TC_E_101_CS | Transactions with fixed cost, energy or time - CSMS calculates | not_implemented |  |
| TC_E_102_CS | Transactions with fixed cost, energy or time - CSMS and CS both | not_implemented |  |
| TC_E_103_CS | Transactions with fixed cost, energy or time - CS calculates costs | not_implemented |  |
| TC_E_104_CS | Transactions with fixed cost, energy or time - CSMS calculates | not_implemented |  |
| TC_E_105_CS | Transactions with fixed cost, energy or time - CSMS specifies time | not_implemented |  |
| TC_E_106_CS | Transactions with fixed cost, energy or time - CS specifies energy | not_implemented |  |
| TC_E_107_CS | Transactions with fixed cost, energy or time - CS specifies time | not_implemented |  |
| TC_E_108_CS | Transactions with fixed cost, energy or time - CS calculates costs | not_implemented |  |
| TC_E_112_CS | Resuming transaction after interruption - TxResumptionTimeout not | not_implemented |  |
| TC_E_113_CS | Resuming transaction after interruption - TxResumptionTimeout not | not_implemented |  |
| TC_E_114_CS | Resuming transaction after interruption - Powerloss - | not_implemented |  |
| TC_E_115_CS | Resuming transaction after interruption - Powerloss - | not_implemented |  |
| TC_E_116_CS | Resuming transaction after interruption - Powerloss - | not_implemented |  |
| TC_F_01_CS | Remote start transaction - Cable plugin first | not_implemented |  |
| TC_F_02_CS | Remote start transaction - Remote start first - AuthorizeRemoteStart | not_implemented |  |
| TC_F_03_CS | Remote start transaction - Remote start first - AuthorizeRemoteStart | not_implemented |  |
| TC_F_04_CS | Remote start transaction - Remote start first - Cable plugin timeout | not_implemented |  |
| TC_F_05_CS | Remote unlock Connector - With ongoing transaction | not_implemented |  |
| TC_F_06_CS | Remote unlock Connector - Without ongoing transaction - Accepted | not_implemented |  |
| TC_F_07_CS | Remote unlock Connector - Without ongoing transaction - No cable | not_implemented |  |
| TC_F_08_CS | Remote stop transaction - Success | not_implemented |  |
| TC_F_09_CS | Remote stop transaction - Rejected | not_implemented |  |
| TC_F_10_CS | Remote unlock Connector - Without ongoing transaction - | not_implemented |  |
| TC_F_11_CS | Trigger message - MeterValues - Specific EVSE | not_implemented |  |
| TC_F_12_CS | Trigger message - MeterValues - All EVSE | not_implemented |  |
| TC_F_13_CS | Trigger message - TransactionEvent - Specific EVSE | not_implemented |  |
| TC_F_14_CS | Trigger message - TransactionEvent - All EVSE | not_implemented |  |
| TC_F_15_CS | Trigger message - LogStatusNotification - Idle | not_implemented |  |
| TC_F_16_CS | Trigger message - LogStatusNotification - Uploading | not_implemented |  |
| TC_F_17_CS | Trigger message - FirmwareStatusNotification - Specific EVSE not | not_implemented |  |
| TC_F_18_CS | Trigger message - FirmwareStatusNotification - Idle | not_implemented |  |
| TC_F_19_CS | Trigger message - FirmwareStatusNotification - Downloading | not_implemented |  |
| TC_F_20_CS | Trigger message - Heartbeat | not_implemented |  |
| TC_F_23_CS | Trigger message - StatusNotification - Specific EVSE - Available | not_implemented |  |
| TC_F_24_CS | Trigger message - StatusNotification - Specific EVSE - Occupied | not_implemented |  |
| TC_F_26_CS | Trigger message - BootNotification - Rejected | not_implemented |  |
| TC_F_27_CS | Trigger message - NotImplemented | not_implemented |  |
| TC_F_100_CS | Trigger message - CustomTrigger | not_implemented |  |
| TC_G_01_CS | Connector status Notification - Available to Occupied | not_implemented |  |
| TC_G_02_CS | Connector status Notification - Occupied to Available | not_implemented |  |
| TC_G_03_CS | Change Availability EVSE - Operative to inoperative | not_implemented |  |
| TC_G_04_CS | Change Availability EVSE - Inoperative to operative | not_implemented |  |
| TC_G_05_CS | Change Availability Charging Station - Operative to inoperative | not_implemented |  |
| TC_G_06_CS | Change Availability Charging Station - Inoperative to operative | not_implemented |  |
| TC_G_07_CS | Change Availability Connector - Operative to inoperative | not_implemented |  |
| TC_G_08_CS | Change Availability Connector - Inoperative to operative | not_implemented |  |
| TC_G_09_CS | Change Availability EVSE - Operative to operative | not_implemented |  |
| TC_G_10_CS | Change Availability EVSE - Inoperative to inoperative | not_implemented |  |
| TC_G_11_CS | Change Availability EVSE - With ongoing transaction | not_implemented |  |
| TC_G_12_CS | Change Availability Charging Station - Operative to operative | not_implemented |  |
| TC_G_13_CS | Change Availability Charging Station - Inoperative to inoperative | not_implemented |  |
| TC_G_14_CS | Change Availability Charging Station - With ongoing transaction | not_implemented |  |
| TC_G_15_CS | Change Availability Connector - Operative to operative | not_implemented |  |
| TC_G_16_CS | Change Availability Connector - Inoperative to inoperative | not_implemented |  |
| TC_G_17_CS | Change Availability Connector - With ongoing transaction | not_implemented |  |
| TC_G_18_CS | Change Availability EVSE - state persists across reboot | not_implemented |  |
| TC_G_19_CS | Change Availability Connector - state persists across reboot | not_implemented |  |
| TC_G_20_CS | Connector status Notification - Lock Failure | not_implemented |  |
| TC_G_21_CS | Change Availability Charging Station - state persists across reboot | not_implemented |  |
| TC_H_01_CS | Reserve a specific EVSE - Accepted - Valid idToken | not_implemented |  |
| TC_H_02_CS | Reserve a specific EVSE - Accepted - Different idToken | not_implemented |  |
| TC_H_03_CS | Reserve a specific EVSE - Occupied - EVSE Reserved | not_implemented |  |
| TC_H_04_CS | Reserve a specific EVSE - Occupied - EVSE Occupied | not_implemented |  |
| TC_H_06_CS | Reserve a specific EVSE - Unavailable | not_implemented |  |
| TC_H_07_CS | Reserve a specific EVSE - Reservation Ended / not used | not_implemented |  |
| TC_H_08_CS | Reserve an unspecified EVSE - Accepted | not_implemented |  |
| TC_H_09_CS | Reserve an unspecified EVSE - Occupied - EVSE Reserved | not_implemented |  |
| TC_H_10_CS | Reserve an unspecified EVSE - Occupied - EVSE Occupied | not_implemented |  |
| TC_H_12_CS | Reserve an unspecified EVSE - Unavailable | not_implemented |  |
| TC_H_13_CS | Reserve an unspecified EVSE - Rejected | not_implemented |  |
| TC_H_14_CS | Reserve an unspecified EVSE - Amount of EVSEs available equals the | not_implemented |  |
| TC_H_15_CS | Reserve a connector with a specific type - Success | not_implemented |  |
| TC_H_16_CS | Reserve a connector with a specific type - Amount of available | not_implemented |  |
| TC_H_17_CS | Cancel reservation of an EVSE - Success | not_implemented |  |
| TC_H_18_CS | Cancel reservation of an EVSE - Rejected | not_implemented |  |
| TC_H_19_CS | Reserve a specific EVSE - Use a reserved EVSE with GroupId | not_implemented |  |
| TC_H_21_CS | Charging Station cancels reservation when Unavailable | not_implemented |  |
| TC_H_22_CS | Reserve a specific EVSE - Configured to Reject | not_implemented |  |
| TC_H_23_CS | Reserve a specific EVSE - Replace reservation | not_implemented |  |
| TC_H_24_CS | Reserve an unspecified EVSE - GroupIdToken | not_implemented |  |
| TC_I_01_CS | Show EV Driver running total cost during charging - | not_implemented |  |
| TC_I_02_CS | Show EV Driver Final Total Cost After Charging | not_implemented |  |
| TC_I_07_CS | Show EV Driver running total cost during charging - | not_implemented |  |
| TC_I_100_CS | Set Default Tariff - validFrom | not_implemented |  |
| TC_I_101_CS | Set Default Tariff - startTimeOfDay, endTimeOfDay | not_implemented |  |
| TC_I_102_CS | Set Default Tariff - TariffMaxElements | not_implemented |  |
| TC_I_103_CS | Set Default Tariff - CS doesn’t support local cost calculation | not_implemented |  |
| TC_I_104_CS | Set Default Tariff - transaction with default tariff | not_implemented |  |
| TC_I_105_CS | Set Default Tariff - TariffConditionsSupported is false | not_implemented |  |
| TC_I_106_CS | Set Default Tariff - validations | not_implemented |  |
| TC_I_107_CS | Receive Driver Tariff - CS cannot process tariff - | not_implemented |  |
| TC_I_108_CS | Receive Driver Tariff - CS cannot process tariff - Deauthorize | not_implemented |  |
| TC_I_109_CS | Receive Driver Tariff - Goodflow | not_implemented |  |
| TC_I_110_CS | Clear Tariffs - DefaultTariff | not_implemented |  |
| TC_I_111_CS | Clear Tariffs - Tariff in use | not_implemented |  |
| TC_I_112_CS | Local Cost Calculation - Change transaction tariff - local cost | not_implemented |  |
| TC_I_113_CS | Local Cost Calculation - Change transaction tariff - | not_implemented |  |
| TC_I_114_CS | Local Cost Calculation - Change transaction tariff - | not_implemented |  |
| TC_I_115_CS | Local Cost Calculation - Change transaction tariff - | not_implemented |  |
| TC_I_116_CS | Local Cost Calculation - Change transaction tariff - goodflow | not_implemented |  |
| TC_I_117_CS | Local Cost Calculation - Change transaction tariff - validations | not_implemented |  |
| TC_I_118_CS | Cost Details of Transaction - no tariff conditions | not_implemented |  |
| TC_I_119_CS | Local Cost Calculation - Cost Details of Transaction - with tariff | not_implemented |  |
| TC_I_120_CS | Local Cost Calculation - Cost Details of Transaction - reservation | not_implemented |  |
| TC_I_121_CS | Local Cost Calculation - Cost Details of Transaction - | not_implemented |  |
| TC_J_01_CS | Clock-aligned Meter Values - No transaction ongoing | not_implemented |  |
| TC_J_02_CS | Clock-aligned Meter Values - Transaction ongoing | not_implemented |  |
| TC_J_03_CS | Clock-aligned Meter Values - EventType Ended | not_implemented |  |
| TC_J_04_CS | Clock-aligned Meter Values - Signed | not_implemented |  |
| TC_J_06_CS | Clock-aligned Meter Values - No Meter Values during transaction | not_implemented |  |
| TC_J_07_CS | Sampled Meter Values - EventType Started - EVSE known | not_implemented |  |
| TC_J_08_CS | Sampled Meter Values - Context Transaction.Begin - EVSE not known | not_implemented |  |
| TC_J_09_CS | Sampled Meter Values - EventType Updated | not_implemented |  |
| TC_J_10_CS | Sampled Meter Values - EventType Ended | not_implemented |  |
| TC_J_11_CS | Sampled Meter Values - Signed | not_implemented |  |
| TC_K_01_CS | Set Charging Profile - TxDefaultProfile - Specific EVSE | not_implemented |  |
| TC_K_02_CS | Set Charging Profile - TxProfile without ongoing transaction on the | not_implemented |  |
| TC_K_03_CS | Set Charging Profile - ChargingStationMaxProfile | not_implemented |  |
| TC_K_04_CS | Replace charging profile - With chargingProfileId | not_implemented |  |
| TC_K_05_CS | Clear Charging Profile - With chargingProfileId | not_implemented |  |
| TC_K_06_CS | Clear Charging Profile - With stackLevel/purpose combination for | not_implemented |  |
| TC_K_07_CS | Clear Charging Profile - With unknown stackLevel/purpose | not_implemented |  |
| TC_K_08_CS | Clear Charging Profile - Without previous charging profile | not_implemented |  |
| TC_K_09_CS | Clear Charging Profile - Clearing a TxDefaultProfile - With ongoing | not_implemented |  |
| TC_K_10_CS | Set Charging Profile - TxDefaultProfile - All EVSE | not_implemented |  |
| TC_K_11_CS | Set Charging Profile - Unable to set TxProfile on all EVSE at once | not_implemented |  |
| TC_K_12_CS | Set Charging Profile - ChargerRateUnit Rejected | not_implemented |  |
| TC_K_13_CS | Set Charging Profile - Persistent over reboot | not_implemented |  |
| TC_K_14_CS | Set Charging Profile - Unexisting EVSEid | not_implemented |  |
| TC_K_15_CS | Set Charging Profile - Not Supported | not_implemented |  |
| TC_K_16_CS | Set Charging Profile - Unknown transactionId | not_implemented |  |
| TC_K_19_CS | Set Charging Profile - ChargingProfileKind is Recurring | not_implemented |  |
| TC_K_21_CS | Set Charging Profile - ValidFrom | not_implemented |  |
| TC_K_22_CS | Set Charging Profile - ValidTo | not_implemented |  |
| TC_K_23_CS | Set Charging Profile - StartSchedule | not_implemented |  |
| TC_K_24_CS | Clear Charging Profile - With stackLevel/purpose combination for | not_implemented |  |
| TC_K_28_CS | Set Charging Profile - TxDefaultProfile with transaction ongoing | not_implemented |  |
| TC_K_29_CS | Get Charging Profile - EvseId 0 | not_implemented |  |
| TC_K_30_CS | Get Charging Profile - EvseId > 0 | not_implemented |  |
| TC_K_31_CS | Get Charging Profile - No EvseId | not_implemented |  |
| TC_K_32_CS | Get Charging Profile - chargingProfileId | not_implemented |  |
| TC_K_33_CS | Get Charging Profile - EvseId > 0 + stackLevel | not_implemented |  |
| TC_K_34_CS | Get Charging Profile - EvseId > 0 + chargingLimitSource | not_implemented |  |
| TC_K_35_CS | Get Charging Profile - EvseId > 0 + chargingProfilePurpose | not_implemented |  |
| TC_K_36_CS | Get Charging Profile - EvseId > 0 + chargingProfilePurpose + | not_implemented |  |
| TC_K_60_CS | Set Charging Profile - TxProfile with ongoing transaction on the | not_implemented |  |
| TC_K_37_CS | Remote start transaction with charging profile - Success | not_implemented |  |
| TC_K_38_CS | Remote start transaction with charging profile - Ignore | not_implemented |  |
| TC_K_39_CS | Get Composite Schedule - No ChargingProfile installed on Charging | not_implemented |  |
| TC_K_40_CS | Get Composite Schedule - Stacking ChargingProfiles | not_implemented |  |
| TC_K_41_CS | Get Composite Schedule - Combining chargingProfilePurposes | not_implemented |  |
| TC_K_42_CS | Get Composite Schedule - chargingRateUnit not supported | not_implemented |  |
| TC_K_47_CS | Get Composite Schedule - Unknown EVSEId | not_implemented |  |
| TC_K_52_CS | EMS Control - Set / Update External Charging Limit (not on a | not_implemented |  |
| TC_K_53_CS | Charging with load leveling based on High Level Communication - | not_implemented |  |
| TC_K_54_CS | Charging with load leveling based on High Level Communication - No | not_implemented |  |
| TC_K_56_CS | Charging with load leveling based on High Level Communication - | not_implemented |  |
| TC_K_57_CS | Renegotiating a Charging Schedule ISO 15118-2 - Initiated by EV | not_implemented |  |
| TC_K_58_CS | Renegotiating a Charging Schedule ISO 15118-2 - Initiated by CSMS | not_implemented |  |
| TC_K_100_CS | Set Charging Profile - maxOfflineDuration | not_implemented |  |
| TC_K_101_CS | Set Charging Profile - Change operation mode | not_implemented |  |
| TC_K_102_CS | Set Charging Profile - limitAtSoc | not_implemented |  |
| TC_K_103_CS | Set Charging Profile - Local time - TimeOffset | not_implemented |  |
| TC_K_104_CS | Set Charging Profile - PriorityCharging | not_implemented |  |
| TC_K_105_CS | Set Charging Profile - ChargingStationMaxProfile persistent over | not_implemented |  |
| TC_K_106_CS | Set Charging Profile - randomizedDelay | not_implemented |  |
| TC_K_107_CS | Set Charging Profile - randomizedDelay - validations | not_implemented |  |
| TC_K_108_CS | Set Charging Profile - randomizedDelay - random for each tx | not_implemented |  |
| TC_K_109_CS | EMS Control - Set Charging Profile - MaxExternalConstraintsId | not_implemented |  |
| TC_K_110_CS | EMS Control - Set Charging Profile - MaxExternalConstraintsId - | not_implemented |  |
| TC_K_112_CS | Get Composite Schedule - randomizedDelay | not_implemented |  |
| TC_K_113_CS | Renegotiating a Charging Schedule ISO 15118-20 - Initiated by | not_implemented |  |
| TC_K_114_CS | Renegotiating a Charging Schedule ISO 15118-20 - Initiated by EV | not_implemented |  |
| TC_K_115_CS | ISO 15118-20 Dynamic Control Mode - Success | not_implemented |  |
| TC_K_116_CS | Renegotiating a Charging Schedule ISO 15118-20 - Adjusting | not_implemented |  |
| TC_K_118_CS | Priority Charging - Requesting priority charging remotely | not_implemented |  |
| TC_K_119_CS | Priority Charging - Requesting priority charging locally | not_implemented |  |
| TC_K_120_CS | EMS Control - Smart Charging with EMS and LocalGeneration | not_implemented |  |
| TC_K_121_CS | Dynamic charging profiles from CSMS - Pull | not_implemented |  |
| TC_K_122_CS | Dynamic charging profiles from CSMS - Push | not_implemented |  |
| TC_K_123_CS | Dynamic charging profiles from CSMS - validations | not_implemented |  |
| TC_K_124_CS | Dynamic charging profiles by external system - No Dynamic | not_implemented |  |
| TC_K_125_CS | Dynamic charging profiles by external system - Dynamic charging | not_implemented |  |
| TC_K_129_CS | Set Charging Profile - PriorityCharging persistent over reboot | not_implemented |  |
| TC_K_130_CS | Set Charging Profile - PriorityCharging unsupported | not_implemented |  |
| TC_K_131_CS | Set Charging Profile - LocalGeneration unsupported | not_implemented |  |
| TC_K_132_CS | Set Charging Profile - useLocalTime unsupported | not_implemented |  |
| TC_K_133_CS | Set Charging Profile - RandomizedDelay unsupported | not_implemented |  |
| TC_K_134_CS | Set Charging Profile - LimitAtSoC unsupported | not_implemented |  |
| TC_K_135_CS | Idle operationMode - Set Charging Profile - EvseSleep unsupported | not_implemented |  |
| TC_K_136_CS | Set Charging Profile - Local time - TimeZone | not_implemented |  |
| TC_L_01_CS | Secure Firmware Update - Installation successful | not_implemented |  |
| TC_L_02_CS | Secure Firmware Update - InstallScheduled | not_implemented |  |
| TC_L_03_CS | Secure Firmware Update - DownloadScheduled | not_implemented |  |
| TC_L_05_CS | Secure Firmware Update - InvalidCertificate | not_implemented |  |
| TC_L_06_CS | Secure Firmware Update - InvalidSignature | not_implemented |  |
| TC_L_07_CS | Secure Firmware Update - DownloadFailed | not_implemented |  |
| TC_L_08_CS | Secure Firmware Update - InstallVerificationFailed or | not_implemented |  |
| TC_L_10_CS | Secure Firmware Update - AcceptedCanceled | not_implemented |  |
| TC_L_11_CS | Secure Firmware Update - Unable to cancel | not_implemented |  |
| TC_L_12_CS | Secure Firmware Update - Unable to download/install firmware with | not_implemented |  |
| TC_L_13_CS | Secure Firmware Update - Unable to download/install firmware with | not_implemented |  |
| TC_L_14_CS | Secure Firmware Update - Unable to install and activate firmware | not_implemented |  |
| TC_L_15_CS | Secure Firmware Update - Unable to install and activate firmware | not_implemented |  |
| TC_L_16_CS | Secure Firmware Update - Able to update firmware with ongoing | not_implemented |  |
| TC_L_18_CS | Secure Firmware Update - Missing firmware signing certificate and | not_implemented |  |
| TC_M_01_CS | Install CA certificate - CSMSRootCertificate | not_implemented |  |
| TC_M_02_CS | Install CA certificate - ManufacturerRootCertificate | not_implemented |  |
| TC_M_03_CS | Install CA certificate - V2GRootCertificate | not_implemented |  |
| TC_M_04_CS | Install CA certificate - MORootCertificate | not_implemented |  |
| TC_M_07_CS | Install CA certificate - Rejected - Certificate invalid | not_implemented |  |
| TC_M_09_CS | Install CA certificate - AdditionalRootCertificateCheck - Rejected | not_implemented |  |
| TC_M_30_CS | Install CA certificate - AdditionalRootCertificateCheck - Reconnect | not_implemented |  |
| TC_M_31_CS | Install CA certificate - AdditionalRootCertificateCheck - Reconnect | not_implemented |  |
| TC_M_12_CS | Retrieve certificates from Charging Station - CSMSRootCertificate | not_implemented |  |
| TC_M_13_CS | Retrieve certificates from Charging Station - | not_implemented |  |
| TC_M_14_CS | Retrieve certificates from Charging Station - V2GRootCertificate | not_implemented |  |
| TC_M_15_CS | Retrieve certificates from Charging Station - V2GCertificateChain | not_implemented |  |
| TC_M_16_CS | Retrieve certificates from Charging Station - MORootCertificate | not_implemented |  |
| TC_M_17_CS | Retrieve certificates from Charging Station - CSMSRootCertificate & | not_implemented |  |
| TC_M_18_CS | Retrieve certificates from Charging Station - All certificateTypes | not_implemented |  |
| TC_M_19_CS | Retrieve certificates from Charging Station - No matching certificate | not_implemented |  |
| TC_M_20_CS | Delete a certificate from a Charging Station - Success | not_implemented |  |
| TC_M_22_CS | Delete a certificate from a Charging Station - No matching certificate | not_implemented |  |
| TC_M_23_CS | Delete a certificate from a Charging Station - Unable to delete the | not_implemented |  |
| TC_M_24_CS | Get Charging Station Certificate status - Success | not_implemented |  |
| TC_M_25_CS | Get Charging Station Certificate status - Rejected | not_implemented |  |
| TC_M_26_CS | Certificate Installation EV - ISO15118-2 - Success | not_implemented |  |
| TC_M_27_CS | Certificate Installation EV - Failed | not_implemented |  |
| TC_M_28_CS | Certificate Update EV - Success | not_implemented |  |
| TC_M_29_CS | Certificate Update EV - Failed | not_implemented |  |
| TC_M_100_CS | Certificate Installation EV - ISO 15118-20 - Success | not_implemented |  |
| TC_M_101_CS | Install CA certificate - OEMRootCertificate | not_implemented |  |
| TC_N_01_CS | Get Monitoring Report - with monitoringCriteria | not_implemented |  |
| TC_N_02_CS | Get Monitoring Report - with component/variable | not_implemented |  |
| TC_N_03_CS | Get Monitoring Report - with component criteria and | not_implemented |  |
| TC_N_04_CS | Get Monitoring Report - for unknown component criteria | not_implemented |  |
| TC_N_05_CS | Set Monitoring Base - success | not_implemented |  |
| TC_N_06_CS | Set Monitoring Base - test removal custom monitors | not_implemented |  |
| TC_N_07_CS | Set Monitoring Base - for unknown base type | not_implemented |  |
| TC_N_08_CS | Set Variable Monitoring - one setMonitoringData element | not_implemented |  |
| TC_N_09_CS | Set Variable Monitoring - Multiple elements on different component | not_implemented |  |
| TC_N_10_CS | Set Variable Monitoring - Multiple monitors on the same component | not_implemented |  |
| TC_N_11_CS | Set Variable Monitoring - Unknown component | not_implemented |  |
| TC_N_12_CS | Set Variable Monitoring - Value out of range - Delta monitor | not_implemented |  |
| TC_N_13_CS | Set Variable Monitoring - Value out of range - Threshold monitor | not_implemented |  |
| TC_N_15_CS | Set Variable Monitoring - Duplicate Variable type/severity | not_implemented |  |
| TC_N_16_CS | Set Monitoring Level - Success | not_implemented |  |
| TC_N_17_CS | Set Monitoring Level - Out of range | not_implemented |  |
| TC_N_18_CS | Clear Monitoring - Success | not_implemented |  |
| TC_N_19_CS | Clear Monitoring - Not found | not_implemented |  |
| TC_N_20_CS | Alert Event - Threshold value exceeded | not_implemented |  |
| TC_N_21_CS | Alert Event - Caused by hardwired trigger | not_implemented |  |
| TC_N_22_CS | Offline Notification - OfflineMonitoringEventQueuingSeverity set | not_implemented |  |
| TC_N_23_CS | Offline Notification - OfflineMonitoringEventQueuingSeverity set | not_implemented |  |
| TC_N_24_CS | Set Variable Monitoring - Periodic event | not_implemented |  |
| TC_N_25_CS | Retrieve Log Information - Diagnostics Log - Success | not_implemented |  |
| TC_N_26_CS | Retrieve Log Information - Diagnostics Log - Upload failed | not_implemented |  |
| TC_N_27_CS | Get Customer Information - Accepted + data | not_implemented |  |
| TC_N_28_CS | Get Customer Information - Accepted + no data | not_implemented |  |
| TC_N_29_CS | Get Customer Information - Not Accepted | not_implemented |  |
| TC_N_30_CS | Clear Customer Information - Clear and report + data | not_implemented |  |
| TC_N_31_CS | Clear Customer Information - Clear and report + no data | not_implemented |  |
| TC_N_32_CS | Clear Customer Information - Clear and no report | not_implemented |  |
| TC_N_62_CS | Clear Customer Information - Clear and report - customerIdentifier | not_implemented |  |
| TC_N_63_CS | Clear Customer Information - Clear and report - customerCertificate | not_implemented |  |
| TC_N_33_CS | Clear Customer Information - Invalid | not_implemented |  |
| TC_N_34_CS | Retrieve Log Information - Rejected | not_implemented |  |
| TC_N_35_CS | Retrieve Log Information - Security Log - Success | not_implemented |  |
| TC_N_36_CS | Retrieve Log Information - Second Request | not_implemented |  |
| TC_N_37_CS | Set Variable Monitoring - Unknown Variable | not_implemented |  |
| TC_N_38_CS | Set Variable Monitoring - Not supported MonitorType | not_implemented |  |
| TC_N_39_CS | Set Variable Monitoring - Component/Variable combination does | not_implemented |  |
| TC_N_40_CS | Set Variable Monitoring - Replace Variable Monitor | not_implemented |  |
| TC_N_41_CS | Set Variable Monitoring - Return to FactoryDefault | not_implemented |  |
| TC_N_43_CS | Set Variable Monitoring - First SetMonitoringData and third | not_implemented |  |
| TC_N_44_CS | Clear Monitoring - Rejected | not_implemented |  |
| TC_N_45_CS | Alert Event - Delta value exceeded | not_implemented |  |
| TC_N_47_CS | Get Monitoring report - Report all | not_implemented |  |
| TC_N_48_CS | Alert Event - Variable monitoring on write only | not_implemented |  |
| TC_N_61_CS | Alert Event - Variable monitoring on numeric | not_implemented |  |
| TC_N_51_CS | Set Variable Monitoring - Modifying a VariableMonitor and trigger | not_implemented |  |
| TC_N_52_CS | Set Variable Monitoring - Removing a VariableMonitor | not_implemented |  |
| TC_N_53_CS | Alert Event - Persistant over reboot | not_implemented |  |
| TC_N_56_CS | Alert Event - Delta value NOT numeric exceeded | not_implemented |  |
| TC_N_100_CS | Retrieve Log Information - DataCollectorLog - Success | not_implemented |  |
| TC_N_101_CS | Retrieve Log Information - validations | not_implemented |  |
| TC_N_102_CS | Retrieve Log Information - Authentication - HTTP | not_implemented |  |
| TC_N_103_CS | Retrieve Log Information - Authentication - HTTPS | not_implemented |  |
| TC_N_104_CS | Get Monitoring report - TargetDeltaMonitoring | not_implemented |  |
| TC_N_105_CS | Set Variable Monitoring - Set Frequent Periodic Variable Monitoring | not_implemented |  |
| TC_N_106_CS | Set Variable Monitoring - Set Frequent Periodic Variable Monitoring | not_implemented |  |
| TC_N_108_CS | Set Variable Monitoring - Close Periodic Event Streams | not_implemented |  |
| TC_N_109_CS | Set Variable Monitoring - Adjust Periodic Event Streams | not_implemented |  |
| TC_O_01_CS | Set Display Message - Success | not_implemented |  |
| TC_O_02_CS | Get all Display Messages - Success | not_implemented |  |
| TC_O_03_CS | Get all Display Messages - No DisplayMessages configured | not_implemented |  |
| TC_O_04_CS | Clear Display Message - Success | not_implemented |  |
| TC_O_05_CS | Clear Display Message - Unknown Key | not_implemented |  |
| TC_O_06_CS | Set Display Message - Specific transaction - Success | not_implemented |  |
| TC_O_07_CS | Get a Specific Display Message - Id | not_implemented |  |
| TC_O_08_CS | Get a Specific Display Message - Priority | not_implemented |  |
| TC_O_09_CS | Get a Specific Display Message - State | not_implemented |  |
| TC_O_10_CS | Set Display Message - Specific transaction - UnknownTransaction | not_implemented |  |
| TC_O_11_CS | Get a Specific Display Message - Unknown parameters | not_implemented |  |
| TC_O_12_CS | Set Display Message - Replace DisplayMessage | not_implemented |  |
| TC_O_13_CS | Set Display Message - Display message at StartTime | not_implemented |  |
| TC_O_14_CS | Set Display Message - Remove message after EndTime | not_implemented |  |
| TC_O_17_CS | Set Display Message - NotSupportedPriority | not_implemented |  |
| TC_O_18_CS | Set Display Message - NotSupportedState | not_implemented |  |
| TC_O_19_CS | Set Display Message - NotSupportedMessageFormat | not_implemented |  |
| TC_O_20_CS | Set Display Message - Persistent over reboot | not_implemented |  |
| TC_O_22_CS | Set Display Message - Multiple In front priority | not_implemented |  |
| TC_O_24_CS | Set Display Message - Second Alwaysfront priority | not_implemented |  |
| TC_O_27_CS | Set Display Message - Specific transaction - Display message at | not_implemented |  |
| TC_O_28_CS | Set Display Message - Specific transaction - Remove message after | not_implemented |  |
| TC_O_30_CS | Set Display Message - Specific transaction - Multiple In front priority | not_implemented |  |
| TC_O_32_CS | Set Display Message - Specific transaction - Second Alwaysfront | not_implemented |  |
| TC_O_33_CS | Get a Specific Display Message - No DisplayMessages configured | not_implemented |  |
| TC_O_34_CS | Get a Specific Display Message - Known Id, but not matching State | not_implemented |  |
| TC_O_35_CS | Get a Specific Display Message - Known Id, but not matching Priority | not_implemented |  |
| TC_O_36_CS | Set Display Message - State Charging | not_implemented |  |
| TC_O_37_CS | Set Display Message - State Idle | not_implemented |  |
| TC_O_38_CS | Set Display Message - State Unavailable | not_implemented |  |
| TC_O_39_CS | Set Display Message - State Faulted | not_implemented |  |
| TC_O_100_CS | Set Display Message - unsupported language | not_implemented |  |
| TC_O_101_CS | Set Display Message - Language preference of the EV Driver | not_implemented |  |
| TC_P_01_CS | Data Transfer to the Charging Station - Rejected / Unknown VendorId | not_implemented |  |
| TC_P_03_CS | CustomData - Receive custom data | not_implemented |  |
| TC_P_04_CS | Able to receive customData - ChargingProfile | not_implemented |  |
| TC_Q_100_CS | V2X Authorisation - ISO15118-20 - V2X Tx Measurands defined | not_implemented |  |
| TC_Q_101_CS | V2X Authorisation - ISO15118-20 - Processing charging needs | not_implemented |  |
| TC_Q_102_CS | V2X Authorisation - ISO15118-20 - Charging only (V2X control) | not_implemented |  |
| TC_Q_103_CS | V2X Authorisation - ISO15118-20 - Charging needs rejected | not_implemented |  |
| TC_Q_104_CS | V2X Authorisation - ISO15118-20 - Scheduled Control | not_implemented |  |
| TC_Q_107_CS | V2X Authorisation - ISO15118-20 - Charging only (V2X control) | not_implemented |  |
| TC_Q_109_CS | Central dynamic schedule control with setpoint - push | not_implemented |  |
| TC_Q_110_CS | Central V2X control with dynamic CSMS setpoint - pull | not_implemented |  |
| TC_Q_111_CS | External V2X control - with a charging profile from CSMS - setpoint | not_implemented |  |
| TC_Q_112_CS | External V2X control - with a charging profile from CSMS - limit | not_implemented |  |
| TC_Q_113_CS | External V2X control - with a charging profile from CSMS - Duration | not_implemented |  |
| TC_Q_114_CS | External V2X control - with a charging profile from an External | not_implemented |  |
| TC_Q_115_CS | External V2X control - with a charging profile from an External | not_implemented |  |
| TC_Q_116_CS | External V2X control - with a charging profile from an External | not_implemented |  |
| TC_Q_117_CS | Frequency Support - Central V2X control - push | not_implemented |  |
| TC_Q_118_CS | Frequency Support - Central V2X control - Duration expired | not_implemented |  |
| TC_Q_119_CS | Frequency Support - Local V2X control - Charging profile | not_implemented |  |
| TC_Q_120_CS | Frequency Support - Local V2X control - AFRR support | not_implemented |  |
| TC_Q_122_CS | Local V2X control for load balancing - threshold validations | not_implemented |  |
| TC_Q_123_CS | Local V2X control for load balancing - not supported | not_implemented |  |
| TC_Q_125_CS | Idle operationMode - Idle, minimizing energy consumption - Idle | not_implemented |  |
| TC_Q_126_CS | Idle operationMode - Idle, minimizing energy consumption - Idle | not_implemented |  |
| TC_Q_127_CS | Idle operationMode - Idle, minimizing energy consumption - | not_implemented |  |
| TC_Q_128_CS | Going offline during V2X operation - invalidAfterOfflineDuration = | not_implemented |  |
| TC_Q_130_CS | V2X Authorisation - ISO15118-20 - has | not_implemented |  |
| TC_R_100_CS | Configure DER control - Persistent DERControls | not_implemented |  |
| TC_R_101_CS | Configure DER control - Device model | not_implemented |  |
| TC_R_102_CS | Configure DER control - Clearing controlTypes | not_implemented |  |
| TC_R_103_CS | Configure DER control - Validations | not_implemented |  |
| TC_R_104_CS | Configure DER control - Superseding future DER control | not_implemented |  |
| TC_R_105_CS | Configure DER control - Superseding active DER control | not_implemented |  |
| TC_R_106_CS | Configure DER control - Active DER control supersedes new DER | not_implemented |  |
| TC_R_108_CS | Charging station reporting a DER event | not_implemented |  |
| TC_S_102_CS | Battery Swap - Remote Start - not enough batteries | not_implemented |  |
| TC_S_104_CS | Battery Swap - Charging - Variables validation | not_implemented |  |
| TC_S_105_CS | Battery Swap - Charging - Battery Swap Charging | not_implemented |  |
