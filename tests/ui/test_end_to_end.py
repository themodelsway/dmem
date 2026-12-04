"""`dmem ui` as a real process: address on stdout, token handshake, owner changes, a read-only agent view, Ctrl+C."""
import http.cookiejar
import json
import os
import signal
import subprocess
import sys
import unittest
import urllib.error
import urllib.request

from tests.cli.support import CliCase


class Browser:
    """A minimal browser: keeps the session cookie, follows the handshake redirect, sends its own Origin on POST."""

    def __init__(self, url: str) -> None:
        self.base = url.split("/?", 1)[0]
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.opener.open(url, timeout=30).read()

    def get(self, path: str) -> dict:
        return json.loads(self.opener.open(self.base + path, timeout=30).read())

    def post(self, path: str, body: dict) -> int:
        request = urllib.request.Request(self.base + path, data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "Origin": self.base})
        try:
            return self.opener.open(request, timeout=30).status
        except urllib.error.HTTPError as exc:
            exc.close()
            return exc.code


class EndToEndTests(CliCase):
    def start(self, *extra: str) -> tuple[subprocess.Popen, str]:
        proc = subprocess.Popen([sys.executable, "-m", "dmem.cli.main", "ui", "--no-open", *extra],
                                env={**os.environ, "DMEM_HOME": str(self.home)}, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        line = proc.stdout.readline() if proc.stdout else ""
        if not line:    # the server ended without printing its address; show why
            self.fail(proc.stderr.read() if proc.stderr else "no output")
        return proc, json.loads(line)["url"]

    def stop(self, proc: subprocess.Popen) -> int:
        proc.send_signal(signal.SIGINT)
        proc.communicate(timeout=30)
        return proc.returncode

    def test_owner_changes_then_agent_view_refuses_them(self):
        gamma = self.home / "work" / "gamma"
        gamma.mkdir(parents=True)
        first = self.record(self.a, title="Queue in the database", decided_at="2026-03-02")
        later = self.record(self.a, title="Retry failed jobs", decided_at="2026-04-10")
        self.record(self.b, title="Short-lived tokens")
        self.record(gamma, title="Lint rule for layers")

        proc, url = self.start()
        browser = Browser(url)
        items = {i["id"]: i for i in browser.get("/api/view")["items"]}
        self.assertEqual(len(items), 4)
        item = items[later["id"]]
        base = f"/api/decisions/{item['project_id']}/{item['id']}"
        self.assertEqual(browser.post(f"{base}/edit", {"version": item["version"], "field": "why",
                                                       "value": "Most failures clear within a minute."}), 200)
        fresh = {i["id"]: i for i in browser.get("/api/view")["items"]}[later["id"]]
        self.assertEqual(browser.post(f"{base}/link", {"version": fresh["version"], "kind": "depends_on",
                                                       "other": first["id"]}), 200)
        self.assertEqual(self.stop(proc), 0)

        card = self.json_of("show", later["id"], "--history", "--cwd", self.a)["items"][0]
        self.assertEqual([h["kind"] for h in card["history"]], ["recorded", "edited", "linked"])

        proc, url = self.start("--as-agent", str(self.b))
        agent = Browser(url)
        self.assertEqual(agent.get("/api/view")["view"], "agent")
        self.assertEqual(agent.post(f"{base}/retract", {"version": 99}), 403)
        self.assertEqual(self.stop(proc), 0)
        self.assertEqual(self.json_of("show", later["id"], "--cwd", self.a)["items"][0]["status"], "accepted")


if __name__ == "__main__":
    unittest.main()
