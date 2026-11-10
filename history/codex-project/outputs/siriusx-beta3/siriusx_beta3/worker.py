"""Fixed supervised callback: exact document equality only, no network."""
from siriusx_optimizer.ephemeral_index import unit_key


def duplicate_indices(documents):
    if type(documents) is not list or len(documents) > 128:
        raise ValueError('OWNER_JOB_INVALID')
    seen = set()
    removed = []
    for index, doc in enumerate(documents):
        if type(doc) is not dict or type(doc.get('content')) is not str:
            raise ValueError('OWNER_JOB_INVALID')
        key = unit_key(doc)
        protected = any(doc.get(flag) is True for flag in ('protected', 'static', 'required'))
        if doc['content'] and key in seen and not protected:
            removed.append(index)
        else:
            seen.add(key)
    return removed


def transform(job):
    if type(job) is not dict or set(job) != {'documents'}:
        raise ValueError('OWNER_JOB_INVALID')
    return {'removed_indices': duplicate_indices(job['documents']), 'network_calls': 0}
