"""End-to-end walk-through on real git repositories (Phase 1 "done when"): record, find, trace, back up, lose the
commons, rebuild, restore one project, and get identical answers; no private text crosses repositories."""
import json
import shutil
import subprocess
import unittest

from dmem import base
from tests.cli.support import CliCase
from tests.support import refer, sample_draft

GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.com", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"}


@unittest.skipIf(shutil.which("git") is None, "git is not installed")
class EndToEndTests(CliCase):
    def setUp(self):
        super().setUp()
        self.repos = {}
        for name in ("alpha", "beta", "gamma"):
            repo = self.home / "src" / name
            repo.mkdir(parents=True)
            for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "start"],
                         ["remote", "add", "origin", f"git@example.com:acme/{name}.git"]):
                subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env={**GIT_ENV, "HOME": str(self.home)})
            self.repos[name] = repo
            self.assertEqual(self.dmem("init", "--cwd", repo)[0], 0)
        for name, repo in self.repos.items():
            refer(repo, *(other for key, other in self.repos.items() if key != name))
        self.ids = self.seed()

    def put(self, repo, **changes):
        out = self.json_of("record", "-", "--cwd", self.repos[repo], stdin=json.dumps(sample_draft(**changes)))
        return out["items"][0]["id"]

    def seed(self):
        ids = {"q1": self.put("alpha", title="Sync v1", decided_at="2026-01-05", topics=["area-a/item-a"])}
        ids["q2"] = self.put("alpha", title="Sync v2", decided_at="2026-04-01", topics=["area-a/item-a", "topic-b"],
                             links=[{"kind": "supersedes", "to": ids["q1"]}])
        ids["price"] = self.put("alpha", title="SECRETalpha free tier", scope="project", topics=["pricing"],
                                why="SECRETalpha margin", decided_at="2026-02-01")
        ids["gw"] = self.put("alpha", title="Intake first", topics=["area-a/item-b"], decided_at="2026-02-10",
                             thread="auth-setup")
        ids["ev1"] = self.put("beta", title="Split by owner", problem="How should records be split?",
                              topics=["topic-d/item-d"], decided_at="2026-03-01")
        ids["ev2"] = self.put("beta", title="Sync for beta", topics=["area-a/item-a"], decided_at="2026-05-01")
        ids["ev3"] = self.put("beta", title="Old cache", topics=["caching"], decided_at="2026-01-20")
        ids["ev4"] = self.put("beta", title="Wrong entry", topics=["caching"], decided_at="2026-06-01")
        ids["cl1"] = self.put("gamma", title="SECRETgamma intake", topics=["area-a/item-b"], decided_at="2026-01-01")
        ids["cl2"] = self.put("gamma", title="SECRETgamma rule", scope="project", topics=["billing"])
        self.json_of("deprecate", ids["ev3"], "--note", "cache retired", "--cwd", self.repos["beta"])
        self.json_of("retract", ids["ev4"], "--cwd", self.repos["beta"])
        self.assertEqual(self.dmem("project", "set", "gamma", "sharing", "none", "--cwd", self.repos["gamma"])[0], 0)
        return ids

    def snapshot(self):
        """Every answer the walk-through checks, from each repository."""
        out = {}
        for name, repo in self.repos.items():
            for label, argv in (("all", ["recall", "--status", "any", "--budget", "50"]),
                                ("area-a", ["recall", "--topic", "area-a", "--budget", "50"]),
                                ("query", ["recall", "--query", "sync intake"]),
                                ("asof", ["recall", "--as-of", "2026-03-01", "--budget", "50"]),
                                ("topic", ["trace", "--topic", "area-a/item-b"])):
                code, text, err = self.dmem(*argv, "--cwd", repo)
                self.assertEqual(code, 0, err)
                out[f"{name}:{label}"] = json.loads(text)
        out["chain"] = self.json_of("trace", self.ids["q2"], "--cwd", self.repos["alpha"])
        return out

    def test_walk_through(self):
        before = self.snapshot()
        alpha = before["alpha:all"]["items"]
        self.assertEqual(sorted(i["title"] for i in alpha if i["origin"] == "other-project"),
                         ["Old cache", "Split by owner", "Sync for beta"])   # beta shares; retracted and client not
        self.assertEqual(len([i for i in alpha if i["origin"] == "this-project"]), 4)
        self.assertEqual([i["title"] for i in before["chain"]["sections"]["supersedes"]], ["Sync v1"])
        self.assertEqual(sorted(i["title"] for i in before["alpha:asof"]["items"] if i["origin"] == "this-project"),
                         ["Intake first", "SECRETalpha free tier", "Sync v1"])
        self.assertEqual(before["alpha:topic"]["first"]["context"], "auth-setup")
        self.assertEqual(before["beta:topic"]["first"]["project"], "alpha")
        self.assertNotIn("context", before["beta:topic"]["first"])
        for name in ("alpha", "beta"):
            text = json.dumps({k: v for k, v in before.items() if k.startswith(name)})
            other_secret = "SECRETgamma" if name == "alpha" else "SECRETalpha"
            self.assertNotIn(other_secret, text)
            self.assertNotIn("SECRETgamma", text)

        self.assertEqual(self.dmem("backup")[0], 0)
        (backup,) = list(base.backups_dir().iterdir())
        self.assertEqual(self.dmem("rebuild", "--all")[0], 0)
        self.assertEqual(self.snapshot(), before)

        self.json_of("retract", self.ids["gw"], "--cwd", self.repos["alpha"])
        self.assertNotEqual(self.snapshot(), before)
        code, _, err = self.dmem("restore", backup, "--project", "alpha", "--cwd", self.repos["alpha"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.snapshot(), before)

    def test_as_of_keeps_the_superseded_stance(self):
        items = self.json_of("recall", "--as-of", "2026-03-01", "--topic", "area-a/item-a", "--cwd", self.repos["alpha"])["items"]
        self.assertEqual([i["title"] for i in items if i["origin"] == "this-project"], ["Sync v1"])
