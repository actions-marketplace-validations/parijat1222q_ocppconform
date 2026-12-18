"""Plug and charge: the contract certificate store and the decision to charge.

These tests are about the rule, not the wire: which chains the station accepts,
which EMAIDs it knows, and whether an EMAID may start a charge here and now.
The trust decision verifies every signature in the chain against the key of the
certificate above it, up to an installed mobility operator root, in pure Python
(``ocppconform.x509``); a chain that only names a trusted root is refused.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path

from ocppconform import pnc, x509

CERTS = Path(__file__).resolve().parent.parent / "src" / "ocppconform" / "certs"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
EMAID = "DE-8AC-1234567"
OTHER_EMAID = "NL-TNM-7654321"


def _pem(name: str) -> str:
    return (CERTS / f"{name}.pem").read_text(encoding="utf-8")


def _root(name: str = "mo-root") -> x509.Certificate:
    return x509.certificates_in(_pem(name))[0]


def _store() -> pnc.ContractCertificateStore:
    return pnc.ContractCertificateStore(mo_roots=[_root()])


class ContractCertificateStoreTest(unittest.TestCase):
    def test_a_valid_chain_is_accepted_and_kept_under_its_emaid(self) -> None:
        store = _store()
        status = store.install(_pem("contract-cert-valid"), now=NOW)
        self.assertEqual(status, pnc.ACCEPTED)
        entry = store.lookup(EMAID)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.valid_at(NOW))

    def test_a_chain_from_an_untrusted_root_is_refused(self) -> None:
        store = _store()
        status = store.install(_pem("contract-cert-unknown-root"), now=NOW)
        self.assertEqual(status, pnc.FAILED)
        self.assertEqual(store.entries, {})
        self.assertTrue(
            any("not installed" in reason or "trusted" in reason for _name, reason in store.rejected),
            store.rejected,
        )

    def test_an_expired_contract_certificate_is_refused(self) -> None:
        store = _store()
        status = store.install(_pem("contract-cert-expired"), now=NOW)
        self.assertEqual(status, pnc.FAILED)
        self.assertTrue(any("validity window" in reason for _name, reason in store.rejected))

    def test_a_certificate_without_an_emaid_is_refused(self) -> None:
        store = pnc.ContractCertificateStore(mo_roots=[x509.certificates_in(_pem("root-ca-1"))[0]])
        # The station certificate fixtures carry an ordinary common name, not an EMAID.
        status = store.install(_pem("cp-client"), now=NOW)
        self.assertEqual(status, pnc.FAILED)
        self.assertTrue(any("no EMAID" in reason or "root" in reason for _name, reason in store.rejected))

    def test_install_can_be_turned_off_by_configuration(self) -> None:
        store = _store()
        policy = pnc.PlugAndCharge(store, installation_enabled=False)
        self.assertEqual(policy.install(_pem("contract-cert-valid"), now=NOW), pnc.FAILED)
        self.assertEqual(store.entries, {})


class PlugAndChargePolicyTest(unittest.TestCase):
    def _installed(self) -> pnc.PlugAndCharge:
        store = _store()
        store.install(_pem("contract-cert-valid"), now=NOW)
        return pnc.PlugAndCharge(store)

    def test_local_validation_accepts_an_installed_emaid_without_asking_the_csms(self) -> None:
        decision = self._installed().authorize(EMAID, online=True, now=NOW)
        self.assertEqual(decision.status, pnc.ACCEPTED)
        self.assertFalse(decision.asks_csms)

    def test_local_validation_refuses_an_unknown_emaid(self) -> None:
        decision = self._installed().authorize(OTHER_EMAID, online=True, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)

    def test_central_validation_always_asks_the_csms(self) -> None:
        store = _store()
        policy = pnc.PlugAndCharge(store, central_validation_allowed=True)
        decision = policy.authorize(OTHER_EMAID, online=True, now=NOW)
        self.assertEqual(decision.status, pnc.ACCEPTED)
        self.assertTrue(decision.asks_csms)

    def test_offline_accepts_a_known_emaid_and_refuses_an_unknown_one(self) -> None:
        policy = self._installed()
        self.assertEqual(policy.authorize(EMAID, online=False, now=NOW).status, pnc.ACCEPTED)
        self.assertEqual(policy.authorize(OTHER_EMAID, online=False, now=NOW).status, pnc.INVALID)

    def test_offline_accepts_an_emaid_from_the_local_list(self) -> None:
        policy = pnc.PlugAndCharge(_store(), local_cache={OTHER_EMAID})
        self.assertEqual(policy.authorize(OTHER_EMAID, online=False, now=NOW).status, pnc.ACCEPTED)

    def test_offline_unknown_allowed_is_configuration_not_a_constant(self) -> None:
        policy = pnc.PlugAndCharge(_store(), offline_unknown_allowed=True)
        self.assertEqual(policy.authorize(OTHER_EMAID, online=False, now=NOW).status, pnc.ACCEPTED)

    def test_an_installed_emaid_whose_certificate_expired_is_refused(self) -> None:
        store = _store()
        store.install(_pem("contract-cert-valid"), now=NOW)
        later = datetime(2051, 1, 1, tzinfo=timezone.utc)
        decision = pnc.PlugAndCharge(store).authorize(EMAID, online=True, now=later)
        self.assertEqual(decision.status, pnc.INVALID)
        self.assertIn("validity window", decision.reason)

    def test_offline_validation_can_be_turned_off_by_configuration(self) -> None:
        store = _store()
        store.install(_pem("contract-cert-valid"), now=NOW)
        policy = pnc.PlugAndCharge(store, contract_validation_offline=False)
        decision = policy.authorize(EMAID, online=False, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)
        self.assertIn("offline", decision.reason)
        # Online the same station still validates the certificate it holds.
        self.assertEqual(policy.authorize(EMAID, online=True, now=NOW).status, pnc.ACCEPTED)


class PresentedCertificateTest(unittest.TestCase):
    """What the EV hands over at plug-in, and what the station makes of it."""

    def test_a_chain_the_station_can_check_is_accepted_online_and_not_installed(self) -> None:
        store = _store()
        decision = pnc.PlugAndCharge(store).present(_pem("contract-cert-valid"), online=True, now=NOW)
        self.assertEqual(decision.status, pnc.ACCEPTED)
        self.assertEqual(decision.emaid, EMAID)
        # Presenting is not installing: the store only holds what was installed.
        self.assertIsNone(store.lookup(EMAID))

    def test_a_chain_from_an_untrusted_root_is_refused_when_the_station_must_decide(self) -> None:
        decision = pnc.PlugAndCharge(_store()).present(_pem("contract-cert-unknown-root"), online=True, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)
        self.assertEqual(decision.emaid, EMAID)

    def test_an_expired_chain_is_refused_when_the_station_must_decide(self) -> None:
        decision = pnc.PlugAndCharge(_store()).present(_pem("contract-cert-expired"), online=True, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)

    def test_an_untrusted_chain_goes_to_the_csms_when_central_validation_is_allowed(self) -> None:
        policy = pnc.PlugAndCharge(_store(), central_validation_allowed=True)
        decision = policy.present(_pem("contract-cert-unknown-root"), online=True, now=NOW)
        self.assertEqual(decision.status, pnc.ACCEPTED)
        self.assertTrue(decision.asks_csms)

    def test_offline_a_valid_chain_alone_is_not_enough(self) -> None:
        # The station cannot check revocation offline, so a chain it has not
        # cached is refused even though the chain itself would pass.
        decision = pnc.PlugAndCharge(_store()).present(_pem("contract-cert-valid"), online=False, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)

    def test_offline_a_cached_emaid_is_accepted(self) -> None:
        policy = pnc.PlugAndCharge(_store(), local_cache={EMAID})
        decision = policy.present(_pem("contract-cert-valid"), online=False, now=NOW)
        self.assertEqual(decision.status, pnc.ACCEPTED)
        self.assertEqual(decision.emaid, EMAID)

    def test_offline_a_cached_emaid_is_refused_when_offline_validation_is_off(self) -> None:
        policy = pnc.PlugAndCharge(_store(), local_cache={EMAID}, contract_validation_offline=False)
        decision = policy.present(_pem("contract-cert-valid"), online=False, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)

    def test_something_that_is_not_a_certificate_is_refused(self) -> None:
        decision = pnc.PlugAndCharge(_store()).present("not a certificate", online=True, now=NOW)
        self.assertEqual(decision.status, pnc.INVALID)
        self.assertIsNone(decision.emaid)


class EmaidTest(unittest.TestCase):
    def test_the_emaid_is_read_from_the_common_name(self) -> None:
        certificate = x509.certificates_in(_pem("contract-cert-valid"))[0]
        self.assertEqual(pnc.emaid_of(certificate), EMAID)

    def test_an_ordinary_common_name_is_not_an_emaid(self) -> None:
        certificate = x509.certificates_in(_pem("cp-client"))[0]
        self.assertIsNone(pnc.emaid_of(certificate))


if __name__ == "__main__":
    unittest.main()


class ForgedContractChainTest(unittest.TestCase):
    """A chain whose names line up but whose signature does not.

    The store used to trust a chain when the issuer names matched an installed root, so a
    leaf that named a trusted root but was signed by another key was installed. The trust
    decision now verifies every signature up to the root.
    """

    def _store(self) -> "pnc.ContractCertificateStore":
        from pathlib import Path

        from ocppconform import pnc, x509

        certs = Path(pnc.__file__).parent / "certs"
        return pnc.ContractCertificateStore(mo_roots=x509.certificates_in((certs / "root-ca-1.pem").read_text()))

    def test_a_forged_contract_chain_is_refused_for_its_signature(self) -> None:
        from pathlib import Path

        from ocppconform import pnc

        certs = Path(pnc.__file__).parent / "certs"
        store = self._store()
        status = store.install((certs / "chain-forged.pem").read_text(), now=NOW)
        self.assertEqual(status, pnc.FAILED)
        self.assertEqual(store.entries, {})
        reasons = " ".join(reason for _name, reason in store.rejected)
        self.assertIn("signature", reasons)
        self.assertNotIn("EMAID", reasons)

    def test_a_genuine_chain_still_installs(self) -> None:
        from pathlib import Path

        from ocppconform import pnc

        certs = Path(pnc.__file__).parent / "certs"
        store = _store()
        self.assertEqual(store.install(_pem("contract-cert-valid"), now=NOW), pnc.ACCEPTED)
