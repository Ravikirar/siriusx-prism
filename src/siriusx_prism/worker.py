"""Supervised callback: exact duplicate detection only. No network, no I/O."""
from siriusx_optimizer.ephemeral_index import unit_key

MAX_DOCUMENTS = 64


def duplicate_indices(documents):
    """Indices of later documents that exactly repeat an earlier one.

    The whole unit (source and content) must match. Protected documents are
    never removed. Empty documents are never treated as duplicates."""
    if type(documents) is not list or len(documents) > MAX_DOCUMENTS:
        raise ValueError("JOB_INVALID")
    seen, removed = set(), []
    for index, doc in enumerate(documents):
        if type(doc) is not dict or type(doc.get("content")) is not str:
            raise ValueError("JOB_INVALID")
        key = unit_key(doc)
        protected = any(doc.get(flag) is True for flag in ("protected", "static", "required"))
        if doc["content"] and key in seen and not protected:
            removed.append(index)
        else:
            seen.add(key)
    return removed


def transform(job):
    if type(job) is not dict or set(job) != {"documents"}:
        raise ValueError("JOB_INVALID")
    return {"removed_indices": duplicate_indices(job["documents"]), "network_calls": 0}
