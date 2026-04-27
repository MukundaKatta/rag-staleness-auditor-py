"""Staleness auditing primitives for RAG document chunks.

Mirrors the JS sibling (``auditStaleness``, ``filterFresh``) with a higher-level
``audit()`` entry point that returns an :class:`AuditReport` summary.

Staleness signals (in the order they appear in ``reasons``):

* ``"too_old"`` -- the doc's ``date_field`` is missing OR more than
  ``max_age_days`` days behind ``now``. Missing dates count as infinitely old
  to match the JS sibling's ``Infinity`` fallback.
* ``"version_mismatch"`` -- ``current_version`` was supplied AND the doc's
  ``version_field`` exists AND doesn't equal ``current_version``.

Date parsing is permissive: accepts ISO-8601 strings (``Z`` suffix accepted),
``datetime`` instances (naive treated as UTC), and Unix-epoch ints/floats in
seconds. Returns ``None`` (treated as infinitely old) on parse failure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, List, Mapping, Optional, Sequence, Union

DateLike = Union[str, datetime, int, float, None]

_SECONDS_PER_DAY = 86_400.0


@dataclass(frozen=True)
class StalenessEntry:
    """Per-document audit result.

    Attributes:
        id: Document identifier (taken from the record's ``id`` field).
        stale: ``True`` iff at least one staleness signal fired.
        age_days: Days since ``date_field``; ``math.inf`` if the date is
            missing or unparseable.
        reasons: Subset of ``("too_old", "version_mismatch")``.
    """

    id: Any
    stale: bool
    age_days: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class AuditReport:
    """Aggregated audit summary returned by :func:`audit`.

    Attributes:
        total: Total records audited.
        stale_count: Number of records marked stale.
        fresh_count: Number of records still fresh.
        stale_ids: Convenience list of stale document ids.
        entries: Per-document detail, one :class:`StalenessEntry` per record
            in the same order as the input.
    """

    total: int
    stale_count: int
    fresh_count: int
    stale_ids: List[Any]
    entries: List[StalenessEntry]

    @property
    def all_fresh(self) -> bool:
        """``True`` iff no records are stale."""
        return self.stale_count == 0


def audit_staleness(
    records: Sequence[Mapping[str, Any]],
    *,
    now: Optional[DateLike] = None,
    max_age_days: float = 30,
    current_version: Optional[str] = None,
    date_field: str = "updated_at",
    version_field: str = "version",
) -> List[StalenessEntry]:
    """Compute per-record staleness verdicts.

    Mirrors the JS sibling's ``auditStaleness``. ``now`` defaults to the
    current UTC time; pass a fixed value in tests so results are deterministic.
    """
    now_ts = _to_epoch_seconds(now) if now is not None else _utc_now_epoch()
    out: List[StalenessEntry] = []
    for doc in records:
        if not isinstance(doc, Mapping):
            raise TypeError(
                "audit_staleness: every record must be a Mapping; got "
                + type(doc).__name__
            )
        age = _age_days(doc.get(date_field), now_ts)
        reasons: List[str] = []
        if age > max_age_days:
            reasons.append("too_old")
        if (
            current_version is not None
            and doc.get(version_field) is not None
            and doc.get(version_field) != current_version
        ):
            reasons.append("version_mismatch")
        out.append(
            StalenessEntry(
                id=doc.get("id"),
                stale=len(reasons) > 0,
                age_days=age,
                reasons=reasons,
            )
        )
    return out


def audit(
    records: Sequence[Mapping[str, Any]],
    *,
    max_age_days: float = 90,
    current_version: Optional[str] = None,
    date_field: str = "updated_at",
    version_field: str = "version",
    now: Optional[DateLike] = None,
) -> AuditReport:
    """Run a staleness audit and return an :class:`AuditReport` summary.

    Higher-level than :func:`audit_staleness`: returns counts + ids in one
    structured object, suited for "did my retrieval pull anything stale?"
    style checks before prompt-building.
    """
    entries = audit_staleness(
        records,
        now=now,
        max_age_days=max_age_days,
        current_version=current_version,
        date_field=date_field,
        version_field=version_field,
    )
    stale_ids = [e.id for e in entries if e.stale]
    return AuditReport(
        total=len(entries),
        stale_count=len(stale_ids),
        fresh_count=len(entries) - len(stale_ids),
        stale_ids=stale_ids,
        entries=entries,
    )


def filter_fresh(
    records: Sequence[Mapping[str, Any]],
    *,
    now: Optional[DateLike] = None,
    max_age_days: float = 30,
    current_version: Optional[str] = None,
    date_field: str = "updated_at",
    version_field: str = "version",
) -> List[Mapping[str, Any]]:
    """Return only the records that aren't stale -- mirrors JS ``filterFresh``."""
    entries = audit_staleness(
        records,
        now=now,
        max_age_days=max_age_days,
        current_version=current_version,
        date_field=date_field,
        version_field=version_field,
    )
    stale_ids = {e.id for e in entries if e.stale}
    return [doc for doc in records if doc.get("id") not in stale_ids]


# ---------------------------------------------------------------------------
# date helpers
# ---------------------------------------------------------------------------

def _utc_now_epoch() -> float:
    return datetime.now(tz=timezone.utc).timestamp()


def _to_epoch_seconds(value: DateLike) -> Optional[float]:
    """Best-effort conversion of various date-like inputs to UTC epoch seconds.

    Returns ``None`` on parse failure (callers treat that as infinitely old).
    """
    if value is None:
        return None
    if isinstance(value, bool):  # bool is an int subclass; reject explicitly
        return None
    if isinstance(value, (int, float)) and not math.isnan(value):
        return float(value)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.timestamp()
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        # datetime.fromisoformat handles "Z" suffix only on Python 3.11+.
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return None


def _age_days(value: DateLike, now_ts: float) -> float:
    epoch = _to_epoch_seconds(value)
    if epoch is None:
        return math.inf
    return math.floor((now_ts - epoch) / _SECONDS_PER_DAY)
