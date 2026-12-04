import unittest

from dmem import base, render
from tests.cli.support import CliCase
from tests.support import opened_files
from tests.ui.support import client, post, settings


class ApiCase(CliCase):
    def owner_items(self, status: str = ""):
        return client().get("/api/view" + (f"?status={status}" if status else "")).json()["items"]

    def owner_item(self, decision_id: str):
        return next(i for i in self.owner_items("any") if i["id"] == decision_id)

    def change(self, item: dict, action: str, **body):
        path = f"/api/decisions/{item['project_id']}/{item['id']}/{action}"
        return post(client(), path, {"version": item["version"], **body})

    def history_kinds(self, decision_id: str, folder) -> list[str]:
        card = self.json_of("show", decision_id, "--history", "--cwd", folder)["items"][0]
        return [h["kind"] for h in card["history"]]


class OwnerViewTests(ApiCase):
    def test_every_project_tagged_with_its_name(self):
        self.record(self.a, title="Alpha choice")
        self.record(self.b, title="Beta choice")
        items = self.owner_items()
        self.assertEqual(sorted((i["project"], i["title"]) for i in items),
                         [("alpha", "Alpha choice"), ("beta", "Beta choice")])
        for key in ("project_id", "version", "decided_by", "approved_by", "topics", "links", "history", "context"):
            self.assertIn(key, items[0])

    def test_retracted_hidden_unless_status_any(self):
        kept, gone = self.record(self.a), self.record(self.a, title="Recorded in error")
        self.json_of("retract", gone["id"], "--cwd", self.a)
        self.assertEqual([i["id"] for i in self.owner_items()], [kept["id"]])
        self.assertEqual(len(self.owner_items("any")), 2)


class AgentViewTests(ApiCase):
    def test_matches_recall_and_hides_other_projects_own_decisions(self):
        self.record(self.a, title="Alpha private rule", scope="project")
        shared = self.record(self.a, title="Alpha shared tech", scope="tech")
        own = self.record(self.b, title="Beta own choice", scope="project")
        view = client(settings(agent_folder=self.b)).get("/api/view").json()
        recall = self.json_of("recall", "--status", "any", "--cwd", self.b)
        self.assertEqual(sorted(i["id"] for i in view["items"]), sorted(i["id"] for i in recall["items"]))
        by_id = {i["id"]: i for i in view["items"]}
        self.assertEqual(set(by_id), {shared["id"], own["id"]})
        self.assertEqual((by_id[shared["id"]]["origin"], by_id[shared["id"]]["direction_of_use"]),
                         (render.OTHER, render.DIRECTION_OF_USE))
        self.assertEqual(view["ensure"], render.ENSURE)
        self.assertEqual(view["view"], "agent")

    def test_opens_only_its_own_store_the_commons_and_the_registry(self):
        self.record(self.a, scope="project")
        self.record(self.b, scope="project")
        beta_id = next(i["project_id"] for i in self.owner_items() if i["project"] == "beta")
        agent_client = client(settings(agent_folder=self.b))
        with opened_files() as seen:
            agent_client.get("/api/view")
        touched = {s for s in seen if s.endswith(".sqlite")}
        self.assertEqual(touched, {str(base.registry_path()), str(base.commons_path()),
                                   str(base.project_store_path(beta_id))})


class EditTests(ApiCase):
    def test_edit_a_field(self):
        item = self.owner_item(self.record(self.a)["id"])
        response = self.change(item, "edit", field="context", value="A clearer account of the situation.")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["item"]["context"], "A clearer account of the situation.")
        card = self.json_of("show", item["id"], "--history", "--cwd", self.a)["items"][0]
        self.assertEqual(card["context"], "A clearer account of the situation.")
        self.assertEqual([h["kind"] for h in card["history"]], ["recorded", "edited"])

    def test_over_the_limit_is_refused_with_the_commands_message(self):
        item = self.owner_item(self.record(self.a)["id"])
        response = self.change(item, "edit", field="title", value="t" * 81)
        self.assertEqual(response.status_code, 400)
        self.assertIn("title is 81 characters", response.json()["error"])
        self.assertEqual(self.owner_item(item["id"])["title"], item["title"])

    def test_a_body_without_version_is_refused(self):
        item = self.owner_item(self.record(self.a)["id"])
        path = f"/api/decisions/{item['project_id']}/{item['id']}/retract"
        self.assertEqual(post(client(), path, {}).status_code, 400)
        self.assertEqual(post(client(), f"{path[:-7]}explode", {"version": 1}).status_code, 400)


class LifecycleTests(ApiCase):
    def test_deprecate_with_a_note(self):
        item = self.owner_item(self.record(self.a)["id"])
        after = self.change(item, "deprecate", note="service retired").json()["item"]
        self.assertEqual((after["status"], after["note"]), ("deprecated", "service retired"))
        self.assertEqual(self.history_kinds(item["id"], self.a), ["recorded", "deprecated"])

    def test_retract(self):
        item = self.owner_item(self.record(self.a)["id"])
        self.assertEqual(self.change(item, "retract").json()["item"]["status"], "retracted")
        self.assertEqual(self.history_kinds(item["id"], self.a), ["recorded", "retracted"])

    def test_supersede_from_the_page(self):
        old = self.record(self.a, decided_at="2026-03-02")
        new = self.owner_item(self.record(self.a, title="Later choice", decided_at="2026-11-27")["id"])
        response = self.change(new, "link", kind="supersedes", other=old["id"])
        self.assertEqual(response.json()["item"]["links"], {"supersedes": [old["id"]]})
        self.assertEqual(self.json_of("show", old["id"], "--cwd", self.a)["items"][0]["status"], "superseded")

    def test_supersede_across_projects_is_refused(self):
        theirs = self.record(self.b)
        mine = self.owner_item(self.record(self.a)["id"])
        response = self.change(mine, "link", kind="supersedes", other=theirs["id"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("stay within one project", response.json()["error"])
        self.assertEqual(self.json_of("show", theirs["id"], "--cwd", self.b)["items"][0]["status"], "accepted")


class ChangedElsewhereTests(ApiCase):
    def test_edit_after_a_command_line_edit_is_refused(self):
        item = self.owner_item(self.record(self.a)["id"])
        self.json_of("edit", item["id"], "why", "Changed from the command line.", "--cwd", self.a)
        response = self.change(item, "edit", field="why", value="Changed on the page.")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["item"]["why"], "Changed from the command line.")
        self.assertIn("changed since it was opened", response.json()["error"])
        card = self.json_of("show", item["id"], "--cwd", self.a)["items"][0]
        self.assertEqual(card["why"], "Changed from the command line.")


if __name__ == "__main__":
    unittest.main()
