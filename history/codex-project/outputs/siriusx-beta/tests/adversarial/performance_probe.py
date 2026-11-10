"""Optional synthetic scaling probe. Prints counts/timing only, no content.

Run from repository root: python tests/adversarial/performance_probe.py
Not a timing assertion: hardware-dependent observations are audit evidence.
"""
import json
from pathlib import Path
import sys
from statistics import median
from time import perf_counter
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from siriusx_optimizer.structure import inspect_structure
from siriusx_optimizer.tokenization import HeuristicTokenCounter
from siriusx_optimizer.context import build_context_plan


def measure(function, payload):
    timings = []
    for _ in range(3):
        start = perf_counter(); function(payload); timings.append((perf_counter() - start) * 1000)
    return round(median(timings), 3)


def main():
    measurements = []
    for count in (500, 1000, 2000):
        request = {'messages': [], 'retrieved_documents': [
            {'content': 'Common synthetic retrieval prefix. ' * 4 + f'Unique item {i}'} for i in range(count)]}
        size = len(json.dumps(request).encode())
        milliseconds = measure(lambda value: inspect_structure(value, HeuristicTokenCounter()), request)
        measurements.append({'operation': 'structure_unique_documents', 'units': count, 'synthetic_json_bytes': size, 'median_ms': milliseconds})
        request = {'messages': [{'role': 'user', 'content': 'Draft the current report.'}] + [
            {'role': 'assistant', 'content': f'Entity{i} is Value{i}.'} for i in range(count)] + [
            {'role': 'user', 'content': 'What about it?'}]}
        size = len(json.dumps(request).encode())
        milliseconds = measure(build_context_plan, request)
        measurements.append({'operation': 'context_unique_claims', 'units': count, 'synthetic_json_bytes': size, 'median_ms': milliseconds})
    print(json.dumps({'runs_per_measurement': 3, 'measurements': measurements}, indent=2))


if __name__ == '__main__': main()
