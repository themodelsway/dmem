import socket
import threading
import unittest

from dmem.cli import ui as cli_ui
from dmem.ui import server
from tests.support import StoreCase
from tests.ui.support import ORIGIN, PORT, TOKEN, client, post, settings


class SessionTokenTests(StoreCase):
    def test_request_without_token_gets_403_and_no_data(self):
        response = client(handshake=False).get("/api/view")
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("items", response.text)

    def test_wrong_token_in_the_address_gets_403(self):
        response = client(handshake=False).get("/?t=a-token-from-an-earlier-run")
        self.assertEqual(response.status_code, 403)

    def test_cookie_from_an_earlier_run_gets_403(self):
        test_client = client(handshake=False)
        test_client.cookies.set(f"dmem-{PORT}", "a-token-from-an-earlier-run")
        self.assertEqual(test_client.get("/api/view").status_code, 403)

    def test_handshake_moves_the_token_into_a_cookie(self):
        response = client(handshake=False).get(f"/?t={TOKEN}")
        self.assertEqual((response.status_code, response.headers["location"]), (303, "/"))
        cookie = response.headers["set-cookie"].lower()
        for part in ("httponly", "samesite=strict", "path=/"):
            self.assertIn(part, cookie)

    def test_after_the_handshake_the_page_and_view_load(self):
        test_client = client()
        self.assertEqual(test_client.get("/").status_code, 200)
        self.assertEqual(test_client.get("/api/view").json()["view"], "owner")


class HostAndOriginTests(StoreCase):
    def test_rebound_host_name_is_refused(self):
        response = client().get("/api/view", headers={"host": f"attacker.example:{PORT}"})
        self.assertEqual(response.status_code, 403)

    def test_other_port_in_host_is_refused(self):
        self.assertEqual(client().get("/api/view", headers={"host": "127.0.0.1:1"}).status_code, 403)

    def test_localhost_is_accepted(self):
        self.assertEqual(client().get("/api/view", headers={"host": f"localhost:{PORT}"}).status_code, 200)

    def test_cross_site_and_origin_less_writes_are_refused(self):
        for origin in ("https://other.example", None):
            with self.subTest(origin=origin):
                response = post(client(), "/api/decisions/P-X/D-X/retract", {"version": 1}, origin=origin)
                self.assertEqual(response.status_code, 403)

    def test_writes_are_post_only(self):
        self.assertEqual(client().get("/api/decisions/P-X/D-X/retract").status_code, 405)

    def test_agent_view_refuses_every_write(self):
        response = post(client(settings(agent_folder=self.a)), "/api/decisions/P-X/D-X/edit", {"version": 1})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(post(client(), "/api/decisions/P-X/D-X/retract", {"version": 1},
                              origin=ORIGIN).status_code, 400)


class HeaderTests(StoreCase):
    def test_security_headers_and_no_cors(self):
        for response in (client().get("/"), client(handshake=False).get("/api/view")):
            with self.subTest(status=response.status_code):
                self.assertEqual(response.headers["content-security-policy"].split(";")[0], "default-src 'self'")
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                self.assertNotIn("access-control-allow-origin", response.headers)

    def test_page_names_no_other_host(self):
        page = client().get("/").text
        self.assertNotRegex(page, r"(src|href)=[\"']?(https?:)?//")


class LoopbackTests(unittest.TestCase):
    def test_binds_to_loopback_only(self):
        sock = cli_ui.bind(0)
        try:
            self.assertEqual(sock.getsockname()[0], "127.0.0.1")
            address = other_address()
            if address is None:
                self.skipTest("this machine has no non-loopback address")
            with self.assertRaises(OSError):
                socket.create_connection((address, sock.getsockname()[1]), timeout=2).close()
        finally:
            sock.close()


def other_address() -> str | None:
    """A non-loopback IPv4 address of this machine, if it has one (no packet is sent)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") else address


class IdleTests(StoreCase):
    def test_stops_after_the_idle_time_and_says_why(self):
        sock = cli_ui.bind(0)
        result: list[str | None] = []
        thread = threading.Thread(target=lambda: result.append(server.run(sock, settings(
            port=sock.getsockname()[1], idle_seconds=0.4))))
        thread.start()
        thread.join(timeout=20)
        self.assertFalse(thread.is_alive(), "the server did not stop by itself")
        self.assertEqual(result, ["Stopped: no requests for 0.4 seconds."])

    def test_idle_text_in_minutes(self):
        self.assertEqual(server._idle_text(60), "1 minute")  # pylint: disable=protected-access
        self.assertEqual(server._idle_text(1800), "30 minutes")  # pylint: disable=protected-access


if __name__ == "__main__":
    unittest.main()
