import json
import subprocess
import sys
import unittest

from dmem import base, events, operations, stores
from dmem.base import ToolError
from tests.support import StoreCase, sample_draft

CHILD = """
import json, sys
from pathlib import Path
from dmem import operations
from dmem.base import ToolError
try:
    for _ in range(int(sys.argv[3])):
        operations.record(Path(sys.argv[1]), json.loads(sys.argv[2]))
except ToolError as exc:
    print(exc, file=sys.stderr)
    sys.exit(1)
"""


def child(home, folder, draft, times=1):
    env = {"DMEM_HOME": str(home), "PATH": "/usr/bin:/bin"}
    return subprocess.Popen([sys.executable, "-c", CHILD, str(folder), json.dumps(draft), str(times)], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


class TransactionTests(StoreCase):
    def test_failure_during_apply_stores_neither_event_nor_rows(self):
        store = stores.open_store(base.home() / "t.sqlite", "project", create=True)

        def broken(conn, event):
            conn.execute("INSERT INTO topics(key) VALUES('half-written')")
            raise RuntimeError("apply failed")
        try:
            with self.assertRaises(RuntimeError), store.transaction() as conn:
                events.append(conn, "decision.recorded", "D-X", {"x": 1}, broken)
            self.assertEqual(store.conn.execute("SELECT count(*) FROM events").fetchone()[0], 0)
            self.assertEqual(store.conn.execute("SELECT count(*) FROM topics").fetchone()[0], 0)
        finally:
            store.close()

    def test_envelope_fields(self):
        operations.record(self.a, sample_draft(), self.git)
        (pid,) = stores.project_ids_on_disk()
        store = stores.open_store(base.project_store_path(pid), "project")
        try:
            (event,) = list(events.read(store.conn))
        finally:
            store.close()
        self.assertEqual((event["v"], event["type"]), (1, "decision.recorded"))
        self.assertTrue(event["id"].startswith("E-"))
        self.assertEqual(event["subject"], event["data"]["decision"]["id"])


class ConcurrencyTests(StoreCase):
    def test_two_sessions_recording_at_once_both_succeed(self):
        plain = base.home() / "plain-folder"
        plain.mkdir()
        procs = [child(self.home, plain, sample_draft(title=f"from {n}"), 15) for n in (1, 2)]
        for proc in procs:
            _, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
        (pid,) = stores.project_ids_on_disk()
        store = stores.open_store(base.project_store_path(pid), "project")
        try:
            self.assertEqual(store.conn.execute("SELECT count(*) FROM decisions").fetchone()[0], 30)
            self.assertEqual(store.conn.execute("SELECT count(*) FROM events").fetchone()[0], 30)
        finally:
            store.close()

    def test_supersede_of_a_decision_retracted_by_another_session_is_refused(self):
        plain = base.home() / "plain-folder"
        plain.mkdir()
        (first,) = operations.record(plain, sample_draft())
        operations.retract(plain, first["id"])
        proc = child(self.home, plain, sample_draft(links=[{"kind": "supersedes", "to": first["id"][-6:]}]))
        _, err = proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("retracted", err)
        self.assertIn(first["id"], err)

    def test_link_to_unknown_or_other_project_decision(self):
        (other,) = operations.record(self.b, sample_draft(), self.git)
        with self.assertRaisesRegex(ToolError, "stay within one project"):
            operations.record(self.a, sample_draft(links=[{"kind": "depends_on", "to": other["id"]}]), self.git)


if __name__ == "__main__":
    unittest.main()
