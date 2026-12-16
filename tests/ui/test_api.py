import unittest
from unittest import mock

from dmem import base, operations, ledger
from dmem.ui import api
from tests.cli.support import CliCase
from tests.support import sample_draft
from tests.ui.support import client, post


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

    def test_each_projects_harvest_schedule_is_in_the_view(self):
        self.dmem("harvest", "schedule", "off", "--cwd", self.b)
        harvest = client().get("/api/view").json()["harvest"]
        by_name = {self.json_of("status", "--cwd", f)["project"]["name"]: harvest[
            self.json_of("status", "--cwd", f)["project"]["id"]] for f in (self.a, self.b)}
        self.assertEqual(by_name["alpha"], {"background": True, "days": 7, "last": None})
        self.assertEqual(by_name["beta"]["background"], False)

    def test_retracted_hidden_unless_status_any(self):
        kept, gone = self.record(self.a), self.record(self.a, title="Recorded in error")
        self.json_of("retract", gone["id"], "--cwd", self.a)
        self.assertEqual([i["id"] for i in self.owner_items()], [kept["id"]])
        self.assertEqual(len(self.owner_items("any")), 2)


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
        self.assertEqual(post(client(), f"{path[:-7]}explode", {"version": "1-x"}).status_code, 400)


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

    def test_a_version_seen_before_a_restore_never_matches_a_later_edit(self):
        item = self.owner_item(self.record(self.a)["id"])
        self.assertEqual(self.dmem("backup")[0], 0)
        folder = max(p for p in base.backups_dir().iterdir() if "before-restore" not in p.name)
        page = self.change(item, "edit", field="why", value="Edited on the page.").json()["item"]
        self.assertEqual(self.dmem("restore", folder)[0], 0)
        self.json_of("edit", item["id"], "why", "Edited from the command line.", "--cwd", self.a)
        response = self.change(page, "edit", field="why", value="Edited on the page again.")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["item"]["why"], "Edited from the command line.")

    def test_confirming_a_replacement_changes_the_replaced_decisions_version(self):
        old = self.record(self.a)
        operations.record(self.a, sample_draft(title="Replacement", links=[{"kind": "supersedes", "to": old["id"]}]),
                          review="unreviewed")
        page = self.owner_item(old["id"])
        new_id = next(i["id"] for i in self.owner_items() if i["title"] == "Replacement")
        self.json_of("confirm", new_id, "--cwd", self.a)
        response = self.change(page, "edit", field="why", value="Edited on the page.")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["item"]["status"], "superseded")
        self.assertIn("closed", self.history_kinds(old["id"], self.a))

    def test_a_card_and_its_version_come_from_one_state(self):
        decision_id = self.record(self.a)["id"]
        real, edited = ledger.links_of, []

        def edit_midway(conn, project_id, wanted):
            if not edited:
                edited.append(1)
                operations.edit(self.a, decision_id, "why", "Edited while the card was read.")
            return real(conn, project_id, wanted)

        project_id = self.owner_item(decision_id)["project_id"]
        with mock.patch.object(ledger, "links_of", side_effect=edit_midway):
            item = api.owner_item(project_id, decision_id)
        self.assertNotEqual(item["why"], "Edited while the card was read.")
        response = self.change(item, "edit", field="why", value="Edited on the page.")
        self.assertEqual(response.status_code, 409)


class ReviewTests(ApiCase):
    def unreviewed(self, title: str = "Drawn from a conversation"):
        operations.record(self.a, sample_draft(title=title), review="unreviewed")
        return next(i for i in self.owner_items() if i["title"] == title)

    def test_confirm_from_the_page(self):
        item = self.unreviewed()
        response = self.change(item, "confirm")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["item"]["review"], "confirmed")
        self.assertIn("confirmed", self.history_kinds(item["id"], self.a))

    def test_confirm_after_an_edit_elsewhere_is_refused(self):
        item = self.unreviewed()
        self.json_of("edit", item["id"], "why", "Changed from the command line.", "--cwd", self.a)
        response = self.change(item, "confirm")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.owner_item(item["id"])["review"], "unreviewed")


class DeleteForGoodTests(ApiCase):
    def delete(self, *items):
        return post(client(), "/api/prune", {"items": [{"project_id": i["project_id"], "id": i["id"],
                                                         "version": i["version"]} for i in items]})

    def test_deletes_across_projects_with_one_backup(self):
        mine = self.owner_item(self.record(self.a, title="Alpha, no longer needed")["id"])
        theirs = self.owner_item(self.record(self.b, title="Beta, no longer needed")["id"])
        kept = self.record(self.a, title="Alpha, kept")
        before = len(list(base.backups_dir().glob("*before-prune*"))) if base.backups_dir().is_dir() else 0
        response = self.delete(mine, theirs)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(sorted(response.json()["pruned"]), sorted([mine["id"], theirs["id"]]))
        self.assertEqual(len(list(base.backups_dir().glob("*before-prune*"))), before + 1)
        self.assertEqual([i["id"] for i in self.owner_items("any")], [kept["id"]])
        self.assertEqual(self.dmem("show", mine["id"], "--cwd", self.a)[0], 1)

    def test_a_deleted_title_leaves_every_brief_at_once(self):
        from dmem import caches  # pylint: disable=import-outside-toplevel
        mine = self.owner_item(self.record(self.a, title="Alpha choice to delete")["id"])
        theirs = self.owner_item(self.record(self.b, title="Beta choice to delete")["id"])
        self.assertEqual(self.delete(mine, theirs).status_code, 200)
        for item in (mine, theirs):
            brief = caches.brief_path(item["project_id"]).read_text(encoding="utf-8")
            self.assertNotIn("to delete", brief)

    def test_a_decision_changed_since_it_was_seen_deletes_nothing(self):
        item = self.owner_item(self.record(self.a)["id"])
        other = self.owner_item(self.record(self.a, title="Second")["id"])
        self.json_of("edit", item["id"], "why", "Changed from the command line.", "--cwd", self.a)
        response = self.delete(other, item)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(len(self.owner_items("any")), 2)

    def test_deleting_a_replacement_but_keeping_what_it_replaced_is_refused(self):
        old = self.record(self.a, title="Old way")
        new = self.record(self.a, title="New way")
        self.json_of("link", new["id"], "--supersedes", old["id"], "--cwd", self.a)
        response = self.delete(self.owner_item(new["id"]))
        self.assertEqual(response.status_code, 400)
        self.assertIn("Prune both or neither", response.json()["error"])
        self.assertEqual(len(self.owner_items("any")), 2)

    def test_a_body_without_items_is_refused(self):
        self.assertEqual(post(client(), "/api/prune", {}).status_code, 400)
        self.assertEqual(post(client(), "/api/prune", {"items": []}).status_code, 400)


if __name__ == "__main__":
    unittest.main()
