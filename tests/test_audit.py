"""Tests for the rag_staleness_auditor public surface."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import pytest

from rag_staleness_auditor import (
    AuditReport,
    StalenessEntry,
    audit,
    audit_staleness,
    filter_fresh,
)

NOW = datetime(2026, 4, 27, tzinfo=timezone.utc)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def test_audit_returns_audit_report_with_counts():
    records = [
        {"id": "fresh", "updated_at": _iso(1)},
        {"id": "stale", "updated_at": _iso(120)},
    ]
    rpt = audit(records, max_age_days=30, now=NOW)
    assert isinstance(rpt, AuditReport)
    assert rpt.total == 2
    assert rpt.stale_count == 1
    assert rpt.fresh_count == 1
    assert rpt.stale_ids == ["stale"]
    assert rpt.all_fresh is False


def test_audit_marks_too_old():
    records = [{"id": "x", "updated_at": _iso(91)}]
    rpt = audit(records, max_age_days=90, now=NOW)
    assert rpt.entries[0].stale is True
    assert "too_old" in rpt.entries[0].reasons


def test_audit_marks_version_mismatch():
    records = [{"id": "v1", "updated_at": _iso(1), "version": "v1"}]
    rpt = audit(records, current_version="v3", now=NOW, max_age_days=90)
    e = rpt.entries[0]
    assert e.stale is True
    assert e.reasons == ["version_mismatch"]


def test_audit_combines_reasons_in_order():
    records = [{"id": "x", "updated_at": _iso(120), "version": "v1"}]
    rpt = audit(records, current_version="v3", max_age_days=30, now=NOW)
    assert rpt.entries[0].reasons == ["too_old", "version_mismatch"]


def test_audit_missing_date_field_treated_as_infinitely_old():
    records = [{"id": "no-date"}]
    rpt = audit(records, max_age_days=90, now=NOW)
    assert rpt.entries[0].age_days == math.inf
    assert "too_old" in rpt.entries[0].reasons


def test_audit_unparseable_date_treated_as_infinitely_old():
    records = [{"id": "bad", "updated_at": "yesterday-ish"}]
    rpt = audit(records, max_age_days=30, now=NOW)
    assert rpt.entries[0].age_days == math.inf


def test_audit_supports_datetime_input():
    when = NOW - timedelta(days=10)
    records = [{"id": "x", "updated_at": when}]
    rpt = audit(records, max_age_days=30, now=NOW)
    assert rpt.entries[0].stale is False
    assert rpt.entries[0].age_days == 10


def test_audit_supports_unix_epoch_input():
    epoch = (NOW - timedelta(days=5)).timestamp()
    records = [{"id": "x", "updated_at": epoch}]
    rpt = audit(records, max_age_days=30, now=NOW)
    assert rpt.entries[0].age_days == 5
    assert rpt.entries[0].stale is False


def test_audit_custom_field_names():
    records = [{"id": "x", "stamped_at": _iso(1), "schema": "v2"}]
    rpt = audit(
        records,
        max_age_days=30,
        current_version="v3",
        date_field="stamped_at",
        version_field="schema",
        now=NOW,
    )
    assert rpt.entries[0].reasons == ["version_mismatch"]


def test_audit_no_current_version_does_not_mismatch():
    records = [{"id": "x", "updated_at": _iso(1), "version": "v1"}]
    rpt = audit(records, max_age_days=30, now=NOW)  # current_version=None
    assert rpt.entries[0].stale is False


def test_audit_record_without_version_field_skips_version_check():
    records = [{"id": "x", "updated_at": _iso(1)}]
    rpt = audit(records, current_version="v3", max_age_days=30, now=NOW)
    assert rpt.entries[0].stale is False


def test_filter_fresh_drops_stale_records_only():
    records = [
        {"id": "a", "updated_at": _iso(1)},
        {"id": "b", "updated_at": _iso(120)},
        {"id": "c", "updated_at": _iso(2)},
    ]
    out = filter_fresh(records, max_age_days=30, now=NOW)
    ids = [r["id"] for r in out]
    assert ids == ["a", "c"]


def test_audit_staleness_returns_per_doc_list():
    records = [
        {"id": "a", "updated_at": _iso(1)},
        {"id": "b", "updated_at": _iso(50)},
    ]
    out = audit_staleness(records, max_age_days=30, now=NOW)
    assert len(out) == 2
    assert all(isinstance(e, StalenessEntry) for e in out)
    assert out[0].stale is False
    assert out[1].stale is True


def test_audit_rejects_non_mapping_record():
    with pytest.raises(TypeError):
        audit_staleness(["not-a-dict"], max_age_days=30, now=NOW)  # type: ignore[list-item]


def test_audit_all_fresh_property():
    records = [{"id": "x", "updated_at": _iso(1)}]
    rpt = audit(records, max_age_days=30, now=NOW)
    assert rpt.all_fresh is True
