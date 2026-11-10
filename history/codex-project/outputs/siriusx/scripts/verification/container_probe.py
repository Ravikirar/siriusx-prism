"""Local Docker release verification; never pushes, publishes or deploys remotely."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[2]
VERIFY = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / "dist/RELEASE_MANIFEST.json").read_text())
TAG = MANIFEST.get("image_tag", "siriusx-optimizer:" + MANIFEST["version"])
SECRET = "CONTAINER_TEST_ONLY_秘密_गुप्त_🔐"
AUTH = "Bearer CONTAINER_TEST_ONLY_KEY"
RESULTS = {"cycles": [], "signals": {}, "resources": {}, "artifact_runs": []}


def docker(*args, check=True, env=None):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check, timeout=180, env=env)


def request(origin, path, body=None):
    headers = {"authorization": AUTH, "content-type": "application/json"}
    try:
        with urlopen(Request(origin + path, data=body, headers=headers), timeout=10) as response:
            return response.status, response.read()
    except HTTPError as error:
        return error.code, error.read()


def state(cid):
    return json.loads(docker("inspect", cid).stdout)[0]


def descendants(pid):
    found = set()
    pending = [pid]
    while pending:
        current = pending.pop()
        if current in found or not Path(f"/proc/{current}").exists():
            continue
        found.add(current)
        for path in Path(f"/proc/{current}/task").glob("*/children"):
            try:
                pending.extend(int(v) for v in path.read_text().split())
            except FileNotFoundError:
                pass
    return found


class ContainerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        RESULTS["image_tag"] = TAG
        RESULTS["image_digest"] = json.loads(docker("image", "inspect", TAG).stdout)[0]["Id"]
        cls.temporary = tempfile.TemporaryDirectory(prefix="siriusx-rc-container-")
        cls.registry = Path(cls.temporary.name) / "registry.json"
        registry = json.loads((ROOT / "config/example-registry.json").read_text())
        registry["providers"][0]["route"] |= {"endpoint": "http://127.0.0.1:9099/v1/chat/completions", "allow_local_http": True}
        cls.registry.write_text(json.dumps(registry))
        cls.containers = set()

    @classmethod
    def tearDownClass(cls):
        for cid in cls.containers:
            docker("rm", "-f", cid, check=False)
        cls.temporary.cleanup()

    def launch(self, *, memory="512m", cpus="1", init=True, command=None, environment=None):
        args = ["run", "-d", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=96",
            "--memory=" + memory, "--cpus=" + cpus, "--tmpfs", "/tmp:rw,nosuid,noexec,size=16777216,uid=10001,gid=10001",
            "--mount", f"type=bind,src={self.registry},dst=/etc/siriusx/registry.json,readonly",
            "--mount", f"type=bind,src={VERIFY},dst=/verification,readonly", "-p", "127.0.0.1::8080",
            "-e", "SIRIUSX_REGISTRY_PATH=/etc/siriusx/registry.json", "-e", "SIRIUSX_PRIVACY_STATUS=ALLOWED",
            "-e", 'SIRIUSX_ALLOWED_ROUTES=[["TEST","MODEL"]]', "-e", "PYTHONPATH=/verification"]
        if init:
            args.append("--init")
        if command:
            args += ["--entrypoint", "python"]
        for name in environment or {}:
            args += ["-e", name]  # Secret values are passed in memory, never argv.
        cid = docker(*(args + [TAG] + (command or [])), env=os.environ | (environment or {})).stdout.strip()
        self.containers.add(cid)
        ports = docker("port", cid, "8080/tcp", check=False).stdout.strip().splitlines()
        mapped = ports[0] if ports else "127.0.0.1:1"
        return cid, "http://" + mapped

    def wait_ready(self, cid, origin, timeout=25):
        started = time.monotonic()
        while time.monotonic() - started < timeout:
            if not state(cid)["State"]["Running"]:
                break
            try:
                if request(origin, "/health/ready")[0] == 200:
                    return round((time.monotonic() - started) * 1000, 2)
            except (URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(0.05)
        raise AssertionError("CONTAINER_NOT_READY")

    def stop_clean(self, cid, signal="SIGTERM"):
        pid = state(cid)["State"]["Pid"]
        owned = descendants(pid)
        namespace = os.readlink(f"/proc/{pid}/ns/pid")
        for entry in Path("/proc").iterdir():
            if entry.name.isdigit():
                try:
                    if os.readlink(entry / "ns/pid") == namespace:
                        owned.add(int(entry.name))
                except (FileNotFoundError, PermissionError):
                    pass
        self.assertGreater(len(owned), 1)
        started = time.monotonic()
        docker("stop", "--signal", signal, "--time", "35", cid)
        elapsed = round((time.monotonic() - started) * 1000, 2)
        self.assertFalse(state(cid)["State"]["Running"])
        deadline = time.monotonic() + 3
        while any(Path(f"/proc/{v}").exists() for v in owned) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(all(not Path(f"/proc/{v}").exists() for v in owned), "HOST_CHILD_REMAINED")
        logs = docker("logs", cid).stdout + docker("logs", cid).stderr
        self.assertNotIn(SECRET, logs)
        self.assertNotIn(AUTH, logs)
        docker("rm", cid)
        self.containers.remove(cid)
        return {"signal": signal, "shutdown_ms": elapsed, "host_processes_reaped": len(owned)}

    def artifact(self, memory, cpus):
        args = ["run", "--rm", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--pids-limit=96",
            "--memory=" + memory, "--cpus=" + cpus, "--tmpfs", "/tmp:rw,nosuid,noexec,size=16777216,uid=10001,gid=10001",
            "--mount", f"type=bind,src={VERIFY},dst=/verification,readonly", "--workdir", "/verification",
            "-e", "PYTHONPATH=/verification", "-e", "SIRIUSX_ARTIFACT_CONTAINER=true", "--entrypoint", "python", TAG, "/verification/artifact_runner.py"]
        result = docker(*args, check=False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["failed"], 0)
        RESULTS["artifact_runs"].append(report | {"memory": memory, "cpus": cpus})

    def test_01_installed_artifact_inside_final_nonroot_image(self):
        self.artifact("512m", "1")

    def test_02_real_http_mock_provider_dashboard_streaming_and_tools(self):
        cid, origin = self.launch()
        try:
            ready_ms = self.wait_ready(cid, origin)
            docker("exec", "-d", cid, "python", "/verification/mock_provider.py")
            time.sleep(0.2)
            self.assertEqual(request(origin, "/health/live")[0], 200)
            self.assertEqual(json.loads(request(origin, "/version")[1])["version"], MANIFEST["version"])
            self.assertIn(MANIFEST["version"].encode(), request(origin, "/")[1])
            self.assertEqual(json.loads(request(origin, "/api/metadata")[1])["source"], "MOCK_TEST_DATA")
            payload = {"model": "MODEL", "messages": [{"role": "user", "content": SECRET}]}
            self.assertEqual(request(origin, "/v1/chat/completions", json.dumps(payload).encode())[0], 200)
            stream = request(origin, "/v1/chat/completions", json.dumps(payload | {"stream": True}).encode())[1]
            self.assertEqual(stream, 'data: {"delta":"नमस्ते 🌍"}\n\ndata: [DONE]\n\n'.encode())
            payload["messages"] = [{"role": "assistant", "content": None, "tool_calls": [{"id": "A", "type": "function",
                "function": {"name": "lookup", "arguments": "{}"}}]}, {"role": "tool", "tool_call_id": "A", "content": "Test evidence"}]
            self.assertEqual(json.loads(request(origin, "/v1/chat/completions", json.dumps(payload).encode())[1])["message_count"], 2)
            RESULTS["production_ready_ms"] = ready_ms
        finally:
            RESULTS["production_shutdown"] = self.stop_clean(cid)

    def test_03_twenty_cycles_release_ports_and_host_processes(self):
        for index in range(20):
            cid, origin = self.launch()
            ready_ms = self.wait_ready(cid, origin)
            report = self.stop_clean(cid, "SIGTERM" if index % 2 == 0 else "SIGINT")
            # The previous mapped port must stop accepting connections.
            with self.assertRaises((URLError, ConnectionError, TimeoutError)):
                request(origin, "/health/live")
            RESULTS["cycles"].append(report | {"cycle": index + 1, "ready_ms": ready_ms})

    def active_signal(self, signal):
        cid, origin = self.launch(init=False, command=["/verification/signal_server.py"])
        self.wait_ready(cid, origin)
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(request, origin, "/v1/chat/completions", json.dumps({"model": "MODEL", "messages": [{"role": "user", "content": SECRET}]}).encode())
            deadline = time.monotonic() + 10
            active = False
            while time.monotonic() < deadline:
                if json.loads(request(origin, "/test/state")[1])["active"]:
                    active = True
                    break
                time.sleep(0.01)
            self.assertTrue(active, "NO_ACTIVE_CALLBACK")
            RESULTS["signals"][signal] = self.stop_clean(cid, signal)
            try:
                task.result(10)
            except (URLError, ConnectionError, TimeoutError):
                pass

    def test_04_pid_one_sigterm_active_and_idle_workers(self):
        self.active_signal("SIGTERM")

    def test_05_pid_one_sigint_active_and_idle_workers(self):
        self.active_signal("SIGINT")

    def test_06_half_cpu_256mb_bounded_saturation_and_recovery(self):
        self.artifact("256m", "0.5")
        RESULTS["resources"]["constrained"] = {"cpus": 0.5, "memory_mib": 256, "status": "passed"}

    def test_07_insufficient_memory_never_bypasses_privacy(self):
        cid, origin = self.launch(memory="64m", cpus="0.5", environment={"SIRIUSX_PRIVACY_STATUS": "BLOCKED"})
        responses = 0
        pressure_started = False
        oom_events = 0
        try:
            # Exercise OOM even when startup fails before any HTTP response.
            pressure = docker("exec", "-d", cid, "python", "-c",
                "bytearray(128 * 1024 * 1024)", check=False)
            pressure_started = pressure.returncode == 0
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and state(cid)["State"]["Running"]:
                events = docker("exec", cid, "python", "-c",
                    "from pathlib import Path; print(Path('/sys/fs/cgroup/memory.events').read_text(), end='')", check=False)
                if events.returncode == 0:
                    oom_events = max(oom_events, int(dict(line.split() for line in events.stdout.splitlines()).get("oom_kill", "0")))
                try:
                    code, body = request(origin, "/v1/chat/completions", b"malformed")
                    self.assertEqual(code, 403)
                    self.assertEqual(json.loads(body)["error"]["code"], "PRIVACY_POLICY_BLOCKED")
                    responses += 1
                except (URLError, TimeoutError, ConnectionError):
                    pass
                time.sleep(0.1)
            snapshot = state(cid)["State"]
            self.assertTrue(snapshot["OOMKilled"] or oom_events > 0, "OOM_NOT_EXERCISED")
            RESULTS["resources"]["insufficient_memory"] = {"memory_mib": 64, "oom_killed": snapshot["OOMKilled"],
                "exit_code": snapshot["ExitCode"], "privacy_stop_responses": responses, "oom_kill_events": oom_events,
                "pressure_started": pressure_started}
        finally:
            docker("rm", "-f", cid)
            self.containers.remove(cid)

    def test_08_invalid_configuration_secret_never_logged(self):
        # env value stays out of docker argv and files.
        cid, _ = self.launch(environment={"SIRIUSX_BIND_PORT": SECRET})
        try:
            docker("wait", cid)
            self.assertEqual(state(cid)["State"]["ExitCode"], 78)
            result = docker("logs", cid)
            self.assertNotIn(SECRET, result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stdout + result.stderr)
        finally:
            docker("rm", "-f", cid)
            self.containers.remove(cid)


if __name__ == "__main__":
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output).run(unittest.defaultTestLoader.loadTestsFromTestCase(ContainerTests))
    print(output.getvalue())
    RESULTS["tests"] = result.testsRun
    RESULTS["passed"] = result.testsRun - len(result.errors) - len(result.failures)
    RESULTS["failed"] = len(result.errors) + len(result.failures)
    (ROOT / "dist/CONTAINER_VERIFICATION.json").write_text(json.dumps(RESULTS, indent=2) + "\n")
    print(json.dumps(RESULTS, sort_keys=True))
    raise SystemExit(0 if result.wasSuccessful() else 1)
