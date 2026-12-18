"""Plug and Charge: contract certificates, EMAIDs and the decision to charge.

This module is the station's plug-and-charge policy, kept out of the charge
point so it can be tested on its own. Three questions live here:

* is a contract certificate chain acceptable, given the mobility operator roots
  the station trusts (``ContractCertificateStore.install``);
* which EMAID does an installed contract certificate belong to;
* may this EMAID start a charge, here and now, online or offline
  (``PlugAndCharge.authorize``).

What it does not do, and says so rather than pretending: this module's own chain
rule does not verify signatures. A contract chain is accepted when it parses,
every certificate in it is valid at the moment of the decision, the leaf was
issued by a root the station trusts, and the leaf carries an EMAID. That is the
shape of the rule. Signature verification lives in :func:`ocppconform.x509.verify_chain`
and is what the reference station applies to a ``CertificateSigned`` chain; a real
station would apply it here too, and check revocation, which neither path does. The
cases built on this module assert the shape and the decision, and the documentation
says which part is structural.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import x509

ACCEPTED = "Accepted"
INVALID = "Invalid"
UNKNOWN = "Unknown"
FAILED = "Failed"


class PncError(ValueError):
    """A contract certificate or an EMAID the station cannot accept."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def emaid_of(certificate: x509.Certificate) -> str | None:
    """The EMAID a contract certificate carries, from its SAN or its subject CN.

    An EMAID starts with an e-mobility provider prefix and an optional country
    code, for example ``DE-8AC-1234567``; the check here is the shape, not the
    registry behind it.
    """
    candidates = list(certificate.san) + [certificate.common_name]
    for candidate in candidates:
        text = (candidate or "").strip()
        if not text:
            continue
        upper = text.upper()
        if upper.startswith(("EMAID:", "CONTRACT:")):
            text = text.split(":", 1)[1].strip()
        parts = text.split("-")
        if len(parts) >= 2 and 2 <= len(parts[0]) <= 3 and parts[0].isalpha():
            return text
    return None


@dataclass
class ContractCertificate:
    emaid: str
    certificate: x509.Certificate
    chain: list[x509.Certificate] = field(default_factory=list)
    installed_at: datetime | None = None

    def valid_at(self, when: datetime | None = None) -> bool:
        return self.certificate.valid_at(when)


class ContractCertificateStore:
    """The contract certificates this station accepted, keyed by EMAID."""

    def __init__(self, mo_roots: list[x509.Certificate] | None = None) -> None:
        self.mo_roots = list(mo_roots or [])
        self.entries: dict[str, ContractCertificate] = {}
        self.rejected: list[tuple[str, str]] = []

    # ---------------------------------------------------------------- install
    def install(self, pem_text: str, *, now: datetime | None = None) -> str:
        """Accept or refuse a contract certificate chain; returns the status."""
        when = now or _now()
        try:
            chain = x509.certificates_in(pem_text)
        except x509.X509Error as exc:
            self.rejected.append((pem_text[:40], f"unparsable chain: {exc}"))
            return FAILED
        if not chain:
            self.rejected.append((pem_text[:40], "empty chain"))
            return FAILED
        leaf = chain[0]
        if not leaf.valid_at(when):
            self.rejected.append((leaf.common_name, "leaf is outside its validity window"))
            return FAILED
        for certificate in chain:
            if not certificate.valid_at(when):
                self.rejected.append((certificate.common_name, "a certificate in the chain is expired"))
                return FAILED
        trust = self._trusted(chain, when)
        if not trust.ok:
            self.rejected.append((leaf.common_name, trust.reason or "the chain is not trusted"))
            return FAILED
        emaid = emaid_of(leaf)
        if emaid is None:
            self.rejected.append((leaf.common_name, "the leaf carries no EMAID"))
            return FAILED
        self.entries[emaid] = ContractCertificate(emaid=emaid, certificate=leaf, chain=chain, installed_at=when)
        return ACCEPTED

    def _trusted(self, chain: list[x509.Certificate], when: datetime) -> x509.ChainCheck:
        """Whether a trusted root actually signed this chain.

        The names lining up is not trust: a certificate that names a trusted root as its
        issuer, but was signed by another key, used to be installed here. Every signature
        in the chain is verified against the key of the certificate above it, up to an
        installed root.
        """
        if not self.mo_roots:
            return x509.ChainCheck(False, "no mobility operator root is trusted, so no chain can be")
        return x509.verify_chain(chain, self.mo_roots, when=when)

    # ----------------------------------------------------------------- lookup
    def lookup(self, emaid: str) -> ContractCertificate | None:
        return self.entries.get(emaid)

    def delete(self, emaid: str) -> bool:
        return self.entries.pop(emaid, None) is not None

    def describe(self) -> str:
        return f"{len(self.entries)} contract certificate(s), {len(self.mo_roots)} trusted root(s)"


