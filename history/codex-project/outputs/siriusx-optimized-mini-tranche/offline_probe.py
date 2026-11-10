"""One representative full path; real OS isolation, mock HTTP/disposable ledger."""
if __name__ == '__mp_main__':
    from mini_worker import transform as _fixed_transform
    assert _fixed_transform.__module__ == 'mini_worker'

if __name__ == '__main__':
    import asyncio
    import json
    import logging
    from pathlib import Path
    import tempfile
    import httpx
    from accounting import NativeSpendLedger
    import economics_correction as e
    import mini_policy as policy
    import mini_run as run
    import native_protocol as p
    from siriusx_beta2 import fixtures as f

    logging.disable(logging.CRITICAL)
    class Pieces(httpx.AsyncByteStream):
        def __init__(self, data): self.data = data
        async def __aiter__(self):
            for i in range(0, len(self.data), 7): yield self.data[i:i+7]
    def handler(request):
        value = json.loads(request.content)
        native = value.get('generateContentRequest', value)
        units = native['contents'][-1]['parts'][0]['text'].count('Source SYNTHETIC_')
        count = 3235 if units == 28 else 1095
        if request.url.path.endswith(':countTokens'):
            return httpx.Response(200, json={'totalTokens': count})
        value = dict(modelVersion=p.MODEL, usageMetadata=dict(promptTokenCount=count,
            candidatesTokenCount=40, totalTokenCount=count+40),
            candidates=[{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(f.EXPECTED, ensure_ascii=False)}]}}])
        return httpx.Response(200, stream=Pieces(b'data: '+p.encode(value)+b'\n\n'))
    here = Path(__file__).resolve().parent
    # Retain mock-only ledger evidence: Windows SQLite handles may outlive the
    # temporary-directory context. Shared live ledgers are never deleted.
    with tempfile.TemporaryDirectory(dir=here, prefix='offline-probe-', delete=False) as directory:
        supervisor = policy.ReadyOnlySupervisor()
        try:
            supervisor.startup(warm_workers=2, timeout_seconds=15)
            run.HERE = Path(directory); (run.HERE/'run').mkdir()
            run.PAIRS = ((70, 'B'),)
            state = asyncio.run(run.collect('TEST_ONLY_PROBE_KEY', NativeSpendLedger(run.HERE/'spend.sqlite3', e.LIMITS),
                supervisor, transport=httpx.MockTransport(handler), pause=0))
            row = state['pairs'][0]['optimized']
            result = dict(source='TEST_DATA', live_provider_calls=0, samples=1,
                strategy=row['strategy'], quality=row['integrity_quality'],
                transform_ms=row['transform_ms'], optimization_ms=row['optimization_ms'],
                gate='PASS' if row['strategy']=='DEDUPLICATE' and row['optimization_ms']<=500 else 'FAIL',
                worker_stats=supervisor.stats())
            (here/'offline-probe.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
            print(json.dumps(result))
        finally:
            supervisor.close()
