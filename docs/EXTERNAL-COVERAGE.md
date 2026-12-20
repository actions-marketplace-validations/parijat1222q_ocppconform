# Coverage: what external mode can test

External mode runs the suite against a charge point that is already connected, so the suite
is a CSMS and nothing more. A case that reads the station's own state - its transaction
table, its display, its monitor table - cannot run there: `ExternalChargePoint` raises
`StationInternal`, which is an `ActionUnavailable`, and the runner turns that into a skip
(`runner.py`, the `ActionUnavailable` branch). A skip is not a failure, so a run against a
real station can be green over cases that never ran.

This page lists every case that stops there: 112 cases of 475 case bodies,
measured at `b8d547f` on 2026-12-20. Each row names the
attribute the case reads and what would have to exist for the case to run against a real
station.

| Group | Cases |
| --- | --- |
| 1. Wire-derived substitute available | 47 |
| 2. Partly visible - a decision per case | 24 |
| 3. Rig action only - an omission, not a limitation | 21 |
| 4. Wire substitute and rig action together | 20 |

| Case | Block | Reads | Substitute | Group |
| --- | --- | --- | --- | --- |
| TC_A_11_CS | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_12_CS | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_A_15_CS | A | `installed` | GetInstalledCertificateIds | 1 |
| TC_B_26_CS | B | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_B_29_CS | B | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_B_30_CS | B | `online` | the CSMS's own socket state | 1 |
| TC_B_46_CS | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_B_47_CS | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_B_49_CS | B | `events` | the NotifyEvent frames the station sent | 1 |
| TC_C_04_CS | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_100_CS | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_13_CS | C | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_14_CS | C | `group_tokens`, `transaction` | the local list the run sent; TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_C_39_CS | C | `transaction_history` | TransactionEvent frames, full sequence per transactionId | 1 |
| TC_C_57_CS | C | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_D_10_CS | D | `auth` | TC_D_10_CS reads LocalAuthListCtrlr.Enabled, which GetVariables answers; the cache contents are not readable | 1 |
| TC_E_21_CS | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_29_CS | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_30_CS | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_32_CS | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_35_CS | E | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_E_52_CS | E | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_F_08_CS | F | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_H_04_CS | H | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_H_10_CS | H | `transactions` | TransactionEvent frames, keyed by transactionId | 1 |
| TC_H_12_CS | H | `connector_status` | `connector_states()`, already used by `restore_connectors` | 1 |
| TC_H_14_CS | H | `connector_status` | `connector_states()`, already used by `restore_connectors` | 1 |
| TC_I_01_CS | I | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_02_CS | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_03_CS | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_04_CS | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_06_CS | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_09_CS | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_11_CS | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_36_CS | K | `charging_profiles` | GetChargingProfiles, or the SetChargingProfile calls the run sent | 1 |
| TC_K_41_CS | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_K_42_CS | K | `transaction` | TransactionEvent frames; `_open_transactions` already reads them | 1 |
| TC_M_31_CS | M | `events` | the NotifyEvent frames the station sent | 1 |
| TC_N_10_CS | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_16_CS | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_22_CS | N | `online` | the CSMS's own socket state | 1 |
| TC_N_41_CS | N | `monitors` | GetMonitoringReport | 1 |
| TC_N_44_CS | N | `monitors` | GetMonitoringReport | 1 |
| TC_O_10_CS | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_12_CS | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_17_CS | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_O_19_CS | O | `display_messages` | SetDisplayMessage / ClearDisplayMessage the CSMS sent | 1 |
| TC_H_03_CS | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_09_CS | H | `reserved` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_13_CS | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_17_CS | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_19_CS | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_H_22_CS | H | `reservations` | partly: the run's own reservations are known; the station's table is not | 2 |
| TC_K_14_CS | K | `evs` | not on the wire: the station's own EV state | 2 |
| TC_K_40_CS | K | `evs` | not on the wire: the station's own EV state | 2 |
| TC_M_29_CS | M | `certificate_statuses`, `check_certificate_status`, `online` | not on the wire: the station's certificate status; the CSMS's own socket state | 2 |
| TC_N_23_CS | N | `online`, `outbox` | the CSMS's own socket state; not on the wire: the station's offline queue | 2 |
| TC_N_62_CS | N | `contract_certificate_hash_data`, `install_contract_certificate` | not on the wire; rig action `external.py` does not mirror | 2 |
| TC_O_06_CS | O | `display_messages`, `driver_display`, `transaction` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire; TransactionEvent frames; `_open_transactions` already reads them | 2 |
| TC_O_13_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_14_CS | O | `display_messages`, `driver_display` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_22_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_24_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_27_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_28_CS | O | `display_messages`, `driver_display` | SetDisplayMessage / ClearDisplayMessage the CSMS sent; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_30_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_32_CS | O | `driver_display` | partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_36_CS | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_37_CS | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_38_CS | O | `display_state`, `driver_display` | partly: same as driver_display; partly: messages the CSMS set can be mirrored; text the station shows on its own is not on the wire | 2 |
| TC_O_39_CS | O | `set_station_state`, `visible_display_messages` | rig action `external.py` does not mirror; partly: same as driver_display | 2 |
| TC_A_05_CS | A | `disconnect` | rig action `external.py` does not mirror | 3 |
| TC_C_33_CS | C | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_C_34_CS | C | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_C_49_CS | C | `start_energy_transfer` | rig action `external.py` does not mirror | 3 |
| TC_C_50_CS | C | `install_contract_certificate`, `present_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_C_54_CS | C | `present_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_E_01_CS | E | `close_power_path` | rig action `external.py` does not mirror | 3 |
| TC_E_02_CS | E | `start_energy_transfer` | rig action `external.py` does not mirror | 3 |
| TC_E_11_CS | E | `sign_data` | rig action `external.py` does not mirror | 3 |
| TC_E_17_CS | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_26_CS | E | `start_energy_transfer`, `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_27_CS | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_37_CS | E | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_E_39_CS | E | `tx_start_points` | rig action `external.py` does not mirror | 3 |
| TC_E_43_CS | E | `start_energy_transfer`, `unplug` | rig action `external.py` does not mirror | 3 |
| TC_G_02_CS | G | `unplug` | rig action `external.py` does not mirror | 3 |
| TC_K_23_CS | K | `apply_local_generation` | rig action `external.py` does not mirror | 3 |
| TC_K_52_CS | K | `generate_external_constraint` | rig action `external.py` does not mirror | 3 |
| TC_M_15_CS | M | `present_contract_certificate`, `request_contract_certificate` | rig action `external.py` does not mirror | 3 |
| TC_N_21_CS | N | `set_evse_power` | rig action `external.py` does not mirror | 3 |
| TC_N_52_CS | N | `set_evse_power` | rig action `external.py` does not mirror | 3 |
| TC_B_41_CS | B | `start_energy_transfer`, `transactions`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames, keyed by transactionId | 4 |
| TC_C_08_CS | C | `start_energy_transfer`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_42_CS | C | `start_energy_transfer`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_44_CS | C | `start_energy_transfer`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_45_CS | C | `group_tokens`, `start_energy_transfer`, `transaction` | the local list the run sent; rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_46_CS | C | `auth`, `events`, `unplug` | TC_D_10_CS reads LocalAuthListCtrlr.Enabled, which GetVariables answers; the cache contents are not readable; the NotifyEvent frames the station sent; rig action `external.py` does not mirror | 4 |
| TC_C_47_CS | C | `start_energy_transfer`, `transactions` | rig action `external.py` does not mirror; TransactionEvent frames, keyed by transactionId | 4 |
| TC_C_48_CS | C | `start_energy_transfer`, `transactions` | rig action `external.py` does not mirror; TransactionEvent frames, keyed by transactionId | 4 |
| TC_C_51_CS | C | `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_52_CS | C | `installed`, `present_contract_certificate` | GetInstalledCertificateIds; rig action `external.py` does not mirror | 4 |
| TC_C_53_CS | C | `present_contract_certificate`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_C_55_CS | C | `auth_status`, `present_contract_certificate` | idTokenInfo in the AuthorizeResponse; rig action `external.py` does not mirror | 4 |
| TC_E_16_CS | E | `auth`, `start_energy_transfer` | TC_D_10_CS reads LocalAuthListCtrlr.Enabled, which GetVariables answers; the cache contents are not readable; rig action `external.py` does not mirror | 4 |
| TC_E_31_CS | E | `online`, `transaction`, `unplug` | the CSMS's own socket state; TransactionEvent frames; `_open_transactions` already reads them; rig action `external.py` does not mirror | 4 |
| TC_E_46_CS | E | `ev_session_stop`, `present_contract_certificate`, `start_energy_transfer`, `transaction`, `unplug` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_G_20_CS | G | `connector_lock_failure`, `start_energy_transfer`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_H_24_CS | H | `connector_status`, `start_energy_transfer` | `connector_states()`, already used by `restore_connectors`; rig action `external.py` does not mirror | 4 |
| TC_K_28_CS | K | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_54_CS | K | `notify_ev_charging_needs`, `transaction` | rig action `external.py` does not mirror; TransactionEvent frames; `_open_transactions` already reads them | 4 |
| TC_K_58_CS | K | `notify_ev_charging_needs`, `online` | rig action `external.py` does not mirror; the CSMS's own socket state | 4 |

## Keeping this current

The list is derived, not maintained by hand: for each case body, the `ctx.cp.<name>`
attributes it reads are compared against the members `ExternalChargePoint` defines, and
anything left over is what makes the case skip. Two things move it: a case that stops
reading the station's inside, and a substitute added to `external.py` (a property backed by
the frames the run already records). Re-derive it after either, and before quoting a number
from it.
