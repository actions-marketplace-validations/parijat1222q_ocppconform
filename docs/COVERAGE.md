# Coverage: charge-point cases of OCPP 2.0.1 Part 6 (FINAL, 2023-06-30)

Every charge-point case of Part 6 is listed below with its block, table and status.
All 230 are implemented in this repository and pass in the simulated suite.
On top of the 2023 list the suite also registers 193 cases that Edition 4 added to 2.0.1 (TC_A_12_CS, TC_B_14_CS, TC_B_16_CS, TC_B_17_CS, TC_B_18_CS, TC_B_19_CS, TC_B_24_CS, TC_B_54_CS, TC_B_55_CS, TC_B_56_CS, TC_C_100_CS, TC_C_14_CS, TC_C_21_CS, TC_C_22_CS, TC_C_23_CS, TC_C_24_CS, TC_C_25_CS, TC_C_27_CS, TC_C_28_CS, TC_C_29_CS, TC_C_30_CS, TC_C_31_CS, TC_C_40_CS, TC_C_43_CS, TC_C_50_CS, TC_C_51_CS, TC_C_52_CS, TC_C_53_CS, TC_C_54_CS, TC_C_55_CS, TC_C_58_CS, TC_D_01_CS, TC_D_02_CS, TC_D_03_CS, TC_D_04_CS, TC_D_05_CS, TC_D_06_CS, TC_D_07_CS, TC_D_08_CS, TC_D_10_CS, TC_E_46_CS, TC_G_20_CS, TC_H_01_CS, TC_H_02_CS, TC_H_03_CS, TC_H_04_CS, TC_H_06_CS, TC_H_07_CS, TC_H_08_CS, TC_H_09_CS, TC_H_10_CS, TC_H_12_CS, TC_H_13_CS, TC_H_14_CS, TC_H_15_CS, TC_H_16_CS, TC_H_17_CS, TC_H_18_CS, TC_H_19_CS, TC_H_21_CS, TC_H_22_CS, TC_H_23_CS, TC_H_24_CS, TC_I_01_CS, TC_I_02_CS, TC_I_07_CS, TC_K_01_CS, TC_K_02_CS, TC_K_03_CS, TC_K_04_CS, TC_K_05_CS, TC_K_06_CS, TC_K_07_CS, TC_K_08_CS, TC_K_09_CS, TC_K_10_CS, TC_K_11_CS, TC_K_12_CS, TC_K_13_CS, TC_K_14_CS, TC_K_15_CS, TC_K_16_CS, TC_K_19_CS, TC_K_21_CS, TC_K_22_CS, TC_K_23_CS, TC_K_24_CS, TC_K_28_CS, TC_K_29_CS, TC_K_30_CS, TC_K_31_CS, TC_K_32_CS, TC_K_33_CS, TC_K_34_CS, TC_K_35_CS, TC_K_36_CS, TC_K_37_CS, TC_K_39_CS, TC_K_40_CS, TC_K_41_CS, TC_K_42_CS, TC_K_47_CS, TC_K_52_CS, TC_K_53_CS, TC_K_54_CS, TC_K_56_CS, TC_K_57_CS, TC_K_58_CS, TC_K_60_CS, TC_M_03_CS, TC_M_04_CS, TC_M_14_CS, TC_M_15_CS, TC_M_16_CS, TC_M_24_CS, TC_M_25_CS, TC_M_26_CS, TC_M_27_CS, TC_M_28_CS, TC_M_29_CS, TC_N_01_CS, TC_N_02_CS, TC_N_03_CS, TC_N_04_CS, TC_N_05_CS, TC_N_06_CS, TC_N_07_CS, TC_N_08_CS, TC_N_09_CS, TC_N_10_CS, TC_N_11_CS, TC_N_12_CS, TC_N_13_CS, TC_N_15_CS, TC_N_16_CS, TC_N_17_CS, TC_N_18_CS, TC_N_19_CS, TC_N_20_CS, TC_N_21_CS, TC_N_22_CS, TC_N_23_CS, TC_N_24_CS, TC_N_29_CS, TC_N_33_CS, TC_N_34_CS, TC_N_37_CS, TC_N_38_CS, TC_N_39_CS, TC_N_40_CS, TC_N_41_CS, TC_N_43_CS, TC_N_44_CS, TC_N_45_CS, TC_N_47_CS, TC_N_48_CS, TC_N_51_CS, TC_N_52_CS, TC_N_53_CS, TC_N_56_CS, TC_N_61_CS, TC_O_01_CS, TC_O_02_CS, TC_O_03_CS, TC_O_04_CS, TC_O_05_CS, TC_O_06_CS, TC_O_07_CS, TC_O_08_CS, TC_O_09_CS, TC_O_10_CS, TC_O_11_CS, TC_O_12_CS, TC_O_13_CS, TC_O_14_CS, TC_O_17_CS, TC_O_18_CS, TC_O_19_CS, TC_O_20_CS, TC_O_22_CS, TC_O_24_CS, TC_O_27_CS, TC_O_28_CS, TC_O_30_CS, TC_O_32_CS, TC_O_33_CS, TC_O_34_CS, TC_O_35_CS, TC_O_36_CS, TC_O_37_CS, TC_O_38_CS, TC_O_39_CS, TC_P_04_CS); they count on the Edition 4 line below, not on the 2023 one.

