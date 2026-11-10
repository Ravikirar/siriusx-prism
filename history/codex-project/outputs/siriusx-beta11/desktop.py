"""Owner-local Gemini economic test; content and credential remain in memory."""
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
from siriusx_beta3.service import OwnerSupervisor
from siriusx_beta9.owner_activation import reactivate_local_owner
from siriusx_beta11.service import GeminiOwnerService
from siriusx_optimizer.plugins import PluginSpec


def bundle_root():
    frozen = getattr(sys, '_MEIPASS', None)
    if frozen is not None:
        return Path(frozen)
    source = Path(__file__).resolve().parent
    if (source / 'STAGING_BUDGET_LEDGER.json').is_file():
        return source
    return source.parent / 'releases/v0.1.0-beta.11/bundle-data'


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


def example():
    """New illustrative document, distinct from prior SYN beta fixtures."""
    unit = ('Invoice date 2026-09-27. Preserve 50, not 500. Never exclude नमस्ते. '
            + 'alpha ' * 70)
    return unit


def _warm(supervisor):
    try:
        supervisor.startup(warm_workers=1, timeout_seconds=15)
        # Verify this exact fixed callback can run before dispatch. It is
        # supervised and never has network access or arbitrary imports.
        probe = supervisor.call(PluginSpec(module='siriusx_beta3.worker',
            function='transform'), {'documents': []}, timeout_ms=500)
        if not probe.success:
            return False
        supervisor.startup(warm_workers=1, timeout_seconds=15)
        return supervisor.ready()
    except Exception:  # noqa: BLE001 - no optimization if capacity is unknown
        return False


