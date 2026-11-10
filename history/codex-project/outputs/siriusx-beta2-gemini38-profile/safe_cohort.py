"""Smaller future cohort draft; no live counts or eligibility are asserted.

The calibration fixture stays byte-identical in cohort.py. Its observed 3984
tokens miss the requested margin. This separate draft is not sent upstream.
"""
from siriusx_beta2 import fixtures as f
from siriusx_optimizer.strategies.base import clone_payload
import cohort


def request(ratio):
    original = cohort.request(ratio)
    distinct = f.distinct(original)['retrieved_documents']
    units, duplicate_count = 28, 28*ratio//100
    documents = []
    for i, doc in enumerate(distinct[:units-duplicate_count]):
        documents.append(clone_payload(doc))
        if i < duplicate_count:
            documents.append(clone_payload(doc))
    original['retrieved_documents'] = documents
    return original
