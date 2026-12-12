#!/usr/bin/env python3
"""Linux runtime regressions: HTTP edits, persistence, locking and live threads."""
import fcntl
import http.client
import json
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def wait_for(check, timeout=8):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            last = check()
            if last:
                return last
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.1)
    raise AssertionError(f"condition did not become true in {timeout}s; last={last!r}")


class RuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix="appopt-build-")
        cls.binary = Path(cls.build.name) / "AppOpt"
        command = [os.environ.get("CC", "cc"), "-std=gnu11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread"]
        subprocess.run(command + [str(ROOT / "module/AppOpt.c"), "-o", str(cls.binary)], check=True)
        shutil.copytree(ROOT / "module/web", Path(cls.build.name) / "web")
        cls.fixture = Path(cls.build.name) / "com.akiappopt.fixture"
        subprocess.run(["cc", "-std=gnu11", "-O2", "-pthread", str(ROOT / "tests/proc_fixture.c"),
                        "-o", str(cls.fixture)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", 8889))
            except OSError as error:
                self.fail(f"Port 8889 is in use; stop the existing service before running tests: {error}")
        self.working = tempfile.TemporaryDirectory(prefix="appopt-runtime-")
        self.work = Path(self.working.name)
        self.config = self.work / "applist.conf"
        self.config.write_text("", encoding="utf-8")
        (self.work / "AppOpt.json").write_text(json.dumps({"web_enable": False,
            "check_interval": 2, "config_file": str(self.config), "cpuset_name": "AkiAppOptTest"}), encoding="utf-8")
        self.process = None
        self.fixture_process = None
        self.log = (self.work / "stdout.log").open("w+")

    def tearDown(self):
        for process in (self.fixture_process, self.process):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            if process:
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream:
                        stream.close()
        self.log.close()
        self.working.cleanup()

    def start(self, *args):
        self.process = subprocess.Popen([str(self.binary), *args], cwd=self.work,
                                         stdout=self.log, stderr=subprocess.STDOUT)
        wait_for(lambda: self.request("GET", "/api/config")[0] == 200)
        self.assertIsNone(self.process.poll())

    def request(self, method, path, value=None, extra_headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", 8889, timeout=2)
        headers = {"Connection": "close"}
        body = None
        if value is not None:
            body = json.dumps(value).encode() if not isinstance(value, bytes) else value
            headers["Content-Type"] = "application/json"
        if extra_headers:
            headers.update(extra_headers)
        try:
            connection.request(method, path, body, headers)
            response = connection.getresponse()
            data = response.read()
            if response.getheader("Content-Type", "").startswith("application/json"):
                data = json.loads(data)
            return response.status, data
        finally:
            connection.close()

    def assert_ok(self, path, value):
        status, result = self.request("POST", path, value)
        self.assertEqual(status, 200, result)
        self.assertTrue(result["ok"], result)

    def test_cli_has_no_file_side_effects(self):
        for args, code in ((["-v"], 0), (["-h"], 0), (["-s", "0"], 1), (["-b", "../bad"], 1)):
            with tempfile.TemporaryDirectory() as work:
                run = subprocess.run([str(self.binary), *args], cwd=work, capture_output=True)
                self.assertEqual(run.returncode, code, run.stderr)
                self.assertEqual(list(Path(work).iterdir()), [])

    def test_web_rules_preserve_delays_and_comments(self):
        original = "# user note\ncom.example {\n    Worker-*:10=0 # delayed\n}\ncom.keep=0 // retained\n"
        self.config.write_text(original, encoding="utf-8")
        self.start("-w", "-s", "1")
        self.assertEqual(self.request("GET", "/")[0], 200)
        self.assert_ok("/api/rule", {"pkg": "com.example", "thread": "Worker-*", "cpus": "all-core"})
        edited = self.config.read_text()
        self.assertIn("Worker-*:10=all-core # delayed", edited)
        self.assertIn("# user note", edited)
        self.assertIn("com.keep=0 // retained", edited)
        self.assert_ok("/api/rule", {"pkg": "com.added", "cpus": "all-core"})
        self.assert_ok("/api/rule/rename", {"old": "com.added", "new": "com.renamed"})
        rules = self.request("GET", "/api/rules")[1]["rules"]
        self.assertIn("com.renamed", [rule["pkg"] for rule in rules])
        self.assert_ok("/api/rule/del", {"pkg": "com.renamed", "all": True})
        self.assertNotIn("com.renamed", self.config.read_text())
        self.assertEqual(self.request("POST", "/api/rule", {"pkg": "com.bad\ncom.inject", "cpus": "all-core"})[0], 400)
        self.config.write_text("com.broken {\n Worker=0\n", encoding="utf-8")
        broken = self.config.read_bytes()
        self.assertEqual(self.request("POST", "/api/rule", {"pkg": "com.other", "cpus": "all-core"})[0], 409)
        self.assertEqual(self.config.read_bytes(), broken)

    def test_web_group_order_and_counts(self):
        self.config.write_text("com.z*{First}:7=all-core\ncom.exact=all-core\n"
                               "com.z*{Second}=all-core\ncom.other=all-core\n"
                               "com.exact{Third}=all-core\n")
        self.start("-w")
        status = self.request("GET", "/api/status")[1]
        self.assertEqual((status["pkgs"], status["rules"]), (3, 5))
        groups = self.request("GET", "/api/rules")[1]["rules"]
        self.assertEqual([(g["pkg"], [it["thread"] for it in g["items"]]) for g in groups],
                         [("com.z*", ["First", "Second"]), ("com.exact", ["", "Third"]), ("com.other", [""])])
        self.assertEqual(groups[0]["items"][0]["delay"], 7)

    def test_http_validation(self):
        self.start("-w")
        self.assertEqual(self.request("GET", "/api/status", extra_headers={"Origin": "https://evil.example",
                        "Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.request("POST", "/api/config", {"interval": 1},
                        {"Content-Type": "text/plain"})[0], 403)
        self.assertEqual(self.request("POST", "/api/config", b"{")[0], 400)
        self.assertEqual(self.request("POST", "/api/config", {"interval": 0})[0], 400)
        self.assertEqual(self.request("POST", "/api/config", {})[0], 400)
        self.assertEqual(self.request("POST", "/api/config", {"config_file": str(self.work / "AppOpt.json")})[0], 400)
        fifo = self.work / "fifo.conf"
        os.mkfifo(fifo)
        self.assertEqual(self.request("POST", "/api/config", {"config_file": str(fifo)})[0], 400)
        self.assertEqual(self.request("POST", "/api/rule", {"pkg": "com.bad", "cpus": "0,\n1"})[0], 400)
        self.assertEqual(self.request("POST", "/api/rule", {"pkg": "com.bad", "thread": 1, "cpus": "all-core"})[0], 400)
        self.assertEqual(self.request("GET", "/not-found")[0], 404)
        status, result = self.request("POST", "/api/suggest", {"q": "akiappopt"})
        self.assertEqual(status, 200, result)
        self.assertIsInstance(result["list"], list)

    def test_legacy_settings_keep_user_values(self):
        path = self.work / "AppOpt.json"
        settings = json.loads(path.read_text())
        settings.update(web_enable=True, check_interval=7)
        path.write_text(json.dumps({**settings, "mode": 1}))
        self.start()
        config = self.request("GET", "/api/config")[1]
        self.assertNotIn("mode", config)
        self.assertEqual(self.request("GET", "/api/status")[1]["mode"], "proc")
        self.assertEqual(self.request("POST", "/api/config", {"mode": 1})[0], 400)
        wait_for(lambda: json.loads(path.read_text()) == settings)

    def test_settings_persist_and_cli_overrides(self):
        self.start("-w", "-s", "1", "-b", "CliCpuSet")
        status, config = self.request("GET", "/api/config")
        self.assertEqual((status, config["interval"], config["cpuset_name"]), (200, 1, "CliCpuSet"))
        second = self.work / "second.conf"
        self.assert_ok("/api/config", {"interval": 3, "cpuset_name": "SavedCpuSet", "config_file": str(second)})
        self.assertEqual(second.read_bytes(), b"")
        saved = json.loads((self.work / "AppOpt.json").read_text())
        self.assertEqual(saved["check_interval"], 3)
        self.assertTrue(saved["web_enable"])
        self.process.terminate()
        self.process.wait(timeout=5)
        self.start()
        config = self.request("GET", "/api/config")[1]
        self.assertEqual((config["interval"], config["cpuset_name"], config["config_file"]),
                         (3, "SavedCpuSet", str(second)))

    def test_instance_lock_and_config_switch(self):
        (self.work / "applist.conf.lock").touch()
        self.start("-w")
        alias = self.work / "alias.conf"
        alias.symlink_to(self.config)
        second = subprocess.run([str(self.binary), "-c", str(alias)], cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual(second.returncode, 73, second.stderr)
        self.assert_ok("/api/config", {"config_file": str(alias)})
        second = subprocess.run([str(self.binary), "-c", str(self.config)], cwd=self.work, capture_output=True, timeout=5)
        self.assertEqual(second.returncode, 73, second.stderr)
        self.assertEqual((self.work / "run").stat().st_mode & 0o777, 0o700)
        legacy_lock = self.work / "run/legacy.config.applist.conf.lock"
        self.assertTrue(legacy_lock.exists())
        def can_lock(path):
            with path.open("r+") as lock:
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return True
                except BlockingIOError:
                    return False
        self.assertFalse(can_lock(legacy_lock))
        self.assert_ok("/api/config", {"config_file": str(self.work / "second.conf")})
        wait_for(lambda: can_lock(legacy_lock))
        wait_for(lambda: can_lock(self.work / "run/config.applist.conf.lock"))

    def fixture_line(self):
        ready, _, _ = select.select([self.fixture_process.stdout], [], [], 5)
        self.assertTrue(ready, "fixture did not respond")
        return self.fixture_process.stdout.readline().strip()

    def test_idle_daemon_wakes_for_rules_and_interval_changes(self):
        cpus = os.sched_getaffinity(0)
        if len(cpus) < 2:
            self.skipTest("affinity changes need two CPUs")
        self.start("-w", "-s", "3600")
        self.fixture_process = subprocess.Popen([str(self.fixture)], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, bufsize=1)
        pid = int(self.fixture_line().split()[1])
        self.assert_ok("/api/rule", {"pkg": "com.akiappopt.fixt*", "cpus": str(min(cpus))})
        wait_for(lambda: os.sched_getaffinity(pid) == {min(cpus)}, timeout=3)
        self.assert_ok("/api/rule", {"pkg": "com.akiappopt.fixture", "cpus": str(max(cpus))})
        wait_for(lambda: os.sched_getaffinity(pid) == {max(cpus)}, timeout=3)
        os.sched_setaffinity(pid, cpus)
        self.assert_ok("/api/config", {"interval": 60})
        wait_for(lambda: os.sched_getaffinity(pid) == {max(cpus)}, timeout=3)
        self.config.write_text("")
        wait_for(lambda: os.sched_getaffinity(pid) == cpus, timeout=3)
        self.process.terminate()
        self.assertEqual(self.process.wait(timeout=3), 0)

    def test_delayed_binding_survives_reload_between_scans(self):
        cpus = os.sched_getaffinity(0)
        if len(cpus) < 2:
            self.skipTest("affinity changes need two CPUs")
        target = min(cpus)
        self.fixture_process = subprocess.Popen([str(self.fixture)], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, bufsize=1)
        pid = int(self.fixture_line().split()[1])
        rule = f"com.akiappopt.fixture{{FixtureMain}}:30={target}\n"
        self.config.write_text(rule)
        self.start("-w", "-s", "30")
        wait_for(lambda: self.request("GET", "/api/status")[1]["threads"] == 1)
        time.sleep(2)
        self.assertEqual(os.sched_getaffinity(pid), cpus)
        replacement = self.work / "new.conf"
        replacement.write_text(rule + "com.unused=all-core\n")
        replacement.replace(self.config)
        wait_for(lambda: self.request("GET", "/api/status")[1]["rules"] == 2)
        # The original three-second deadline still applies despite a 30-second scan interval.
        wait_for(lambda: os.sched_getaffinity(pid) == {target}, timeout=2.5)
        self.process.terminate()
        self.assertEqual(self.process.wait(timeout=5), 0)
        self.assertEqual(os.sched_getaffinity(pid), cpus)

    def test_new_threads_and_rename_reapply_rules(self):
        cpus = sorted(os.sched_getaffinity(0))
        first, second = cpus[0], cpus[-1]
        self.config.write_text(f"com.akiappopt.fixture={first}\ncom.akiappopt.fixture{{Worker-*}}={second}\n")
        self.start("-w", "-s", "1")
        self.fixture_process = subprocess.Popen([str(self.fixture)], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, text=True, bufsize=1)
        pid = int(self.fixture_line().split()[1])
        wait_for(lambda: os.sched_getaffinity(pid) == {first})
        self.fixture_process.stdin.write("spawn\n")
        self.fixture_process.stdin.flush()
        tid = int(self.fixture_line().split()[1])
        wait_for(lambda: os.sched_getaffinity(tid) == {second})
        self.fixture_process.stdin.write("rename\n")
        self.fixture_process.stdin.flush()
        self.assertEqual(self.fixture_line(), "renamed")
        wait_for(lambda: os.sched_getaffinity(pid) == {second})
        wait_for(lambda: self.request("GET", "/api/status")[1]["threads"] >= 2)
        replacement = self.work / "new.conf"
        replacement.write_text(f"com.akiappopt.fixture={second}\ncom.akiappopt.fixture{{Worker-*}}={first}\n")
        replacement.replace(self.config)
        wait_for(lambda: os.sched_getaffinity(pid) == {first})
        def cpu_ticks():
            fields = Path(f"/proc/{self.process.pid}/stat").read_text().rsplit(")", 1)[1].split()
            return int(fields[11]) + int(fields[12])
        ticks_before = cpu_ticks()
        time.sleep(1)
        self.assertLess(cpu_ticks() - ticks_before, max(10, os.sysconf("SC_CLK_TCK") // 4),
                        "configuration replacement left the loader busy polling inotify")
        replacement.write_text(f"com.akiappopt.fixture={first}\ncom.akiappopt.fixture{{Worker-*}}={second}\n")
        previous_stat = self.config.stat()
        os.utime(replacement, ns=(previous_stat.st_atime_ns, previous_stat.st_mtime_ns))
        replacement.replace(self.config)
        wait_for(lambda: os.sched_getaffinity(pid) == {second})
        self.assert_ok("/api/rule/del", {"pkg": "com.akiappopt.fixture", "all": True})
        wait_for(lambda: os.sched_getaffinity(pid) == set(cpus))


if __name__ == "__main__":
    unittest.main(verbosity=2)
