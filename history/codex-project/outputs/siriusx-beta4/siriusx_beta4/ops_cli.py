"""Local-only metadata summary and optional invoice reconciliation."""
import argparse
import json
from pathlib import Path

from siriusx_beta3.telemetry import Journal

from .ops import MetadataJournal, reconcile, summary


def main(argv=None):
    parser = argparse.ArgumentParser(description='Metadata-only private beta operations report')
    parser.add_argument('--state', type=Path, required=True)
    parser.add_argument('--invoice', type=Path)
    args = parser.parse_args(argv)
    rows = Journal(args.state / 'metadata-beta3.jsonl').records()
    billing = MetadataJournal(args.state / 'billing-beta4.jsonl', billing=True).records()
    events = MetadataJournal(args.state / 'ops-beta4.jsonl', billing=False).records()
    result = {'metrics': summary(rows, events, billing)}
    if args.invoice is not None:
        if args.invoice.stat().st_size > 2048:
            raise ValueError('BETA4_INVOICE_REJECTED')
        result['reconciliation'] = reconcile(billing, events,
            json.loads(args.invoice.read_text(encoding='utf-8')))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
