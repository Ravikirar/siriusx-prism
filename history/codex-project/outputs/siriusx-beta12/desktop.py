"""Owner-local provider selector; content and credentials remain in memory."""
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
from siriusx_beta10.service import InceptionOwnerService
from siriusx_beta11.service import GeminiOwnerService
from siriusx_optimizer.plugins import PluginSpec


def bundle_root():
    frozen = getattr(sys, '_MEIPASS', None)
    if frozen is not None:
        return Path(frozen)
    source = Path(__file__).resolve().parent
    if (source / 'STAGING_BUDGET_LEDGER.json').is_file():
        return source
    return source.parent / 'releases/v0.1.0-beta.12/bundle-data'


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


class NoWorker:
    def ready(self):
        return False

    def close(self):
        pass


def select_service(provider_name, directory, owner_id, key, *, provider=None, supervisor=None):
    """Never try a key across providers; route choice is explicit and closed."""
    if provider_name == 'GEMINI':
        return GeminiOwnerService(directory, client_ids=(owner_id,),
            provider_key=key, provider=provider, supervisor=supervisor or OwnerSupervisor())
    if provider_name == 'INCEPTION':
        return InceptionOwnerService(directory, client_ids=(owner_id,),
            provider_key=key, provider=provider, supervisor=supervisor or NoWorker())
    raise ValueError('PROVIDER_NOT_SUPPORTED')


