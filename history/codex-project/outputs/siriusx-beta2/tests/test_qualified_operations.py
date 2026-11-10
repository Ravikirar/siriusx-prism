"""Local operator controls must stay explicit and reversible."""
import sys

from siriusx_beta2.cli import main
from siriusx_beta2.controls import Controls


def test_qualified_serve_refuses_missing_retained_state_and_parent_pin(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, 'argv', ['siriusx-prism-beta2', 'serve-qualified',
                                      '--state', str(tmp_path)])
    monkeypatch.delenv('SIRIUSX_PARENT_LEDGER_PATH', raising=False)
    assert main() == 1
    assert not (tmp_path / 'controls.json').exists()
    assert not (tmp_path / 'spend.sqlite3').exists()


def test_manual_resume_live_approval_enable_and_rollback(monkeypatch, tmp_path):
    controls = Controls(tmp_path / 'controls.json')
    controls.set(shutdown=True, optimization_enabled=False, live_approved=False)
    def operator(command):
        monkeypatch.setattr(sys, 'argv', ['siriusx-prism-beta2', command,
                                          '--state', str(tmp_path)])
        return main()
    assert operator('resume-local') == 0
    assert controls.read() == {'optimization_enabled': False, 'live_approved': False,
                               'shutdown': False, 'privacy_allowed': True,
                               'route_allowed': True}
    assert operator('enable-qualified') == 1
    assert operator('approve-live') == 0
    assert operator('enable-qualified') == 0
    assert controls.read()['optimization_enabled'] is True
    assert operator('rollback') == 0
    assert controls.read()['optimization_enabled'] is False
    assert operator('shutdown') == 0
    assert controls.read()['shutdown'] is True
