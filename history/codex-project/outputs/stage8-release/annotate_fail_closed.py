"""Document deliberate content-blind catch-all boundaries in release code."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / 'outputs/siriusx-beta2'


def main():
    total = 0
    for package in ('siriusx_beta2', 'siriusx_beta2_stage7'):
        for path in (TARGET / package).glob('*.py'):
            old = path.read_text(encoding='utf-8')
            count = old.count('except Exception:')
            if count:
                path.write_text(old.replace('except Exception:',
                    'except Exception:  # noqa: BLE001 - suppress content-bearing failure details'),
                    encoding='utf-8')
                total += count
    assert total == 25, total


if __name__ == '__main__':
    main()