async def _send(directory, owner_id, provider_name, key, prompt, evidence, copies):
    supervisor = OwnerSupervisor() if provider_name == 'GEMINI' else NoWorker()
    ready = await asyncio.to_thread(_warm, supervisor) if provider_name == 'GEMINI' else False
    service = select_service(provider_name, directory, owner_id, key, supervisor=supervisor)
    try:
        flags = service.controls.read()
        if flags['shutdown'] or not flags['privacy_allowed'] or not flags['route_allowed']:
            raise RuntimeError('SAFETY_GATE_BLOCKED')
        service.controls.set(live_approved=True)
        request_id = str(uuid4())

        async def connected():
            return False

        original = {'model': 'gemini-3.8-flash' if provider_name == 'GEMINI' else 'mercury-2.5',
            'messages': [{'role': 'user', 'content': prompt}],
            'max_completion_tokens': 128 if provider_name == 'GEMINI' else 512,
            'stream': False}
        if provider_name == 'INCEPTION':
            original['temperature'] = 0.5
        if evidence:
            if provider_name != 'GEMINI':
                raise ValueError('EVIDENCE_NOT_SUPPORTED')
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
    root.title('SiriusX Prism 0.1.0-beta.12 — Owner')
    root.geometry('850x790')
    root.minsize(700, 650)
    key = tk.StringVar()
    selected_provider = tk.StringVar(value='INCEPTION')
    copies = tk.IntVar(value=1)
    status = tk.StringVar(value=('Ready. Provider key and request stay in memory only.'
        if owner_active else 'Owner identity is revoked. Activate locally before sending.'))
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill='both', expand=True)
    ttk.Label(frame, text='SiriusX Prism', font=('Segoe UI', 19, 'bold')).pack(anchor='w')
    ttk.Label(frame, text='Owner-only local app · free beta billing disabled').pack(anchor='w')
    ttk.Label(frame, text='Provider and model').pack(anchor='w', pady=(12, 0))
    provider_select = ttk.Combobox(frame, textvariable=selected_provider,
        values=('INCEPTION', 'GEMINI'), state='readonly')
    provider_select.pack(fill='x')
    route_label = tk.StringVar(value='Inception / mercury-2.5 · NO_OP; economics unverified')
    ttk.Label(frame, textvariable=route_label).pack(anchor='w')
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
    example_button = ttk.Button(frame, text='Load Gemini economic test example',
        command=lambda: load_example())
    example_button.pack(anchor='w', pady=7)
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

    def route_changed(_event=None):
        # A key is never silently carried to another destination.
        key.set('')
        evidence.delete('1.0', 'end')
        copies.set(1)
        if selected_provider.get() == 'GEMINI':
            route_label.set('Gemini / gemini-3.8-flash · measured economic eligibility')
            example_button.configure(state='normal')
        else:
            route_label.set('Inception / mercury-2.5 · NO_OP; economics unverified')
            example_button.configure(state='disabled')
        status.set('Route changed. Enter only the key for the selected provider.')

    provider_select.bind('<<ComboboxSelected>>', route_changed)
    example_button.configure(state='disabled')

    def load_example():
        if selected_provider.get() != 'GEMINI':
            return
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
            status.set('Completed through ' + row['provider'] + '. Strategy: '
                + item['strategy'] + '. No automatic retry.')
            show(answer, item['text'])
            show(metadata, 'Strategy: {}   Reason: {}   Quality: {}   Worker ready: {}\n'
                'Original: {}   Forwarded: {}   Removed: {} tokens\n'
                'Cache: {}   Optimization: {:.1f} ms   Provider: {:.1f} ms\n'
                'Input cost estimate: {}   Gross input saving: ${}\n'
                'Execution cost: ${}   Modeled net saving: ${}\n'
                'Shared lifetime reserved: ${}\n'
                'Gemini cost uses configured paid rates; Inception cost is unverified.'.format(
                item['strategy'], row['reason_code'], row['quality'], item['worker_ready'],
                row['original_tokens'], row['forwarded_tokens'], removed,
                row['cache_state'], row['optimization_ms'], row['provider_ms'],
                ('$' + row['provider_cost_usd'] if row['provider_cost_usd'] is not None
                 else 'unverified'), row['gross_saving_usd'],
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
        provider_name = selected_provider.get()
        question = prompt.get('1.0', 'end-1c')
        document = evidence.get('1.0', 'end-1c')
        try:
            repeated = copies.get()
        except (ValueError, tk.TclError):
            repeated = 0
        if not 20 <= len(provider_key) <= 256 or any(char.isspace() for char in provider_key):
            messagebox.showerror('Credential required', 'Enter the selected provider’s API key.')
            return
        if provider_name not in {'GEMINI', 'INCEPTION'} or (provider_name == 'INCEPTION' and document):
            messagebox.showerror('Request invalid', 'Repeated evidence is supported only on the Gemini route.')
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
                data = asyncio.run(_send(directory, owner_id, provider_name, provider_key,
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

    class InceptionFixtureProvider:
        def __init__(self):
            self.calls = 0

        async def close(self):
            pass

        async def generate(self, body, _key):
            self.calls += 1
            assert body['model'] == 'mercury-2.5'
            assert body['messages'][0]['content'] == 'INCEPTION_OFFLINE_INPUT'
            return ('Inception offline answer', {'prompt_tokens': 8,
                'completion_tokens': 3, 'total_tokens': 11}, 'mercury-2.5', 1.0)

    async def exercise():
        with tempfile.TemporaryDirectory(prefix='siriusx-economics-smoke-',
                                         ignore_cleanup_errors=True) as folder:
            try:
                select_service('UNSUPPORTED', Path(folder), owner, 'OFFLINE_FIXTURE')
            except ValueError:
                pass
            else:
                raise AssertionError('UNSUPPORTED_PROVIDER_ACCEPTED')
            supervisor = OwnerSupervisor()
            assert await asyncio.to_thread(_warm, supervisor)
            service = select_service('GEMINI', Path(folder), owner, 'OFFLINE_FIXTURE',
                provider=FixtureProvider(), supervisor=supervisor)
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
            inception_provider = InceptionFixtureProvider()
            inception = select_service('INCEPTION', Path(folder), owner,
                'OFFLINE_FIXTURE', provider=inception_provider)
            inception.controls.set(live_approved=True)
            try:
                result = await inception.run_owner(str(uuid4()), owner,
                    {'model': 'mercury-2.5', 'messages': [
                        {'role': 'user', 'content': 'INCEPTION_OFFLINE_INPUT'}],
                     'max_completion_tokens': 128}, False, connected)
                assert result[3] == 'NO_OP'
                assert inception_provider.calls == 1
                row = inception.journal.records()[-1]
                assert row['provider'] == 'INCEPTION'
                assert row['provider_cost_usd'] is None
            finally:
                await inception.close()
            for path in Path(folder).glob('*.jsonl'):
                data = path.read_text(encoding='utf-8')
                assert 'OFFLINE_FIXTURE' not in data
                assert 'INCEPTION_OFFLINE_INPUT' not in data
                assert 'Inception offline answer' not in data
            gc.collect()

    asyncio.run(exercise())
    print('SIRIUSX_MULTIPROVIDER_EXE_SELF_TEST_PASS', flush=True)


if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    if '--self-test' in sys.argv:
        self_test()
    elif '--version' in sys.argv:
        print('SiriusX Prism 0.1.0-beta.12')
    else:
        main()