async def _send(directory, owner_id, key, prompt, evidence, copies):
    supervisor = OwnerSupervisor()
    ready = await asyncio.to_thread(_warm, supervisor)
    service = GeminiOwnerService(directory, client_ids=(owner_id,),
        provider_key=key, supervisor=supervisor)
    try:
        flags = service.controls.read()
        if flags['shutdown'] or not flags['privacy_allowed'] or not flags['route_allowed']:
            raise RuntimeError('SAFETY_GATE_BLOCKED')
        service.controls.set(live_approved=True)
        request_id = str(uuid4())

        async def connected():
            return False

        original = {'model': 'gemini-3.8-flash',
            'messages': [{'role': 'user', 'content': prompt}],
            'max_completion_tokens': 128, 'stream': False}
        if evidence:
            original['retrieved_documents'] = [
                {'source': 'owner_example', 'content': evidence} for _ in range(copies)]
        text, usage, model, strategy = await service.run_owner(
            request_id, owner_id, original, False, connected)
        rows = [item for item in service.journal.records()
                if item['request_id'] == request_id]
        if len(rows) != 1:
            raise RuntimeError('METADATA_MISSING')
        return {'text': text, 'usage': usage, 'model': model,
            'strategy': strategy, 'metadata': rows[0],
            'spend': service.ledger.snapshot(), 'worker_ready': ready}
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
    root.title('SiriusX Prism 0.1.0-beta.11 — Economic test')
    root.geometry('850x790')
    root.minsize(700, 650)
    key = tk.StringVar()
    copies = tk.IntVar(value=1)
    status = tk.StringVar(value=('Ready. Gemini key and request stay in memory only.'
        if owner_active else 'Owner identity is revoked. Activate locally before sending.'))
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='SiriusX Prism — Economic test', font=('Segoe UI', 19, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='Gemini 3.8 Flash · owner-only local test · paid-rate model, not an invoice').pack(anchor='w')
    ttk.Label(frame, text='Provider API key (memory only)').pack(anchor='w', pady=(12, 0))
    ttk.Entry(frame, textvariable=key, show='*').pack(fill='x')
    ttk.Label(frame, text='Your request').pack(anchor='w', pady=(12, 0))
    prompt = tk.Text(frame, height=3, wrap='word')
    prompt.pack(fill='x')
    ttk.Label(frame, text='Evidence block to repeat exactly (optional)').pack(anchor='w', pady=(10, 0))
    evidence = tk.Text(frame, height=4, wrap='word')
    evidence.pack(fill='x')
    ttk.Label(frame, text='Exact copies of evidence').pack(anchor='w')
    ttk.Spinbox(frame, from_=1, to=32, textvariable=copies, width=6).pack(anchor='w')
    ttk.Button(frame, text='Load economic test example', command=lambda: load_example()).pack(anchor='w', pady=7)
    activate = ttk.Button(frame, text='Activate owner (rotate local verifier)')
    activate.pack(anchor='w')
    send = ttk.Button(frame, text='Send one request')
    send.pack(anchor='w', pady=9)
    ttk.Label(frame, textvariable=status, wraplength=780).pack(anchor='w')
    ttk.Label(frame, text='Response (displayed only, never saved)').pack(anchor='w', pady=(10, 0))
    answer = tk.Text(frame, height=7, wrap='word', state='disabled')
    answer.pack(fill='both', expand=True)
    ttk.Label(frame, text='Metadata').pack(anchor='w', pady=(10, 0))
    metadata = tk.Text(frame, height=8, wrap='word', state='disabled')
    metadata.pack(fill='x')
    results = queue.Queue()

    def load_example():
        prompt.delete('1.0', 'end')
        prompt.insert('1.0', 'Summarize the retrieved evidence. Preserve the invoice date, '
            'the number 50, the negation, and the Hindi text.')
        evidence.delete('1.0', 'end')
        evidence.insert('1.0', example())
        copies.set(24)
        status.set('Example loaded in memory. Sending will run exact Gemini countTokens gates first.')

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
            removed = row['original_tokens'] - row['forwarded_tokens']
            status.set('Completed. Strategy: ' + item['strategy'] + '. No automatic retry.')
            show(answer, item['text'])
            show(metadata, 'Strategy: {}   Reason: {}   Quality: {}   Worker ready: {}\n'
                'Original: {}   Forwarded: {}   Removed: {} tokens\n'
                'Cache: {}   Optimization: {:.1f} ms   Provider: {:.1f} ms\n'
                'Input cost estimate: ${}   Gross input saving: ${}\n'
                'Execution cost: ${}   Modeled net saving: ${}\n'
                'Shared lifetime reserved: ${}\n'
                'Cost uses configured standard paid rates, not actual provider billing.'.format(
                item['strategy'], row['reason_code'], row['quality'], item['worker_ready'],
                row['original_tokens'], row['forwarded_tokens'], removed,
                row['cache_state'], row['optimization_ms'], row['provider_ms'],
                row['provider_cost_usd'], row['gross_saving_usd'],
                row['execution_cost_usd'], row['modelled_net_saving_usd'],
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
        question = prompt.get('1.0', 'end-1c')
        document = evidence.get('1.0', 'end-1c')
        try:
            repeated = copies.get()
        except (ValueError, tk.TclError):
            repeated = 0
        if not 20 <= len(provider_key) <= 256 or any(char.isspace() for char in provider_key):
            messagebox.showerror('Credential required', 'Enter a valid Gemini API key.')
            return
        if (not question.strip() or not 1 <= repeated <= 32 or
                len(question.encode('utf-8')) > 8000 or
                len(document.encode('utf-8')) * repeated > 48000):
            messagebox.showerror('Request invalid', 'Check the request, evidence, and copy count.')
            return
        send.configure(state='disabled')
        status.set('Checking exact token counts and safety gates, then sending once if allowed.')

        def run():
            try:
                data = asyncio.run(_send(directory, owner_id, provider_key,
                    question, document, repeated))
                results.put({'ok': True, 'data': data})
            except BetaError as error:
                results.put({'ok': False, 'error': 'Request blocked or provider unavailable: '
                    + error.code.value + '. No retry was sent.'})
            except Exception:  # noqa: BLE001 - never reveal content or key
                results.put({'ok': False, 'error': 'Request could not be completed. '
                    'Check local safety state and provider availability. No retry was sent.'})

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
        except Exception:  # noqa: BLE001 - fixed UI message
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
    """Exercise the frozen executable's actual process-isolated worker."""
    os.environ['SIRIUSX_PARENT_LEDGER_PATH'] = str(parent_ledger_path())
    owner = str(uuid4())

    class FixtureProvider:
        async def close(self):
            pass

        async def count(self, body, _key):
            return max(1, len(json.dumps(body, ensure_ascii=False).encode()) // 4)

        async def generate(self, body, key, _stream):
            count = await self.count(body, key)
            return ('Offline answer', {'promptTokenCount': count,
                'cachedContentTokenCount': None, 'candidatesTokenCount': 2,
                'thoughtsTokenCount': None, 'totalTokenCount': count + 2},
                'gemini-3.8-flash', None, 1.0)

    async def exercise():
        with tempfile.TemporaryDirectory(prefix='siriusx-economics-smoke-',
                                         ignore_cleanup_errors=True) as folder:
            supervisor = OwnerSupervisor()
            assert await asyncio.to_thread(_warm, supervisor)
            service = GeminiOwnerService(Path(folder), client_ids=(owner,),
                provider=FixtureProvider(), provider_key='OFFLINE_FIXTURE',
                supervisor=supervisor)
            service.auth.enroll(owner, 'T' * 48, ['SYN-02'])
            service.controls.set(live_approved=True)

            async def connected():
                return False

            body = {'model': 'gemini-3.8-flash',
                'messages': [{'role': 'user', 'content': 'Summarize evidence.'}],
                'retrieved_documents': [{'source': 'owner_example', 'content': example()}
                    for _ in range(24)], 'max_completion_tokens': 128}
            try:
                result = await service.run_owner(str(uuid4()), owner, body, False, connected)
                assert result[3] == 'DEDUPLICATE'
                row = service.journal.records()[-1]
                assert row['original_tokens'] - row['forwarded_tokens'] >= 2000
                assert row['quality'] == 'PASS'
                assert float(row['modelled_net_saving_usd']) > 0
                for path in Path(folder).glob('*.jsonl'):
                    data = path.read_text(encoding='utf-8')
                    assert 'OFFLINE_FIXTURE' not in data
                    assert 'Invoice date' not in data
                    assert 'Offline answer' not in data
            finally:
                await service.close()
            del service
            gc.collect()

    asyncio.run(exercise())
    print('SIRIUSX_ECONOMICS_EXE_SELF_TEST_PASS', flush=True)


if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    if '--self-test' in sys.argv:
        self_test()
    elif '--version' in sys.argv:
        print('SiriusX Prism 0.1.0-beta.11')
    else:
        main()

