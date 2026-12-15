"""Plug and charge: the contract certificate store and the decision to charge.

These tests are about the rule, not the wire: which chains the station accepts,
which EMAIDs it knows, and whether an EMAID may start a charge here and now.
The chain checks are structural (parse, validity window, issuing root, EMAID
present), because the suite ships no crypto library; the tests say that plainly
so nobody reads them as proof of a signature check.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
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
        self.assertTrue(any("trusted mobility operator root" in reason for _name, reason in store.rejected))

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
        later = NOW + timedelta(days=400)
        decision = pnc.PlugAndCharge(store).authorize(EMAID, online=True, now=later)
        self.assertEqual(decision.status, pnc.INVALID)
        self.assertIn("validity window", decision.reason)


class EmaidTest(unittest.TestCase):
    def test_the_emaid_is_read_from_the_common_name(self) -> None:
        certificate = x509.certificates_in(_pem("contract-cert-valid"))[0]
        self.assertEqual(pnc.emaid_of(certificate), EMAID)

    def test_an_ordinary_common_name_is_not_an_emaid(self) -> None:
        certificate = x509.certificates_in(_pem("cp-client"))[0]
        self.assertIsNone(pnc.emaid_of(certificate))


if __name__ == "__main__":
    unittest.main()
