"""Helpers for the browser tests: a test client for one run of the server, already past the token handshake."""
from pathlib import Path

from starlette.testclient import TestClient

from dmem.ui import server

TOKEN = "test-token-for-this-run"
PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"


def settings(agent_folder: Path | None = None, **changes: object) -> server.Settings:
    """Settings for a test run (owner view unless `agent_folder` is given)."""
    values: dict = {"token": TOKEN, "port": PORT, "agent_folder": agent_folder, **changes}
    return server.Settings(**values)


def client(run: server.Settings | None = None, handshake: bool = True) -> TestClient:
    """A client talking to the app as the browser would, from its own address (cookie set when `handshake`)."""
    run = run or settings()
    test_client = TestClient(server.create_app(run), base_url=f"http://127.0.0.1:{run.port}", follow_redirects=False)
    if handshake:
        response = test_client.get(f"/?t={run.token}")
        assert response.status_code == 303, response.text
    return test_client


def post(test_client: TestClient, path: str, body: dict, origin: str | None = ORIGIN):
    """A POST from the page (its own Origin) or, with another `origin`, from elsewhere."""
    headers = {"origin": origin} if origin else {}
    return test_client.post(path, json=body, headers=headers)