| Case | Block | Table | Title | Status |
| --- | --- | --- | --- | --- |
| TC_A_01_CS | A | 1 | Basic Authentication - Valid username/password combination | implemented |
| TC_A_04_CS | A | 2 | TLS - server-side certificate - Valid certificate | implemented |
| TC_A_05_CS | A | 3 | TLS - server-side certificate - Invalid certificate | implemented |
| TC_A_06_CS | A | 4 | TLS - server-side certificate - TLS version too low | implemented |
| TC_A_07_CS | A | 5 | TLS - Client-side certificate - valid certificate | implemented |
| TC_A_09_CS | A | 6 | Update Charging Station Password for HTTP Basic Authentication - Accepted | implemented |
| TC_A_10_CS | A | 7 | Update Charging Station Password for HTTP Basic Authentication - Rejected | implemented |
| TC_A_11_CS | A | 8 | Update Charging Station Certificate by request of CSMS - Success - Charging Station Certificate | implemented |
| TC_A_14_CS | A | 9 | Update Charging Station Certificate by request of CSMS - Invalid certificate | implemented |
| TC_A_15_CS | A | 10 | Update Charging Station Certificate by request of CSMS - SignCertificateRequest Rejected | implemented |
| TC_A_23_CS | A | 11 | Update Charging Station Certificate by request of CSMS - CertificateSignedRequest Timeout | implemented |
| TC_A_19_CS | A | 12 | Upgrade Charging Station Security Profile - Accepted | implemented |
| TC_A_20_CS | A | 13 | Upgrade Charging Station Security Profile - No valid CSMSRootCertificate installed | implemented |
| TC_A_21_CS | A | 14 | Upgrade Charging Station Security Profile - No valid ChargingStationCertificate installed | implemented |
| TC_A_22_CS | A | 15 | Upgrade Charging Station Security Profile - Downgrade security profile - Rejected | implemented |
| TC_B_01_CS | B | 16 | Cold Boot Charging Station - Accepted | implemented |
| TC_B_02_CS | B | 17 | Cold Boot Charging Station - Pending | implemented |
| TC_B_03_CS | B | 18 | Cold Boot Charging Station - Rejected | implemented |
| TC_B_30_CS | B | 19 | Cold Boot Charging Station - Pending/Rejected - SecurityError | implemented |
| TC_B_06_CS | B | 20 | Get Variables - single value | implemented |
| TC_B_07_CS | B | 21 | Get Variables - multiple values | implemented |
| TC_B_32_CS | B | 22 | Get Variables - Unknown component | implemented |
| TC_B_33_CS | B | 23 | Get Variables - Unknown variable | implemented |
| TC_B_34_CS | B | 24 | Get Variables - Not supported attribute type | implemented |
| TC_B_08_CS | B | 25 | Get Variables - limit to maximum number of values | implemented |
| TC_B_09_CS | B | 26 | Set Variables - single value | implemented |
| TC_B_10_CS | B | 27 | Set Variables - multiple values | implemented |
| TC_B_35_CS | B | 28 | Set Variables - Unknown component | implemented |
| TC_B_36_CS | B | 29 | Set Variables - Unknown variable | implemented |
| TC_B_37_CS | B | 30 | Set Variables - Not supported attribute type | implemented |
| TC_B_11_CS | B | 31 | Set Variables - invalidly formatted values | implemented |
| TC_B_39_CS | B | 32 | Set Variables - Read-only | implemented |
| TC_B_12_CS | B | 33 | Get Base Report - ConfigurationInventory | implemented |
| TC_B_13_CS | B | 34 | Get Base Report - FullInventory | implemented |
| TC_B_15_CS | B | 35 | Get Base Report - Not Supported base report | implemented |
| TC_B_20_CS | B | 36 | Reset Charging Station - Without ongoing transaction - OnIdle | implemented |
| TC_B_21_CS | B | 37 | Reset Charging Station - With Ongoing Transaction - OnIdle | implemented |
| TC_B_22_CS | B | 38 | Reset Charging Station - With Ongoing Transaction - Immediate | implemented |
| TC_B_23_CS | B | 39 | Reset Charging Station - Unavailable persists reset | implemented |
| TC_B_41_CS | B | 40 | Reset Charging Station - With multiple ongoing transactions - OnIdle | implemented |
| TC_B_25_CS | B | 41 | Reset EVSE - Without ongoing transaction | implemented |
| TC_B_26_CS | B | 42 | Reset EVSE - With Ongoing Transaction - OnIdle | implemented |
| TC_B_27_CS | B | 43 | Reset EVSE - With Ongoing Transaction - Immediate | implemented |
| TC_B_28_CS | B | 44 | Reset EVSE - Not Supported | implemented |
| TC_B_29_CS | B | 45 | Reset EVSE - With ongoing transaction - Not Supported | implemented |
| TC_B_43_CS | B | 46 | Set new NetworkConnectionProfile - Rejected | implemented |
| TC_B_45_CS | B | 47 | Migrate to new ConnectionProfile - Success - Same CSMS Root | implemented |
| TC_B_46_CS | B | 48 | Migrate to new ConnectionProfile - Fallback mechanism - Same CSMS Root | implemented |
| TC_B_47_CS | B | 49 | Migrate to new ConnectionProfile - Fallback after NetworkProfileConnectionAttempts per | implemented |
| TC_B_49_CS | B | 50 | Migrate to new ConnectionProfile - Fallback after NetworkProfileConnectionAttempts per | implemented |
| TC_B_50_CS | B | 51 | Migrate to new ConnectionProfile - Success - New CSMS Root - New CSMS | implemented |
| TC_B_51_CS | B | 52 | Status change during offline period - > Offline Threshold | implemented |
| TC_B_52_CS | B | 53 | Status change during offline period - < Offline Threshold | implemented |
| TC_B_53_CS | B | 54 | Get Base Report - Test mandatory DM variables via FullInventory | implemented |
| TC_B_57_CS | B | 55 | Network Reconnection - After connection loss | implemented |
| TC_C_02_CS | C | 56 | Local start transaction - Authorization Invalid/Unknown | implemented |
| TC_C_05_CS | C | 57 | Local start transaction - Authorization invalid - Cable lock | implemented |
| TC_C_04_CS | C | 58 | Local Stop Transaction - Different idToken | implemented |
| TC_C_06_CS | C | 59 | Local start transaction - Authorization Blocked | implemented |
| TC_C_07_CS | C | 60 | Local start transaction - Authorization Expired | implemented |
| TC_C_08_CS | C | 61 | Authorization through authorization cache - Accepted | implemented |
| TC_C_09_CS | C | 62 | Authorization through authorization cache - Invalid & Not Accepted | implemented |
| TC_C_10_CS | C | 63 | Authorization through authorization cache - Blocked | implemented |
| TC_C_11_CS | C | 64 | Authorization through authorization cache - Expired | implemented |
| TC_C_12_CS | C | 65 | Authorization through authorization cache - Invalid & Accepted | implemented |
| TC_C_13_CS | C | 66 | Authorization through authorization cache - Accepted but cable not connected yet. | implemented |
| TC_C_15_CS | C | 67 | Authorization through authorization cache - StopTxOnInvalidId = false, MaxEnergyOnInvalidId > 0 | implemented |
| TC_C_16_CS | C | 68 | Authorization through authorization cache - StopTxOnInvalidId = true | implemented |
| TC_C_17_CS | C | 69 | Authorization through authorization cache - StopTxOnInvalidId = false | implemented |
| TC_C_18_CS | C | 70 | Authorization through authorization cache - StopTxOnInvalidId = true, MaxEnergyOnInvalidId > 0 | implemented |
| TC_C_57_CS | C | 71 | Authorization through authorization cache - AuthCacheDisablePostAuthorize | implemented |
| TC_C_32_CS | C | 72 | Store Authorization Data in the Authorization Cache - Persistent over reboot | implemented |
| TC_C_33_CS | C | 73 | Store Authorization Data in the Authorization Cache - Update on AuthorizeResponse | implemented |
| TC_C_34_CS | C | 74 | Store Authorization Data in the Authorization Cache - Update on TransactionResponse | implemented |
| TC_C_36_CS | C | 75 | Store Authorization Data in the Authorization Cache - AuthCacheCtrlr.LocalPreAuthorize = false | implemented |
| TC_C_37_CS | C | 76 | Clear Authorization Data in Authorization Cache - Accepted | implemented |
| TC_C_38_CS | C | 77 | Clear Authorization Data in Authorization Cache - Rejected | implemented |
| TC_C_39_CS | C | 78 | Authorization by GroupId - Success | implemented |
| TC_C_41_CS | C | 79 | Authorization by GroupId - Success with Authorization Cache | implemented |
| TC_C_42_CS | C | 80 | Authorization by GroupId - Not stopped by GroupId | implemented |
| TC_C_44_CS | C | 81 | Authorization by GroupId - Invalid status with Authorization Cache | implemented |
| TC_C_45_CS | C | 82 | Authorization by GroupId - Master pass - Not able to start transaction + groupId | implemented |
| TC_C_46_CS | C | 83 | Store Authorization Data in the Authorization Cache - AuthCacheLifeTime | implemented |
| TC_C_47_CS | C | 84 | Stop Transaction with a Master Pass - With UI - All transactions | implemented |
| TC_C_48_CS | C | 85 | Stop Transaction with a Master Pass - With UI - With UI - Specific transactions | implemented |
| TC_C_49_CS | C | 86 | Stop Transaction with a Master Pass - Without UI | implemented |
| TC_C_26_CS | C | 87 | Offline Authorization - Unknown Id | implemented |
| TC_C_56_CS | C | 88 | Local start transaction - Authorization Unknown | implemented |
| TC_E_01_CS | E | 89 | Start transaction options - PowerPathClosed | implemented |
| TC_E_02_CS | E | 90 | Start transaction options - EnergyTransfer | implemented |
| TC_E_09_CS | E | 91 | Start transaction options - EVConnected | implemented |
| TC_E_10_CS | E | 92 | Start transaction options - Authorized - Local | implemented |
| TC_E_13_CS | E | 93 | Start transaction options - Authorized - Remote | implemented |
| TC_E_11_CS | E | 94 | Start transaction options - DataSigned | implemented |
| TC_E_12_CS | E | 95 | Start transaction options - ParkingBayOccupied | implemented |
| TC_E_16_CS | E | 96 | Stop transaction options - Deauthorized - Invalid idToken | implemented |
| TC_E_17_CS | E | 97 | Stop transaction options - Deauthorized - EV side disconnect | implemented |
| TC_E_39_CS | E | 98 | Stop transaction options - Deauthorized - timeout | implemented |
| TC_E_03_CS | E | 99 | Local start transaction - Cable plugin first - Success | implemented |
| TC_E_04_CS | E | 100 | Local start transaction - Authorization first - Success | implemented |
| TC_E_05_CS | E | 101 | Local start transaction - Authorization first - Cable plugin timeout | implemented |
| TC_E_38_CS | E | 102 | Local start transaction - EV not ready | implemented |
| TC_E_52_CS | E | 103 | Local start transaction - Authorization first - DisableRemoteAuthorization | implemented |
| TC_E_06_CS | E | 104 | Local Stop Transaction - Accepted | implemented |
| TC_E_07_CS | E | 105 | Stop transaction options - PowerPathClosed - Local stop | implemented |
| TC_E_35_CS | E | 106 | Stop transaction options - PowerPathClosed - Remote stop | implemented |
| TC_E_37_CS | E | 107 | Stop transaction options - PowerPathClosed - EV side disconnect | implemented |
| TC_E_08_CS | E | 108 | Stop transaction options - EnergyTransfer stopped - StopAuthorized | implemented |
| TC_E_22_CS | E | 109 | Stop transaction options - EnergyTransfer stopped - SuspendedEV | implemented |
| TC_E_14_CS | E | 110 | Stop transaction options - EVDisconnected - Charging Station side | implemented |
| TC_E_20_CS | E | 111 | Stop transaction options - EVDisconnected - EV side (able to charge IEC 61851-1 EV) | implemented |
| TC_E_54_CS | E | 112 | Stop transaction options - EVDisconnected - EV side (not able to charge IEC 61851-1 EV) | implemented |
| TC_E_15_CS | E | 113 | Stop transaction options - StopAuthorized - Local | implemented |
| TC_E_21_CS | E | 114 | Stop transaction options - StopAuthorized - Remote | implemented |
| TC_E_19_CS | E | 115 | Stop transaction options - ParkingBayUnoccupied | implemented |
| TC_E_24_CS | E | 116 | Disconnect cable on EV-side - Deauthorize transaction - UnlockOnEVSideDisconnect is true | implemented |
| TC_E_25_CS | E | 117 | Disconnect cable on EV-side - Deauthorize transaction - UnlockOnEVSideDisconnect is false | implemented |
| TC_E_26_CS | E | 118 | Disconnect cable on EV-side - Suspend transaction | implemented |
| TC_E_27_CS | E | 119 | Disconnect cable on EV-side - Suspend transaction - Fixed cable connection timeout | implemented |
| TC_E_28_CS | E | 120 | Check Transaction status - TransactionId unknown | implemented |
| TC_E_29_CS | E | 121 | Check Transaction status - Transaction with id ongoing - with message in queue | implemented |
| TC_E_30_CS | E | 122 | Check Transaction status - Transaction with id ongoing - without message in queue | implemented |
| TC_E_31_CS | E | 123 | Check Transaction status - Transaction with id ended - with message in queue | implemented |
| TC_E_32_CS | E | 124 | Check Transaction status - Transaction with id ended - without message in queue | implemented |
| TC_E_33_CS | E | 125 | Check Transaction status - Without transactionId - with message in queue | implemented |
| TC_E_34_CS | E | 126 | Check Transaction status - Without transactionId - without message in queue | implemented |
| TC_E_40_CS | E | 127 | Offline Behaviour - Connection loss during transaction | implemented |
| TC_E_41_CS | E | 128 | Retry sending transaction message when failed - Max retry count reached | implemented |
| TC_E_50_CS | E | 129 | Retry sending transaction message when failed - Max retry count reached - CallError | implemented |
| TC_E_42_CS | E | 130 | Retry sending transaction message when failed - Success before reaching the max retry count | implemented |
| TC_E_51_CS | E | 131 | Retry sending transaction message when failed - Success before reaching the max retry count - CallError | implemented |
| TC_E_43_CS | E | 132 | Offline Behaviour - Transaction during offline period | implemented |
| TC_E_44_CS | E | 133 | Offline Behaviour - Stop transaction during offline period | implemented |
| TC_E_45_CS | E | 134 | Offline Behaviour - Stop transaction during offline period - Same GroupId | implemented |
| TC_F_01_CS | F | 135 | Remote start transaction - Cable plugin first | implemented |
| TC_F_02_CS | F | 136 | Remote start transaction - Remote start first - AuthorizeRemoteStart is true | implemented |
| TC_F_03_CS | F | 137 | Remote start transaction - Remote start first - AuthorizeRemoteStart is false | implemented |
| TC_F_04_CS | F | 138 | Remote start transaction - Remote start first - Cable plugin timeout | implemented |
| TC_F_05_CS | F | 139 | Remote unlock Connector - With ongoing transaction | implemented |
| TC_F_06_CS | F | 140 | Remote unlock Connector - Without ongoing transaction - Accepted | implemented |
| TC_F_07_CS | F | 141 | Remote unlock Connector - Without ongoing transaction - No cable connected | implemented |
| TC_F_08_CS | F | 142 | Remote stop transaction - Success | implemented |
| TC_F_09_CS | F | 143 | Remote stop transaction - Rejected | implemented |
| TC_F_10_CS | F | 144 | Remote unlock Connector - Without ongoing transaction - UnknownConnector | implemented |
| TC_F_11_CS | F | 145 | Trigger message - MeterValues - Specific EVSE | implemented |
| TC_F_12_CS | F | 146 | Trigger message - MeterValues - All EVSE | implemented |
| TC_F_13_CS | F | 147 | Trigger message - TransactionEvent - Specific EVSE | implemented |
| TC_F_14_CS | F | 148 | Trigger message - TransactionEvent - All EVSE | implemented |
| TC_F_15_CS | F | 149 | Trigger message - LogStatusNotification - Idle | implemented |
| TC_F_16_CS | F | 150 | Trigger message - LogStatusNotification - Uploading | implemented |
| TC_F_17_CS | F | 151 | Trigger message - FirmwareStatusNotification - Specific EVSE not relevant | implemented |
| TC_F_18_CS | F | 152 | Trigger message - FirmwareStatusNotification - Idle | implemented |
| TC_F_19_CS | F | 153 | Trigger message - FirmwareStatusNotification - Downloading | implemented |
| TC_F_20_CS | F | 154 | Trigger message - Heartbeat | implemented |
| TC_F_23_CS | F | 155 | Trigger message - StatusNotification - Specific EVSE - Available | implemented |
| TC_F_24_CS | F | 156 | Trigger message - StatusNotification - Specific EVSE - Occupied | implemented |
| TC_F_26_CS | F | 157 | Trigger message - BootNotification - Rejected | implemented |
| TC_F_27_CS | F | 158 | Trigger message - NotImplemented | implemented |
| TC_G_01_CS | G | 159 | Connector status Notification - Available to Occupied | implemented |
| TC_G_02_CS | G | 160 | Connector status Notification - Occupied to Available | implemented |
| TC_G_03_CS | G | 161 | Change Availability EVSE - Operative to inoperative | implemented |
| TC_G_04_CS | G | 162 | Change Availability EVSE - Inoperative to operative | implemented |
| TC_G_05_CS | G | 163 | Change Availability Charging Station - Operative to inoperative | implemented |
| TC_G_06_CS | G | 164 | Change Availability Charging Station - Inoperative to operative | implemented |
| TC_G_07_CS | G | 165 | Change Availability Connector - Operative to inoperative | implemented |
| TC_G_08_CS | G | 166 | Change Availability Connector - Inoperative to operative | implemented |
| TC_G_09_CS | G | 167 | Change Availability EVSE - Operative to operative | implemented |
| TC_G_10_CS | G | 168 | Change Availability EVSE - Inoperative to inoperative | implemented |
| TC_G_11_CS | G | 169 | Change Availability EVSE - With ongoing transaction | implemented |
| TC_G_12_CS | G | 170 | Change Availability Charging Station - Operative to operative | implemented |
| TC_G_13_CS | G | 171 | Change Availability Charging Station - Inoperative to inoperative | implemented |
| TC_G_14_CS | G | 172 | Change Availability Charging Station - With ongoing transaction | implemented |
| TC_G_15_CS | G | 173 | Change Availability Connector - Operative to operative | implemented |
| TC_G_16_CS | G | 174 | Change Availability Connector - Inoperative to inoperative | implemented |
| TC_G_17_CS | G | 175 | Change Availability Connector - With ongoing transaction | implemented |
| TC_G_18_CS | G | 176 | Change Availability EVSE - state persists across reboot | implemented |
| TC_G_19_CS | G | 177 | Change Availability Connector - state persists across reboot | implemented |
| TC_G_21_CS | G | 178 | Change Availability Charging Station - state persists across reboot | implemented |
| TC_J_01_CS | J | 179 | Clock-aligned Meter Values - No transaction ongoing | implemented |
| TC_J_02_CS | J | 180 | Clock-aligned Meter Values - Transaction ongoing | implemented |
| TC_J_03_CS | J | 181 | Clock-aligned Meter Values - EventType Ended | implemented |
| TC_J_04_CS | J | 182 | Clock-aligned Meter Values - Signed | implemented |
| TC_J_06_CS | J | 183 | Clock-aligned Meter Values - No Meter Values during transaction | implemented |
| TC_J_07_CS | J | 184 | Sampled Meter Values - EventType Started - EVSE known | implemented |
| TC_J_08_CS | J | 185 | Sampled Meter Values - Context Transaction.Begin - EVSE not known | implemented |
| TC_J_09_CS | J | 186 | Sampled Meter Values - EventType Updated | implemented |
| TC_J_10_CS | J | 187 | Sampled Meter Values - EventType Ended | implemented |
| TC_J_11_CS | J | 188 | Sampled Meter Values - Signed | implemented |
| TC_K_38_CS | K | 189 | Remote start transaction with charging profile - Ignore chargingProfile | implemented |
| TC_L_01_CS | L | 190 | Secure Firmware Update - Installation successful | implemented |
| TC_L_02_CS | L | 191 | Secure Firmware Update - InstallScheduled | implemented |
| TC_L_03_CS | L | 192 | Secure Firmware Update - DownloadScheduled | implemented |
| TC_L_05_CS | L | 193 | Secure Firmware Update - InvalidCertificate | implemented |
| TC_L_06_CS | L | 194 | Secure Firmware Update - InvalidSignature | implemented |
| TC_L_07_CS | L | 195 | Secure Firmware Update - DownloadFailed | implemented |
| TC_L_08_CS | L | 196 | Secure Firmware Update - InstallVerificationFailed or InstallationFailed | implemented |
| TC_L_10_CS | L | 197 | Secure Firmware Update - AcceptedCanceled | implemented |
| TC_L_11_CS | L | 198 | Secure Firmware Update - Unable to cancel | implemented |
| TC_L_12_CS | L | 199 | Secure Firmware Update - Unable to download/install firmware with ongoing transaction - | implemented |
| TC_L_13_CS | L | 200 | Secure Firmware Update - Unable to download/install firmware with ongoing transaction - | implemented |
| TC_L_14_CS | L | 201 | Secure Firmware Update - Unable to install firmware with ongoing transaction - | implemented |
| TC_L_15_CS | L | 202 | Secure Firmware Update - Unable to install firmware with ongoing transaction - | implemented |
| TC_L_16_CS | L | 203 | Secure Firmware Update - Able to update firmware with ongoing transaction | implemented |
| TC_L_18_CS | L | 204 | Secure Firmware Update - Missing firmware signing certificate and signature | implemented |
| TC_M_01_CS | M | 205 | Install CA certificate - CSMSRootCertificate | implemented |
| TC_M_02_CS | M | 206 | Install CA certificate - ManufacturerRootCertificate | implemented |
| TC_M_07_CS | M | 207 | Install CA certificate - Rejected - Certificate invalid | implemented |
| TC_M_09_CS | M | 208 | Install CA certificate - AdditionalRootCertificateCheck - Rejected | implemented |
| TC_M_30_CS | M | 209 | Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Success | implemented |
| TC_M_31_CS | M | 210 | Install CA certificate - AdditionalRootCertificateCheck - Reconnect using new CSMS Root - Fallback | implemented |
| TC_M_12_CS | M | 211 | Retrieve certificates from Charging Station - CSMSRootCertificate | implemented |
| TC_M_13_CS | M | 212 | Retrieve certificates from Charging Station - ManufacturerRootCertificate | implemented |
| TC_M_17_CS | M | 213 | Retrieve certificates from Charging Station - CSMSRootCertificate & ManufacturerRootCertificate | implemented |
| TC_M_18_CS | M | 214 | Retrieve certificates from Charging Station - All certificateTypes | implemented |
| TC_M_19_CS | M | 215 | Retrieve certificates from Charging Station - No matching certificate found | implemented |
| TC_M_20_CS | M | 216 | Delete a certificate from a Charging Station - Success | implemented |
| TC_M_22_CS | M | 217 | Delete a certificate from a Charging Station - No matching certificate found | implemented |
| TC_M_23_CS | M | 218 | Delete a certificate from a Charging Station - Unable to delete the Charging Station Certificate | implemented |
| TC_N_25_CS | N | 219 | Retrieve Log Information - Diagnostics Log - Success | implemented |
| TC_N_26_CS | N | 220 | Retrieve Log Information - Diagnostics Log - Upload failed | implemented |
| TC_N_27_CS | N | 221 | Get Customer Information - Accepted + data | implemented |
| TC_N_28_CS | N | 222 | Get Customer Information - Accepted + no data | implemented |
| TC_N_30_CS | N | 223 | Clear Customer Information - Clear and report + data | implemented |
| TC_N_31_CS | N | 224 | Clear Customer Information - Clear and report + no data | implemented |
| TC_N_32_CS | N | 225 | Clear Customer Information - Clear and no report | implemented |
| TC_N_62_CS | N | 226 | Clear Customer Information - Clear and report - customerIdentifier | implemented |
| TC_N_35_CS | N | 227 | Retrieve Log Information - Security Log - Success | implemented |
| TC_N_36_CS | N | 228 | Retrieve Log Information - Second Request | implemented |
| TC_P_01_CS | P | 229 | Data Transfer to the Charging Station - Rejected / Unknown VendorId / Unknown MessageId | implemented |
| TC_P_03_CS | P | 230 | CustomData - Receive custom data | implemented |

