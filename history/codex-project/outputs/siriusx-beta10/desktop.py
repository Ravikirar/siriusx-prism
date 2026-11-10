"""Owner-only desktop UI. Provider credential and content stay in process memory."""
import asyncio
import gc
import json
import os
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from uuid import uuid4

from siriusx_beta2.errors import BetaError
from siriusx_beta9.owner_activation import reactivate_local_owner
from siriusx_beta10.service import InceptionOwnerService


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def bundle_root():
    frozen = getattr(sys, '_MEIPASS', None)
    if frozen is not None:
        return Path(frozen)
    source = Path(__file__).resolve().parent
    if (source / 'STAGING_BUDGET_LEDGER.json').is_file():
        return source
    return source.parent / 'releases/v0.1.0-beta.10/bundle-data'


def state_directory():
    root = bundle_root()
    locator = root / 'owner-state-locator.json'
    if locator.exists():
        try:
            current = Path(json.loads(locator.read_text(encoding='utf-8'))['path'])
            if current.is_dir() and (current / 'spend.sqlite3').is_file():
                return current
        except (ValueError, KeyError, OSError, TypeError):
            pass
    home = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'SiriusXPrism'
    target = home / 'state'
    if not target.exists():
        seed = root / 'seed-state'
        if not (seed / 'spend.sqlite3').is_file():
            raise RuntimeError('STATE_SEED_MISSING')
        home.mkdir(parents=True, exist_ok=True)
        shutil.copytree(seed, target)
    return target


def parent_ledger_path():
    path = bundle_root() / 'STAGING_BUDGET_LEDGER.json'
    if not path.is_file():
        raise RuntimeError('PARENT_LEDGER_MISSING')
    return path


