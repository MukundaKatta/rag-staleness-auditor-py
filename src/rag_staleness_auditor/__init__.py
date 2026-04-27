"""rag_staleness_auditor -- find stale RAG chunks before they reach a prompt.

Public surface (mirrors the JS sibling, plus a higher-level ``audit``):

    from rag_staleness_auditor import (
        audit,
        audit_staleness,
        filter_fresh,
        AuditReport,
        StalenessEntry,
    )

* ``audit(records, max_age_days=..., current_version=...)`` -- one-shot audit
  returning an :class:`AuditReport` with summary counts.
* ``audit_staleness(records, ...)`` -- per-doc list (JS-name parity).
* ``filter_fresh(records, ...)`` -- drop stale records from a retrieval list.
"""

from .auditor import (
    AuditReport,
    StalenessEntry,
    audit,
    audit_staleness,
    filter_fresh,
)

# JS-name aliases for cross-language search-and-port parity.
auditStaleness = audit_staleness
filterFresh = filter_fresh

__version__ = "0.1.0"
VERSION = __version__

__all__ = [
    "VERSION",
    "AuditReport",
    "StalenessEntry",
    "audit",
    "auditStaleness",
    "audit_staleness",
    "filterFresh",
    "filter_fresh",
]
