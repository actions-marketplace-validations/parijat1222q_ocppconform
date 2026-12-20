# Coverage: what external mode can test

External mode runs the suite against a charge point that is already connected, so the suite
is a CSMS and nothing more. A case that reads the station's own state cannot run there:
`ExternalChargePoint` raises `StationInternal`, which is an `ActionUnavailable`, and the
runner turns that into a skip. A skip is not a failure, so a run against a real station can
be green over cases that never ran.

The hole is one shared helper, not 288 separate cases. `_common.energy_transfer_started`
- the state almost every transaction case goes through - calls `ctx.cp.start_energy_transfer()`
and reads `ctx.cp.auth_status`, and `ExternalChargePoint` defines neither. Adding those two
members, one a property over the `AuthorizeResponse` the run already saw and one a rig action,
would move more cases into "runs against a real station" than every other substitute here
combined.

288 cases stop at the station's inside, counted at 4 calls deep from the case
body across both editions.

| Group | Cases |
| --- | --- |
| 1. Wire-derived substitute available | 78 |
| 2. Partly visible - a decision per case | 96 |
| 3. Rig action only - an omission, not a limitation | 75 |
| 4. Wire substitute and a rig action together | 34 |
| error. Errors instead of skipping (a private member raises AttributeError, not StationInternal) | 5 |

A case that cannot run against a real station is a limitation, not a defect. The cases below
are not asserting the wrong thing; they are asserting something a CSMS cannot see or do. The
fix for each is the substitute named in its row, never a weaker assertion.

The rig group grows as the wire substitutes land, and that is not a regression: a case that
moves from wire-and-rig to rig-only has had one of its two obstacles removed and is closer to
running, not further. Read the groups as what still stands between a case and a real station,
not as a score.

The largest remaining item needs no vendor cooperation. `transaction` is read by 81 cases and
is answerable from the `TransactionEvent` frames the run already records - the same shape as
`auth_status`, a wire substitute for something the CSMS already sees, not a rig dependency.

## The rule

Universe: every case registered in either edition (`all_cases()` and `all_cases21()`), counted
once per case id. For each case the script reads `case.run`, collects every `ctx.cp.<name>` it
touches, and follows the call graph into every function it calls that this package defines,
four calls deep - so a read inside a shared helper counts, because the case skips on it just
the same. Names `ExternalChargePoint` does not define are the ones that stop the case. Names
starting with an underscore raise a plain `AttributeError` rather than `StationInternal`, so
those cases error instead of skipping and are marked as such.

The count is static: it does not subtract cases skipped earlier for a physical action or an
edition gate, so it is an upper bound on skips and a lower bound on reads.

## Keeping this current

Re-derive with `python3 scripts/external_coverage.py --check`, which fails when this page and
the code disagree, or `--write`, which regenerates it. The two curated columns - the substitute
and the group - are keyed by attribute in the script, with a per-case override where the same
attribute is answerable one way in one case and not in another, so a new case gets the
attribute's judgement without anybody filling a blank by hand.