async def _send(directory, owner_id, key, prompt):
    service = InceptionOwnerService(directory, client_ids=(owner_id,),
        provider_key=key, supervisor=NoWorker())
    try:
        flags = service.controls.read()
        if flags['shutdown'] or not flags['privacy_allowed'] or not flags['route_allowed']:
            raise RuntimeError('SAFETY_GATE_BLOCKED')
        service.controls.set(live_approved=True)
        request_id = str(uuid4())

        async def connected():
            return False

        original = {'model': 'mercury-2.5',
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': 0.5, 'max_completion_tokens': 512, 'stream': False}
        text, usage, model, strategy = await service.run_owner(
            request_id, owner_id, original, False, connected)
        rows = [item for item in service.journal.records()
                if item['request_id'] == request_id]
        if len(rows) != 1:
            raise RuntimeError('METADATA_MISSING')
        return {'text': text, 'usage': usage, 'model': model,
            'strategy': strategy, 'metadata': rows[0],
            'spend': service.ledger.snapshot()}
    finally:
        service.controls.set(live_approved=False)
        await service.close()


def main():
    directory = state_directory()
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(parent_ledger_path())
    from siriusx_beta2.controls import AuthStore
    entries = AuthStore(directory / 'auth-verifiers.json')._read()
    owners = list(entries)
    if not owners:
        raise RuntimeError('OWNER_IDENTITY_MISSING')
    active_owners = [item for item, data in entries.items() if not data['revoked']]
    owner_id = active_owners[0] if active_owners else owners[0]
    owner_active = bool(active_owners)

    root = tk.Tk()
    root.title('SiriusX Prism 0.1.0-beta.10 — Owner')
    root.geometry('800x650')
    root.minsize(650, 520)
    key = tk.StringVar()
    status = tk.StringVar(value=('Ready. Credential and request text stay in memory only.'
        if owner_active else 'Owner identity is revoked. Activate it locally before sending.'))
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='SiriusX Prism', font=('Segoe UI', 20, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='Owner-only local app · Inception / mercury-2.5 · free beta billing disabled').pack(anchor='w')
    ttk.Label(frame, text='Provider API key (memory only)').pack(anchor='w', pady=(14, 0))
    ttk.Entry(frame, textvariable=key, show='*').pack(fill='x')
    ttk.Label(frame, text='Your request').pack(anchor='w', pady=(14, 0))
    prompt = tk.Text(frame, height=5, wrap='word')
    prompt.pack(fill='x')
    activate = ttk.Button(frame, text='Activate owner (rotate local verifier)')
    activate.pack(anchor='w', pady=(10, 0))
    send = ttk.Button(frame, text='Send one request')
    send.pack(anchor='w', pady=12)
    ttk.Label(frame, textvariable=status, wraplength=730).pack(anchor='w')
    ttk.Label(frame, text='Response (displayed only, never saved)').pack(anchor='w', pady=(14, 0))
    answer = tk.Text(frame, height=10, wrap='word', state='disabled')
    answer.pack(fill='both', expand=True)
    ttk.Label(frame, text='Metadata').pack(anchor='w', pady=(12, 0))
    metadata = tk.Text(frame, height=5, wrap='word', state='disabled')
    metadata.pack(fill='x')
    results = queue.Queue()

    def show(widget, value):
        widget.configure(state='normal')
        widget.delete('1.0', 'end')
        widget.insert('1.0', value)
        widget.configure(state='disabled')

    def poll():
        try:
            result = results.get_nowait()
        except queue.Empty:
            root.after(100, poll)
            return
        send.configure(state='normal')
        if result['ok']:
            item = result['data']
            row = item['metadata']
            status.set('Completed. Privacy and route controls passed; no optimization was forced.')
            show(answer, item['text'])
            show(metadata, 'Strategy: {}   Reason: {}   Input tokens: {}   Output tokens: {}\n'
                'Cache: {}   Provider latency: {:.1f} ms   Cost: unverified\n'
                'Shared lifetime reservation: ${}'.format(
                item['strategy'], row['reason_code'], row['original_tokens'],
                row['output_tokens'], row['cache_state'], row['provider_ms'],
                item['spend']['lifetime_reserved_usd']))
        else:
            status.set(result['error'])
            show(answer, '')
        root.after(100, poll)

    def submit():
        if not owner_active:
            messagebox.showerror('Owner inactive', 'Activate the local owner first.')
            return
        provider_key = key.get().strip()
        content = prompt.get('1.0', 'end-1c')
        if not 20 <= len(provider_key) <= 256 or any(char.isspace() for char in provider_key):
            messagebox.showerror('Credential required', 'Enter a valid provider API key.')
            return
        if not content.strip() or len(content.encode('utf-8')) > 60000:
            messagebox.showerror('Request invalid', 'Enter a request under 60 KB.')
            return
        send.configure(state='disabled')
        status.set('Sending one request. No automatic retries.')

        def run():
            try:
                data = asyncio.run(_send(directory, owner_id, provider_key, content))
                results.put({'ok': True, 'data': data})
            except BetaError as error:
                results.put({'ok': False, 'error': 'Request blocked or provider unavailable: '
                    + error.code.value + '. No retry was sent.'})
            except Exception:  # noqa: BLE001 - fixed UI error never exposes content or key
                results.put({'ok': False, 'error': 'Request could not be completed. '
                    'Check the local state and provider status. No retry was sent.'})

        threading.Thread(target=run, daemon=True).start()

    send.configure(command=submit)
    if not owner_active:
        send.configure(state='disabled')
    else:
        activate.configure(state='disabled')

    def activate_owner():
        nonlocal owner_active
        try:
            reactivate_local_owner(directory, owner_id)
        except Exception:  # noqa: BLE001 - fixed UI error, no secret or verifier details
            status.set('Owner activation blocked by local safety state.')
            return
        owner_active = True
        activate.configure(state='disabled')
        send.configure(state='normal')
        status.set('Owner active. Existing spend history is retained.')

    activate.configure(command=activate_owner)
    root.after(100, poll)

    def close():
        key.set('')
        try:
            from siriusx_beta2.controls import Controls
            Controls(directory / 'controls.json').set(live_approved=False)
        finally:
            root.destroy()

    root.protocol('WM_DELETE_WINDOW', close)
    root.mainloop()


def self_test():
    """Packaged, offline gateway smoke using a synthetic local provider."""
    from fastapi.testclient import TestClient
    from siriusx_beta10.app import create_app
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(parent_ledger_path())
    owner, token = str(uuid4()), 'T' * 48

    class FixtureProvider:
        calls = 0

        async def close(self):
            pass

        async def generate(self, body, _key):
            self.calls += 1
            assert body['messages'][0]['content'] == 'OFFLINE_SECRET_48372'
            return 'Synthetic answer', {'prompt_tokens': 9,
                'completion_tokens': 3, 'total_tokens': 12}, 'mercury-2.5', 1.0

    with tempfile.TemporaryDirectory(prefix='siriusx-exe-smoke-', ignore_cleanup_errors=True) as folder:
        state = Path(folder)
        provider = FixtureProvider()
        service = InceptionOwnerService(state, client_ids=(owner,),
            provider=provider, provider_key='offline-fixture', supervisor=NoWorker())
        service.auth.enroll(owner, token, ['SYN-02'])
        service.controls.set(live_approved=True)
        headers = {'Authorization': f'Bearer {owner}.{token}'}
        body = {'model': 'mercury-2.5', 'messages': [{'role': 'user',
            'content': 'OFFLINE_SECRET_48372'}]}
        with TestClient(create_app(service)) as app:
            assert app.get('/health/ready').json()['version'] == '0.1.0-beta.10'
            result = app.post('/v1/chat/completions', json=body, headers=headers)
            assert result.status_code == 200
            assert result.json()['strategy'] == 'NO_OP'
            # The shipped app must allow a second $0.02 owner reservation on
            # the same day; Beta.9 rejected it under its $0.03 tenant cap.
            again = app.post('/v1/chat/completions', json=body, headers=headers)
            assert again.status_code == 200
            assert again.json()['strategy'] == 'NO_OP'
            service.controls.set(privacy_allowed=False)
            blocked = app.post('/v1/chat/completions', json=body, headers=headers)
            assert blocked.status_code == 403
        service.controls.set(privacy_allowed=True)
        service.auth.revoke(owner)
        reactivate_local_owner(state, owner)
        assert not service.auth._read()[owner]['revoked']
        try:
            service.auth.authenticate(f'Bearer {owner}.{token}')
        except BetaError:
            pass
        else:
            raise AssertionError('OLD_OWNER_TOKEN_REUSED')
        assert provider.calls == 2
        for path in state.glob('*.jsonl'):
            content = path.read_text(encoding='utf-8')
            assert 'OFFLINE_SECRET_48372' not in content
            assert 'offline-fixture' not in content
        del app, service
        gc.collect()
    print('SIRIUSX_PRISM_EXE_SELF_TEST_PASS', flush=True)


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        self_test()
    elif '--version' in sys.argv:
        print('SiriusX Prism 0.1.0-beta.10')
    else:
        main()
