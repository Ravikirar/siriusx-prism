"""Metadata-only diagnosis of the wheel-installed supervised synthetic job."""
from time import perf_counter

from siriusx_beta2.qualified_service import QualifiedBetaService
from siriusx_beta2_stage7 import count_only, live_policy
from siriusx_beta2_stage7.calibration import Stop


def main():
    original, transformed = QualifiedBetaService._candidate(5)
    before = count_only.record_receipt(original, 3248, 'LIVE_GEMINI_COUNT_TOKENS')
    after = count_only.record_receipt(transformed, 1108, 'LIVE_GEMINI_COUNT_TOKENS')
    worker = live_policy.LiveReadySupervisor()
    try:
        worker.startup(warm_workers=2, timeout_seconds=15)
        original_call = worker.call
        def observed_call(*args, **kwargs):
            outcome = original_call(*args, **kwargs)
            print('WORKER_OUTCOME', 'PASS' if outcome.success else outcome.failure.code)
            return outcome
        worker.call = observed_call
        started = perf_counter()
        try:
            _payload, result = live_policy.prepare(5, original, transformed, before, after,
                worker, guard=lambda: None)
            print('PREPARE_PASS', result['quality'])
        except Stop as error:
            print('PREPARE_STOP', error.code,
                  'ELAPSED_MS', round((perf_counter() - started) * 1000, 1),
                  'READY_AFTER', worker.ready(),
                  'STATS', {key: value for key, value in worker.stats().items()
                            if key in {'idle_workers', 'live_workers', 'inflight',
                                       'callbacks_started', 'callbacks_succeeded'}})
    finally:
        worker.close()


if __name__ == '__main__':
    main()