@dataclass
class Decision:
    status: str
    reason: str
    asks_csms: bool = False
    #: The EMAID the decision was about, when the presented material named one.
    emaid: str | None = None


class PlugAndCharge:
    """Whether an EMAID may charge, given the station's configuration."""

    def __init__(
        self,
        store: ContractCertificateStore,
        *,
        central_validation_allowed: bool = False,
        installation_enabled: bool = True,
        contract_validation_offline: bool = True,
        offline_unknown_allowed: bool = False,
        local_cache: set[str] | None = None,
    ) -> None:
        self.store = store
        self.central_validation_allowed = central_validation_allowed
        self.installation_enabled = installation_enabled
        #: Whether a contract certificate may be validated while the station is offline
        #: at all (``ISO15118Ctrlr.ContractValidationOffline``).
        self.contract_validation_offline = contract_validation_offline
        self.offline_unknown_allowed = offline_unknown_allowed
        self.local_cache = set(local_cache or ())

    def authorize(self, emaid: str, *, online: bool = True, now: datetime | None = None) -> Decision:
        when = now or _now()
        known = self.store.lookup(emaid)
        if known is not None and not known.valid_at(when):
            return Decision(INVALID, "the contract certificate is outside its validity window")
        if online:
            if self.central_validation_allowed:
                # The station cannot decide alone: it has to ask the CSMS.
                return Decision(ACCEPTED, "central contract validation", asks_csms=True)
            if known is None:
                return Decision(INVALID, "the EMAID is not installed and validation is local")
            return Decision(ACCEPTED, "validated locally against a trusted mobility operator root")
        # Offline: only what the station already holds can start a charge.
        if not self.contract_validation_offline:
            return Decision(INVALID, "the station does not validate contract certificates offline")
        if known is not None:
            return Decision(ACCEPTED, "known contract certificate, offline")
        if emaid in self.local_cache:
            return Decision(ACCEPTED, "EMAID known from the local authorization list, offline")
        if self.offline_unknown_allowed:
            return Decision(ACCEPTED, "unknown EMAID allowed offline by configuration")
        return Decision(INVALID, "unknown EMAID while offline")

    def present(self, pem_text: str, *, online: bool = True, now: datetime | None = None) -> Decision:
        """The EV presented a contract certificate chain at plug-in; decide.

        Online the chain is checked the way :meth:`ContractCertificateStore.install`
        checks it: it parses, every certificate is valid now, a trusted mobility
        operator root issued the leaf, and the leaf names an EMAID. A chain that
        passes is accepted locally; one that does not is refused, unless central
        contract validation is allowed, in which case the CSMS decides.

        Offline the chain check is not enough, because the station cannot check
        revocation: the EMAID has to be one the station already holds (an
        installed contract certificate, or an entry in the authorization cache or
        local list), and ``contract_validation_offline`` has to allow it at all.

        Presenting a chain does not add it to the store. The store holds what was
        installed through ISO 15118 certificate installation, so an EMAID that is
        merely presented while offline cannot vouch for itself.
        """
        when = now or _now()
        emaid: str | None = None
        acceptable = False
        try:
            chain = x509.certificates_in(pem_text)
        except x509.X509Error:
            chain = []
        if chain:
            leaf = chain[0]
            emaid = emaid_of(leaf)
            acceptable = (
                emaid is not None
                and all(certificate.valid_at(when) for certificate in chain)
                and self.store._trusted(chain, when).ok
            )
        if online:
            if self.central_validation_allowed:
                return Decision(
                    ACCEPTED,
                    "central contract validation: the station cannot check this chain itself",
                    asks_csms=True,
                    emaid=emaid,
                )
            if acceptable:
                return Decision(ACCEPTED, "validated locally against a trusted mobility operator root", emaid=emaid)
            return Decision(INVALID, "the presented contract certificate chain is not acceptable here", emaid=emaid)
        if emaid is None:
            return Decision(INVALID, "the presented contract certificate names no EMAID")
        decision = self.authorize(emaid, online=False, now=when)
        decision.emaid = emaid
        return decision

    def install(self, pem_text: str, *, now: datetime | None = None) -> str:
        if not self.installation_enabled:
            return FAILED
        return self.store.install(pem_text, now=now)