## Per block

| Block | Cases | Implemented |
| --- | --- | --- |
| A | 15 | 15 |
| B | 40 | 40 |
| C | 33 | 33 |
| E | 46 | 46 |
| F | 24 | 24 |
| G | 20 | 20 |
| J | 10 | 10 |
| K | 1 | 1 |
| L | 15 | 15 |
| M | 14 | 14 |
| N | 10 | 10 |
| P | 2 | 2 |
| **Total** | **230** | **230** |

Blocks D, H and I contain no charge-point cases in this edition: D is marked
"intentionally blank", H (Reservation) and I (Tariff and Cost) are reserved.

Reconciliation: 230 = 230 implemented + 0 excluded + 0 not implemented.

## Coverage of the Edition 4 case list

Edition 4 of the same document (2025-12-03) lists 423 charge-point cases, and 422 of them are implemented. 194 of the 423 are cases Edition 4 added that the 2023 list does not contain; each is recorded in `src/ocppconform/portability201.json` with the actions it names and whether 2.0.1 defines them:

- 0 can run against 2.0.1 unchanged, and count toward this line as they are written;
- 1 needs a message or field only 2.1 defines, and does not count here: TC_N_63_CS.
- 2 of the portable ones name a field that only 2.1 defines; each is checked before it is written: TC_K_37_CS, TC_K_56_CS.
- `TC_N_63_CS` is registered in the 2.1 list only: the case names customerCertificate, a field OCPP 2.1 defines and the OCPP 2.0.1 FINAL schema set does not. It cannot run against a real 2.0.1 station as the vendored schema set stands, so it is not in the 2.0.1 registry and its assertions are unchanged; it returns to the 2.0.1 list if an Edition 4 schema set that carries the field is ever vendored.

| Edition | Document cases | Implemented | Portable, not yet written | Not countable |
| --- | --- | --- | --- | --- |
| FINAL, 2023-06-30 | 230 | 230 | 0 | 0 |
| Edition 4, 2025-12-03 | 423 | 422 | 0 | 1 |

One table number means two different cases across the editions. Table 25 is a charge-point case in the 2023 list, `TC_B_08_CS`, which this suite implements and counts on the 2023 line; Edition 4 puts a CSMS-side case at that table number instead, `TC_B_08_CSMS`, which no charge-point implementation can satisfy and which is not in the Edition 4 charge-point list. So the 2023 line counts 230 cases and the Edition 4 line counts 423, and the 2023 case has no Edition 4 counterpart.
