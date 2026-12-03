import unittest

from dmem import base, operations, registry, stores
from tests.support import StoreCase, sample_draft


class RegistryTests(StoreCase):
    def test_registry_holds_identity_only(self):
        operations.record(self.a, sample_draft(title="Secret pricing rule", why="Client X pays per seat."), self.git)
        operations.record(self.b, sample_draft(decision="Use a private bucket for invoices."), self.git)
        raw = base.registry_path().read_bytes() + b"".join(
            p.read_bytes() for p in base.home().glob("registry.sqlite-wal"))
        for text in (b"Secret pricing", b"Client X", b"invoices", b"placeholder"):
            self.assertNotIn(text, raw)
        store = stores.open_store(base.registry_path(), "registry")
        try:
            names = sorted(p["name"] for p in registry.projects(store.conn))
            remotes = sorted(p["remote"] for p in registry.projects(store.conn))
        finally:
            store.close()
        self.assertEqual(names, ["alpha", "beta"])
        self.assertEqual(remotes, ["example.com/acme/alpha", "example.com/acme/beta"])


if __name__ == "__main__":
    unittest.main()