| Case | Title | Block | Reads | Substitute | Group |
| --- | --- | --- | --- | --- | --- |
| TC_A_05_CS | TLS - server-side certificate - Invalid certificate | A | `disconnect` | rig action `external.py` does not mirror | 3 |
| TC_A_112_CS | Update Charging Station Certificate by request of CSMS - Success - V2G Certificate -20 | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_11_CS | Update Charging Station Certificate by request of CSMS - Success | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_12_CS | Update Charging Station Certificate by request of CSMS - Success - V2G Certificate | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_15_CS | Update Charging Station Certificate by request of CSMS - SignCertificateRequest Rejected | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_19_CS | Upgrade Charging Station Security Profile - Accepted | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_21_CS | Upgrade Charging Station Security Profile - No valid ChargingStationCertificate installed | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_B_100_CS | Set new NetworkConnectionProfile - Identity and password | B | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_B_104_CS | Reset ImmediateAndResume - Without ongoing transaction | B | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_B_107_CS | Set new NetworkConnectionProfile - Add and remove slot from NetworkConfigurationPriority | B | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_B_109_CS | Set new NetworkConnectionProfile - identity set through SecurityCtrlr clears the slot | B | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_B_14_CS | Get Base Report - SummaryInventory | B | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_B_21_CS | Reset Charging Station - With Ongoing Transaction - OnIdle | B | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_B_26_CS | Reset EVSE - With Ongoing Transaction - OnIdle | B | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_B_29_CS | Reset EVSE - With ongoing transaction - Not Supported | B | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_B_30_CS | Cold Boot Charging Station - Pending/Rejected - SecurityError | B | `online` | the CSMS's own socket state | 1 |
| TC_B_41_CS | Reset Charging Station - With multiple ongoing transactions - OnIdle | B | `transactions`, `unplug` | TransactionEvent frames, keyed by transactionId; rig action `external.py` does not mirror | 4 |
| TC_B_46_CS | Migrate to new ConnectionProfile - Fallback mechanism - Same CSMS Root | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_B_47_CS | Migrate to new ConnectionProfile - Fallback after NetworkProfileConnectionAttempts - New CSMS Root | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_B_49_CS | Migrate to new ConnectionProfile - Fallback after NetworkProfileConnectionAttempts | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_C_04_CS | Local Stop Transaction - Different idToken | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_08_CS | Authorization through authorization cache - Accepted | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_09_CS | Authorization through authorization cache - Invalid & Not Accepted | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_100_CS | Local start transaction - Authorization first - Cable plugin timeout | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_103_CS | Prepaid card - success | C | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_C_104_CS | Prepaid card - no credit | C | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_C_105_CS | Payment terminal - authorization rejected | C | `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_106_CS | Payment terminal - authorization starts a transaction | C | `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_107_CS | Payment terminal - authorization starts a transaction | C | `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_108_CS | Payment terminal - VAT number validation | C | `validate_vat_number`, `vat_results` | rig action `external.py` does not mirror | 3 |
| TC_C_109_CS | Payment terminal - no EV connects within the timeout | C | `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_10_CS | Authorization through authorization cache - Blocked | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_110_CS | Payment terminal - driver stops before the EV is connected | C | `cancel_payment`, `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_111_CS | Integrated Payment Terminal - Cancelation prior to transaction - stopped by EV driver | C | `cancel_payment`, `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_112_CS | Payment terminal - no EV connects after the CSMS authorized the payment | C | `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_113_CS | Payment terminal - authorization cancelled after the transaction started | C | `payments`, `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_114_CS | Settlement at end of transaction - settled by CS, receipt by CS | C | `present_payment_token`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_115_CS | Settlement at end of transaction - settled by CSMS | C | `present_payment_token`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_116_CS | Settlement at end of transaction - settled by CS, receipt by CSMS | C | `present_payment_token`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_119_CS | Settlement - is rejected or fails - Failed | C | `present_payment_token`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_11_CS | Authorization through authorization cache - Expired | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_120_CS | Settlement - is rejected or fails - Rejected | C | `present_payment_token`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_121_CS | Incremental authorization - increasing enabled | C | `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_122_CS | Incremental authorization - increasing disabled | C | `present_payment_token` | rig action `external.py` does not mirror | 3 |
| TC_C_124_CS | Ad hoc payment via stand-alone payment terminal - central cost calculation | C | `transaction`, `unplug` | TransactionEvent frames; `_open_transactions` already reads them; rig action `external.py` does not mirror | 4 |
| TC_C_127_CS | Ad hoc payment - QR code without parameters | C | `present_qr_payment` | rig action `external.py` does not mirror | 3 |
| TC_C_128_CS | Ad hoc payment - QR code with a maximum time | C | `present_qr_payment` | rig action `external.py` does not mirror | 3 |
| TC_C_129_CS | Ad hoc payment - QR code with a maximum cost | C | `present_qr_payment` | rig action `external.py` does not mirror | 3 |
| TC_C_12_CS | Authorization through authorization cache - Invalid & Accepted | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_130_CS | Ad hoc payment - QR code with a maximum energy | C | `present_qr_payment` | rig action `external.py` does not mirror | 3 |
| TC_C_13_CS | Authorization through authorization cache - Accepted but cable not connected yet | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_14_CS | Authorization through authorization cache - GroupID equal to MasterPassGroupId | C | `group_tokens`, `transaction` | the local list the run sent; TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_15_CS | Authorization through authorization cache - StopTxOnInvalidId = false, MaxEnergyOnInvalidId > 0 | C | `auth`, `events`, `online`, `outbox`, `transaction`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; the CSMS's own socket state; not on the wire: the station's offline queue; TransactionEvent frames; `_open_transactions` already reads them; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_16_CS | Authorization through authorization cache - StopTxOnInvalidId = true | C | `auth`, `events`, `online`, `outbox`, `transaction`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; the CSMS's own socket state; not on the wire: the station's offline queue; TransactionEvent frames; `_open_transactions` already reads them; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_17_CS | Authorization through authorization cache - StopTxOnInvalidId = false | C | `auth`, `events`, `online`, `outbox`, `transaction`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; the CSMS's own socket state; not on the wire: the station's offline queue; TransactionEvent frames; `_open_transactions` already reads them; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_18_CS | Authorization through authorization cache - StopTxOnInvalidId = true, MaxEnergyOnInvalidId > 0 | C | `auth`, `events`, `online`, `outbox`, `transaction`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; the CSMS's own socket state; not on the wire: the station's offline queue; TransactionEvent frames; `_open_transactions` already reads them; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_21_CS | Offline authorization through local authorization list - Accepted | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_22_CS | Offline authorization through local authorization list - Invalid | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_23_CS | Offline authorization through local authorization list - Blocked | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_24_CS | Offline authorization through local authorization list - Expired | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_25_CS | Offline authorization through local authorization list - Local Authorization List > Authorization Cache | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_26_CS | Offline Authorization - Unknown Id | C | `auth`, `events`, `online`, `outbox`, `transaction`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; the CSMS's own socket state; not on the wire: the station's offline queue; TransactionEvent frames; `_open_transactions` already reads them; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_27_CS | Online authorization through local authorization list - Accepted | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_28_CS | Online authorization through local authorization list - Invalid | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_29_CS | Online authorization through local authorization list - Blocked | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_30_CS | Online authorization through local authorization list - Expired | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_31_CS | Online authorization through local authorization list - Invalid & Accepted | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_32_CS | Store Authorization Data in the Authorization Cache - Persistent over reboot | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_33_CS | Store Authorization Data in the Authorization Cache - Update on AuthorizeResponse | C | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_C_34_CS | Store Authorization Data in the Authorization Cache - Update on TransactionResponse | C | `auth`, `unplug` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; rig action `external.py` does not mirror | 2 |
| TC_C_36_CS | Store Authorization Data in the Authorization Cache - LocalPreAuthorize = false | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_37_CS | Clear Authorization Data in Authorization Cache - Accepted | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_39_CS | Authorization by GroupId - Success | C | `auth`, `transaction_history` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames, full sequence per transactionId | 2 |
| TC_C_40_CS | Authorization by GroupId - Success with Local Authorization List | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_41_CS | Authorization by GroupId - Success with Authorization Cache | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_C_42_CS | Authorization by GroupId - Not stopped by GroupId | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_43_CS | Authorization by GroupId - Invalid status with Local Authorization List | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_44_CS | Authorization by GroupId - Invalid status with Authorization Cache | C | `auth`, `transaction` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_C_45_CS | Authorization by GroupId - Master pass - Not able to start transaction | C | `group_tokens`, `transaction` | the local list the run sent; TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_46_CS | Store Authorization Data in the Authorization Cache - AuthCacheLifeTime | C | `auth`, `events`, `unplug` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; the NotifyEvent frames the station sent; rig action `external.py` does not mirror | 2 |
| TC_C_47_CS | Stop Transaction with a Master Pass - All transactions | C | `master_pass_stop`, `transactions` | rig action `external.py` does not mirror; TransactionEvent frames, keyed by transactionId | 4 |
| TC_C_48_CS | Stop Transaction with a Master Pass - Specific transaction | C | `master_pass_stop`, `transactions` | rig action `external.py` does not mirror; TransactionEvent frames, keyed by transactionId | 4 |
| TC_C_49_CS | Stop Transaction with a Master Pass - Without UI | C | `master_pass_stop` | rig action `external.py` does not mirror | 3 |
| TC_C_50_CS | Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Accepted | C | `install_contract_certificate`, `present_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_C_51_CS | Authorization using Contract Certificates 15118 - Online - Local contract certificate validation - Rejected | C | `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_52_CS | Authorization using Contract Certificates 15118 - Online - Central contract certificate validation - Accepted | C | `installed`, `present_contract_certificate` | GetInstalledCertificateIds; rig action `external.py` does not mirror | 4 |
| TC_C_53_CS | Authorization using Contract Certificates 15118 - Online - Central contract validation fails | C | `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_54_CS | Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is true | C | `auth`, `present_contract_certificate` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; rig action `external.py` does not mirror | 2 |
| TC_C_55_CS | Authorization using Contract Certificates 15118 - Offline - ContractValidationOffline is false | C | `auth`, `present_contract_certificate` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; rig action `external.py` does not mirror | 2 |
| TC_C_57_CS | Authorization through authorization cache - AuthCacheDisablePostAuthorize | C | `auth`, `transactions` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; TransactionEvent frames, keyed by transactionId | 2 |
| TC_C_58_CS | Online authorization through local authorization list - LocalAuthListDisablePostAuthorize | C | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_01_CS | Send Local Authorization List - Full | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_02_CS | Send Local Authorization List - Differential Update | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_03_CS | Send Local Authorization List - Differential Remove | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_04_CS | Send Local Authorization List - Full with empty list | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_05_CS | Send Local Authorization List - Differential with empty list | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_06_CS | Send Local Authorization List - VersionMismatch | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_07_CS | Send Local Authorization List - Persistent over reboot | D | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_D_10_CS | Get Local List Version - Function disabled | D | `auth` | LocalAuthListCtrlr.Enabled, which GetVariables answers | 1 |
| TC_E_01_CS | Start transaction options - PowerPathClosed | E | `close_power_path` | rig action `external.py` does not mirror | 3 |
| TC_E_06_CS | Local Stop Transaction - Accepted | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_101_CS | Transactions with fixed cost, energy or time - CSMS calculates costs and CS specifies limit | E | `resume_evse`, `set_transaction_limit`, `suspend_evse`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_102_CS | Transactions with fixed cost, energy or time - CSMS and CS both specify limits | E | `set_transaction_limit` | rig action `external.py` does not mirror | 3 |
| TC_E_104_CS | Transactions with fixed cost, energy or time - CSMS calculates costs and specifies limit | E | `resume_evse`, `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_105_CS | Transactions with fixed cost, energy or time - CSMS specifies time limit | E | `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_106_CS | Transactions with fixed cost, energy or time - CS specifies energy limit | E | `resume_evse`, `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_107_CS | Transactions with fixed cost, energy or time - CS specifies time limit | E | `resume_evse`, `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_108_CS | Transactions with fixed cost, energy or time - CS calculates costs and specifies limit | E | `set_transaction_limit`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_112_CS | Resuming transaction after interruption - TxAllowEnergyTransferResumption is false | E | `power_loss`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_113_CS | Resuming transaction after interruption - TxAllowEnergyTransferResumption is true | E | `power_loss`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_114_CS | Resuming transaction after interruption - Powerloss - TxResumptionTimeout absent | E | `power_loss`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_115_CS | Resuming transaction after interruption - Powerloss - TxResumptionTimeout = 0 | E | `power_loss`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_116_CS | Resuming transaction after interruption - Powerloss - TxResumptionTimeout expired | E | `power_loss` | rig action `external.py` does not mirror | 3 |
| TC_E_11_CS | Start transaction options - DataSigned | E | `sign_data` | rig action `external.py` does not mirror | 3 |
| TC_E_14_CS | Stop transaction options - EVDisconnected - Charging Station side | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_16_CS | Stop transaction options - Deauthorized - Invalid idToken | E | `auth` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not | 2 |
| TC_E_17_CS | Stop transaction options - Deauthorized - EV side disconnect | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_20_CS | Stop transaction options - EVDisconnected - EV side (IEC 61851-1 EV) | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_21_CS | Stop transaction options - StopAuthorized - Remote | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_24_CS | Disconnect cable on EV-side - UnlockOnEVSideDisconnect is true | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_25_CS | Disconnect cable on EV-side - UnlockOnEVSideDisconnect is false | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_26_CS | Disconnect cable on EV-side - Suspend transaction | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_27_CS | Disconnect cable on EV-side - Suspend transaction - Fixed cable connection timeout | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_29_CS | Check Transaction status - Ongoing - with message in queue | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_30_CS | Check Transaction status - Ongoing - without message in queue | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_31_CS | Check Transaction status - Ended - with message in queue | E | `online`, `transaction`, `unplug` | the CSMS's own socket state; TransactionEvent frames; `_open_transactions` already reads them; rig action `external.py` does not mirror | 4 |
| TC_E_32_CS | Check Transaction status - Ended - without message in queue | E | `transaction`, `unplug` | TransactionEvent frames; `_open_transactions` already reads them; rig action `external.py` does not mirror | 4 |
| TC_E_35_CS | Stop transaction options - PowerPathClosed - Remote stop | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_37_CS | Stop transaction options - PowerPathClosed - EV side disconnect | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_39_CS | Stop transaction options - Deauthorized - timeout | E | `tx_start_points` | rig action `external.py` does not mirror | 3 |
| TC_E_41_CS | Retry sending transaction message when failed - Max retry count reached | E | `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_42_CS | Retry sending transaction message when failed - Success before the max retry count | E | `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_43_CS | Offline Behaviour - Transaction during offline period | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_44_CS | Offline Behaviour - Stop transaction during offline period | E | `auth`, `unplug` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; rig action `external.py` does not mirror | 2 |
| TC_E_45_CS | Offline Behaviour - Stop transaction during offline period - Same GroupId | E | `auth`, `unplug` | partly: AuthCtrlr settings are readable with GetVariables; the cache contents are not; rig action `external.py` does not mirror | 2 |
| TC_E_46_CS | End of charging process 15118 | E | `ev_session_stop`, `present_contract_certificate`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_E_50_CS | Retry sending transaction message when failed - Max retry count reached - CallError | E | `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_51_CS | Retry sending transaction message when failed - Success before the max retry count - CallError | E | `suspend_evse` | rig action `external.py` does not mirror | 3 |
| TC_E_52_CS | Local start transaction - Authorization first - DisableRemoteAuthorization | E | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_E_54_CS | Stop transaction options - EVDisconnected - EV side (other EV) | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_F_08_CS | Remote stop transaction - Success | F | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_G_02_CS | Connector status Notification - Occupied to Available | G | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_G_11_CS | Change Availability EVSE - With ongoing transaction | G | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_G_14_CS | Change Availability Charging Station - With ongoing transaction | G | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_G_17_CS | Change Availability Connector - With ongoing transaction | G | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_G_20_CS | Connector status Notification - Lock Failure | G | `connector_lock_failure` | rig action `external.py` does not mirror | 3 |
| TC_H_03_CS | Reserve a specific EVSE - Occupied - EVSE Reserved | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_04_CS | Reserve a specific EVSE - Occupied - EVSE Occupied | H | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_H_09_CS | Reserve an unspecified EVSE - Occupied - EVSE Reserved | H | `reserved` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_10_CS | Reserve an unspecified EVSE - Occupied - EVSE Occupied | H | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_H_12_CS | Reserve an unspecified EVSE - Unavailable | H | `connector_status` | `connector_states()`, already used by `restore_connectors` | 1 |
| TC_H_13_CS | Reserve an unspecified EVSE - Rejected | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_14_CS | Reserve an unspecified EVSE - Amount of EVSEs available equals the amount of reservations | H | `connector_status` | `connector_states()`, already used by `restore_connectors` | 1 |
| TC_H_17_CS | Cancel reservation of an EVSE - Success | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_19_CS | Reserve a specific EVSE - Use a reserved EVSE with GroupId | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_22_CS | Reserve a specific EVSE - Configured to Reject | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_24_CS | Reserve an unspecified EVSE - GroupIdToken | H | `connector_status` | `connector_states()`, already used by `restore_connectors` | 1 |
| TC_I_01_CS | Show EV Driver running total cost during charging - costUpdatedRequest | I | `driver_display`, `transaction` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_I_02_CS | Show EV Driver Final Total Cost After Charging | I | `driver_display`, `unplug` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; rig action `external.py` does not mirror | 2 |
| TC_I_07_CS | Show EV Driver running total cost during charging - transactionEventResponse | I | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_I_106_CS | Tariff - structure validation and persistence | I | `evs` | not on the wire: the station's own EV state | 2 |
| TC_I_108_CS | Receive Driver Tariff - CS cannot process tariff - Deauthorize | I | `_key`, `evs` | `_key` is private on the station, so the case errors rather than skips; not on the wire: the station's own EV state | error |
| TC_I_109_CS | Receive Driver Tariff - Goodflow | I | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_I_113_CS | Local Cost Calculation - Change transaction tariff - TariffMaxElements | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_I_114_CS | Local Cost Calculation - Change transaction tariff - TariffConditionsSupported is false | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_I_115_CS | Local Cost Calculation - Change transaction tariff - TariffConditionsSupported is true | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_I_116_CS | Local Cost Calculation - Change transaction tariff - goodflow | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_I_117_CS | Local Cost Calculation - Change transaction tariff - validations | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_I_118_CS | Local Cost Calculation - Cost Details of Transaction - no tariff conditions | I | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_I_119_CS | Local Cost Calculation - Cost Details of Transaction - with tariff conditions | I | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_I_120_CS | Local Cost Calculation - Cost Details of Transaction - reservation | I | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_I_121_CS | Local Cost Calculation - Cost Details of Transaction - minCost/maxCost | I | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_K_02_CS | Set Charging Profile - TxProfile without ongoing transaction on the EVSE | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_04_CS | Replace charging profile - With chargingProfileId | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_06_CS | Clear Charging Profile - With stackLevel/purpose combination | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_09_CS | Clear Charging Profile - Clearing a TxDefaultProfile - With ongoing transaction | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_100_CS | Set Charging Profile - maxOfflineDuration | K | `online` | the CSMS's own socket state | 1 |
| TC_K_101_CS | Set Charging Profile - Change operation mode | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_102_CS | Set Charging Profile - limitAtSoc | K | `set_ev_soc` | rig action `external.py` does not mirror | 3 |
| TC_K_106_CS | Set Charging Profile - randomizedDelay | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_113_CS | Charging with load leveling based on High Level Communication - CSMS initiated renegotiation | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_114_CS | Charging with load leveling based on High Level Communication - EV initiated renegotiation | K | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_115_CS | Charging with load leveling based on High Level Communication - DynamicControl | K | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_116_CS | Charging with load leveling based on High Level Communication - EV renegotiation | K | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_118_CS | Priority Charging - Requesting priority charging remotely | K | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_K_119_CS | Priority Charging - Requesting priority charging locally | K | `driver_display`, `request_priority_charging` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; rig action `external.py` does not mirror | 2 |
| TC_K_11_CS | Set Charging Profile - Unable to set TxProfile on all EVSE at once | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_120_CS | EMS Control - Notify charging limit - Local generation | K | `apply_local_generation` | rig action `external.py` does not mirror | 3 |
| TC_K_121_CS | Charging Profile - Dynamic - Pull | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_124_CS | EMS Control - External Charging Limit in report | K | `apply_external_limit` | rig action `external.py` does not mirror | 3 |
| TC_K_125_CS | EMS Control - Dynamic charging profiles in report | K | `charging_profiles`, `faults` | GetChargingProfiles, or the SetChargingProfile calls the run sent; partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_K_135_CS | Set Charging Profile - Unsupported feature - EvseSleep | K | `_tx_update`, `evse_sleep`, `transaction` | `_tx_update` is private on the station, so the case errors rather than skips; rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | error |
| TC_K_14_CS | Set Charging Profile - Unexisting EVSEid | K | `evs` | not on the wire: the station's own EV state | 2 |
| TC_K_19_CS | Set Charging Profile - ChargingProfileKind is Recurring | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_34_CS | Get Charging Profile - EvseId > 0 + chargingLimitSource | K | `apply_local_generation` | rig action `external.py` does not mirror | 3 |
| TC_K_37_CS | Remote start transaction with charging profile - Success | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_41_CS | Get Composite Schedule - Combining chargingProfilePurposes | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_47_CS | Get Composite Schedule - Unknown EVSEId | K | `evs` | not on the wire: the station's own EV state | 2 |
| TC_K_52_CS | EMS Control - external charging limit outside a transaction - reported | K | `generate_external_constraint`, `install_external_constraint` | rig action `external.py` does not mirror | 3 |
| TC_K_53_CS | Charging with load leveling based on High Level Communication - Success | K | `notify_ev_charging_needs`, `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_54_CS | Charging with load leveling based on High Level Communication - No SASchedule (rejected) | K | `notify_ev_charging_needs`, `present_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_K_56_CS | Charging with load leveling based on High Level Communication - Offline | K | `notify_ev_charging_needs`, `online`, `present_contract_certificate` | rig action `external.py` does not mirror; the CSMS's own socket state | 4 |
| TC_K_57_CS | Renegotiating a Charging Schedule - Initiated by EV | K | `notify_ev_charging_needs`, `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_58_CS | Renegotiating a Charging Schedule - Initiated by CSMS | K | `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_60_CS | Set Charging Profile - TxProfile with ongoing transaction on the EVSE | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_L_02_CS | Secure Firmware Update - InstallScheduled | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_03_CS | Secure Firmware Update - DownloadScheduled | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_05_CS | Secure Firmware Update - InvalidCertificate | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_06_CS | Secure Firmware Update - InvalidSignature | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_07_CS | Secure Firmware Update - DownloadFailed | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_08_CS | Secure Firmware Update - InstallVerificationFailed or InstallationFailed | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_11_CS | Secure Firmware Update - Unable to cancel | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_12_CS | Secure Firmware Update - download scheduled during a transaction | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_13_CS | Secure Firmware Update - connector made unavailable during a transaction | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_14_CS | Secure Firmware Update - install scheduled during a transaction | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_15_CS | Secure Firmware Update - unavailable and install scheduled during a transaction | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_L_16_CS | Secure Firmware Update - Able to update firmware with ongoing transaction | L | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_M_100_CS | Certificate Installation EV - ISO 15118-20 | M | `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_M_24_CS | Get Charging Station Certificate status - Success | M | `certificate_statuses`, `check_certificate_status`, `online` | not on the wire: the station's certificate status; the CSMS's own socket state | 2 |
| TC_M_25_CS | Get Charging Station Certificate status - Rejected | M | `certificate_statuses`, `check_certificate_status`, `online` | not on the wire: the station's certificate status; the CSMS's own socket state | 2 |
| TC_M_26_CS | Certificate Installation EV - ISO15118-2 - Success | M | `present_contract_certificate`, `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_M_27_CS | Certificate Installation EV - Failed | M | `present_contract_certificate`, `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_M_28_CS | Certificate Update EV - Success | M | `present_contract_certificate`, `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_M_29_CS | Certificate Update EV - Failed | M | `present_contract_certificate`, `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_N_01_CS | Get Monitoring Report - with monitoringCriteria | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_02_CS | Get Monitoring Report - with component/variable | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_03_CS | Get Monitoring Report - with component criteria and component/variable | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_06_CS | Set Monitoring Base - test removal custom monitors | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_08_CS | Set Variable Monitoring - one setMonitoringData element | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_10_CS | Set Variable Monitoring - Multiple monitors on the same component | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_15_CS | Set Variable Monitoring - Duplicate Variable type/severity combination | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_16_CS | Set Monitoring Level - Success | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_18_CS | Clear Monitoring - Success | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_21_CS | Alert Event - Caused by hardwired trigger | N | `monitors`, `set_evse_power` | GetMonitoringReport; rig action `external.py` does not mirror | 4 |
| TC_N_22_CS | Offline Notification - OfflineMonitoringEventQueuingSeverity set equal or lower | N | `monitors`, `online` | GetMonitoringReport; the CSMS's own socket state | 1 |
| TC_N_23_CS | Offline Notification - OfflineMonitoringEventQueuingSeverity set higher than severityLevel of the monitor | N | `monitors`, `online`, `outbox` | GetMonitoringReport; the CSMS's own socket state; not on the wire: the station's offline queue | 2 |
| TC_N_26_CS | Retrieve Log Information - Diagnostics Log - Upload failed | N | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_N_36_CS | Retrieve Log Information - Second Request | N | `faults` | partly: the fault set is the suite's own injection state, not something a CSMS reads | 2 |
| TC_N_39_CS | Set Variable Monitoring - Component/Variable combination does NOT correspond | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_40_CS | Set Variable Monitoring - Replace Variable Monitor | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_41_CS | Set Variable Monitoring - Return to FactoryDefault | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_44_CS | Clear Monitoring - Rejected | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_48_CS | Alert Event - Variable monitoring on write only | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_52_CS | Set Variable Monitoring - Removing a VariableMonitor | N | `set_evse_power` | rig action `external.py` does not mirror | 3 |
| TC_N_53_CS | Alert Event - Persistent over reboot | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_56_CS | Alert Event - Delta value NOT numeric exceeded | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_63_CS | Clear Customer Information - Clear and report - customerCertificate | N | `contract_certificate_hash_data`, `install_contract_certificate` | not on the wire: the contract certificate the station holds; rig action `external.py` does not mirror | 2 |
| TC_O_06_CS | Set Display Message - Specific transaction - Success | O | `display_messages`, `driver_display`, `transaction` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_100_CS | Set Display Message - unsupported language | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_101_CS | Set Display Message - Language preference of the EV Driver | O | `_key`, `display_messages`, `driver_language` | `_key` is private on the station, so the case errors rather than skips; SetDisplayMessage / ClearDisplayMessage the CSMS sent; not on the wire: the language the station shows | error |
| TC_O_10_CS | Set Display Message - Specific transaction - UnknownTransaction | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_12_CS | Set Display Message - Replace DisplayMessage | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_13_CS | Set Display Message - Display message at StartTime | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_14_CS | Set Display Message - Remove message after EndTime | O | `display_messages`, `driver_display` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_17_CS | Set Display Message - NotSupportedPriority | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_19_CS | Set Display Message - NotSupportedMessageFormat | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_22_CS | Set Display Message - Multiple In front priority | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_24_CS | Set Display Message - Second Alwaysfront priority | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_27_CS | Set Display Message - Specific transaction - Display message at StartTime | O | `driver_display`, `transaction` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_28_CS | Set Display Message - Specific transaction - Remove message after EndTime | O | `display_messages`, `driver_display`, `transaction` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_30_CS | Set Display Message - Specific transaction - Multiple In front priority | O | `driver_display`, `transaction` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_32_CS | Set Display Message - Specific transaction - Second Alwaysfront priority | O | `driver_display`, `transaction` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_36_CS | Set Display Message - State Charging | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_37_CS | Set Display Message - State Idle | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_38_CS | Set Display Message - State Unavailable | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_39_CS | Set Display Message - State Faulted | O | `set_station_state`, `visible_display_messages` | rig action `external.py` does not mirror; partly: same as driver_display | 2 |
| TC_Q_101_CS | V2X Authorisation - ISO15118-20 - processing charging needs | Q | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_Q_102_CS | V2X Authorisation - ISO15118-20 - charging only before starting V2X | Q | `notify_ev_charging_needs` | rig action `external.py` does not mirror | 3 |
| TC_Q_103_CS | V2X Authorisation - ISO15118-20 - charging needs rejected | Q | `faults`, `notify_ev_charging_needs`, `transaction` | partly: the fault set is the suite's own injection state, not something a CSMS reads; rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_Q_104_CS | V2X Authorisation - ISO15118-20 - scheduled control | Q | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_Q_107_CS | V2X Authorisation - ISO15118-20 - charging only before starting V2X | Q | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_Q_109_CS | Central dynamic schedule control with setpoint - push | Q | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_Q_110_CS | Central V2X control with dynamic CSMS setpoint - pull | Q | `pull_dynamic_schedule_update`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_Q_111_CS | External V2X control - with a charging profile from CSMS - setpoint | Q | `set_external_setpoint` | rig action `external.py` does not mirror | 3 |
| TC_Q_112_CS | External V2X control - with a charging profile from CSMS - limit | Q | `set_external_limits` | rig action `external.py` does not mirror | 3 |
| TC_Q_113_CS | External V2X control - with a charging profile from CSMS - duration expired | Q | `set_external_limits` | rig action `external.py` does not mirror | 3 |
| TC_Q_114_CS | External V2X control - with a charging profile from an External System - dynamic external limits | Q | `apply_single_external_limit` | rig action `external.py` does not mirror | 3 |
| TC_Q_115_CS | External V2X control - with a charging profile from an External System - dynamic setpoint | Q | `apply_single_external_limit` | rig action `external.py` does not mirror | 3 |
| TC_Q_116_CS | External V2X control - with a charging profile from an External System - scheduled limits | Q | `apply_external_limit_schedule` | rig action `external.py` does not mirror | 3 |
| TC_Q_119_CS | Frequency Support - Local V2X control - Charging profile validations | Q | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_Q_120_CS | Frequency Support - Local V2X control - AFRR support | Q | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_Q_122_CS | Local V2X control for load balancing - threshold validations | Q | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_Q_123_CS | Local V2X control for load balancing - not supported | Q | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_Q_125_CS | EVSE sleep - supported | Q | `_tx_update`, `evse_sleep`, `notify_ev_charging_needs`, `transaction` | `_tx_update` is private on the station, so the case errors rather than skips; rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | error |
| TC_Q_126_CS | EVSE sleep - not supported | Q | `_tx_update`, `evse_sleep`, `notify_ev_charging_needs`, `transaction` | `_tx_update` is private on the station, so the case errors rather than skips; rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | error |
| TC_Q_127_CS | Set Charging Profile - Idle period values | Q | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_R_105_CS | Configure DER control - Superseding active DER control | R | `der_controls` | rig action `external.py` does not mirror | 3 |
| TC_S_105_CS | Battery Swap - Charging - Battery Swap Charging | S | `charge_battery` | rig action `external.py` does not mirror | 3 |
