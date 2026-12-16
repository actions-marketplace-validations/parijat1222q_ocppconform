"""Authorization storage on the charge point: local list and authorization cache.

Block C of Part 6 spends most of its cases on the two stores a charge point may
keep: the Local Authorization List that the CSMS pushes with ``SendLocalList``,
and the Authorization Cache it fills itself.  Both hold the same kind of entry,
both answer the same question ("what does this idToken do right now?"), and the
difference is who owns the data and how long it lives.

The lookup order is the one OCPP 2.0.1 gives: local list first (it is
authoritative), then the cache when caching is enabled and the entry is still
fresh, then the CSMS.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

ACCEPTED = "Accepted"


def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@dataclass
class AuthEntry:
    id_token: str
    type: str = "ISO14443"
    status: str = ACCEPTED
    expiry: str | None = None
    group_id_token: str | None = None
    #: monotonic time the entry was cached, for AuthCacheCtrlr.LifeTime.
    cached_at: float | None = None

    def expired(self, now: datetime | None = None) -> bool:
        when = _parse_time(self.expiry)
        if when is None:
            return False
        return when <= (now or datetime.now(timezone.utc))

    def to_json(self) -> dict:
        out: dict = {"idToken": {"idToken": self.id_token, "type": self.type}, "idTokenInfo": {"status": self.status}}
        if self.expiry:
            out["idTokenInfo"]["cacheExpiryDateTime"] = self.expiry
        if self.group_id_token:
            out["idTokenInfo"]["groupIdToken"] = {"idToken": self.group_id_token, "type": self.type}
        return out


@dataclass
class LocalAuthList:
    enabled: bool = False
    version: int = 0
    entries: dict[str, AuthEntry] = field(default_factory=dict)

    def apply(self, request: dict, on: "Callable[[str], bool] | None" = None) -> dict:
        """Answer a SendLocalListRequest; returns the response payload.

        The rules are the ones 2.0.1 gives for the two update types. A Full
        update replaces the list and stamps the version it was sent, even a
        version lower than the one the list already had: the CSMS is saying
        "this is the whole list, as of version N". A Differential update is
        applied on top of the current list and needs a version higher than the
        current one, otherwise the station answers VersionMismatch and changes
        nothing. An entry with no ``idTokenInfo`` in a differential update
        removes that token; the same entry in a full update simply adds a token
        with the station's default status.

        ``on`` reads the station's fault switches, so a case can name one
        defect in this decision and watch the check it declares fail.
        """
        switch = on or (lambda name: False)
        if not self.enabled:
            return {"status": "NotSupported"}
        update_type = request.get("updateType")
        version = request.get("versionNumber", 0)
        incoming = request.get("localAuthorizationList") or []
        if update_type == "Full":
            if not (switch("local_list_full_empty_ignored") and not incoming):
                self.entries = {}
                for item in incoming:
                    entry = _entry_from_json(item)
                    self.entries[entry.id_token] = entry
            if not switch("local_list_full_update_keeps_version"):
                self.version = version
            return {"status": "Accepted"}
        if update_type == "Differential":
            if version < self.version and not switch("local_list_version_mismatch_accepted"):
                return {"status": "VersionMismatch"}
            if not incoming and switch("local_list_differential_empty_clears"):
                self.entries = {}
            for item in incoming:
                entry = _entry_from_json(item)
                info = item.get("idTokenInfo")
                if info is None or entry.status == "Removed" or info.get("status") == "Removed":
                    if not switch("local_list_removal_ignored"):
                        self.entries.pop(entry.id_token, None)
                    continue
                if switch("local_list_differential_replaces_list"):
                    self.entries = {}
                self.entries[entry.id_token] = entry
            self.version = version
            return {"status": "Accepted"}
        return {"status": "Failed"}

    def lookup(self, token: str) -> AuthEntry | None:
        if not self.enabled:
            return None
        return self.entries.get(token)


@dataclass
class AuthCache:
    enabled: bool = False
    lifetime: int = 3600
    entries: dict[str, AuthEntry] = field(default_factory=dict)

    def store(self, entry: AuthEntry) -> None:
        if not self.enabled:
            return
        entry.cached_at = time.monotonic()
        self.entries[entry.id_token] = entry

    def lookup(self, token: str) -> AuthEntry | None:
        if not self.enabled:
            return None
        entry = self.entries.get(token)
        if entry is None:
            return None
        if entry.cached_at is not None and self.lifetime >= 0:
            if time.monotonic() - entry.cached_at > self.lifetime:
                self.entries.pop(token, None)
                return None
        return entry

    def clear(self) -> None:
        self.entries.clear()


def _entry_from_json(item: dict) -> AuthEntry:
    token = item.get("idToken") or {}
    info = item.get("idTokenInfo") or {}
    return AuthEntry(
        id_token=token.get("idToken", ""),
        type=token.get("type", "ISO14443"),
        status=info.get("status", ACCEPTED),
        expiry=info.get("cacheExpiryDateTime"),
        group_id_token=(info.get("groupIdToken") or {}).get("idToken"),
    )


class AuthStore:
    """Both stores, plus the decision the charge point makes with them."""

    def __init__(self, local_list: LocalAuthList | None = None, cache: AuthCache | None = None) -> None:
        self.local_list = local_list or LocalAuthList()
        self.cache = cache or AuthCache()
        #: Every idToken the CSMS has accepted, so a cached entry can be refreshed.
        self.last_csms_status: dict[str, str] = {}

    def lookup(self, token: str) -> tuple[AuthEntry | None, str]:
        """Return (entry, source) where source is local_list, cache or none."""
        entry = self.local_list.lookup(token)
        if entry is not None:
            return entry, "local_list"
        entry = self.cache.lookup(token)
        if entry is not None:
            return entry, "cache"
        return None, "none"

    def remember(self, token: str, status: str, *, expiry: str | None = None, group_id: str | None = None, token_type: str = "ISO14443") -> None:
        self.last_csms_status[token] = status
        self.cache.store(AuthEntry(id_token=token, type=token_type, status=status, expiry=expiry, group_id_token=group_id))

    def describe(self) -> str:
        return (
            f"local list {len(self.local_list.entries)} entries (v{self.local_list.version}, "
            f"{'enabled' if self.local_list.enabled else 'disabled'}), "
            f"cache {len(self.cache.entries)} entries ({'enabled' if self.cache.enabled else 'disabled'})"
        )
