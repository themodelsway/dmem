"""`dmem ui`: browse and correct decisions in a web browser served from this machine only.

The web server's libraries are imported only when this subcommand runs, so every other command starts without them.
"""
from __future__ import annotations

import argparse
import errno
import json
import secrets
import socket
import sys
import webbrowser
from typing import Any

from dmem import common, operations
from dmem.base import ToolError
from dmem.cli import args as shared

LOOPBACK = "127.0.0.1"


def bind(port: int) -> socket.socket:
    """A listening socket on the loopback address (port 0 picks a free one).

    Raises:
        ToolError: the port is taken.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((LOOPBACK, port))
    except OSError as exc:
        sock.close()
        if exc.errno == errno.EADDRINUSE:
            raise ToolError(f"Port {port} is in use. Pick another with --port, or leave it out.") from exc
        raise
    sock.listen(64)
    return sock


def announce(url: str, view: str, fmt: str) -> None:
    """Print the page address: one JSON line by default, the bare address with `--format text`."""
    print(json.dumps({"url": url, "view": view}) if fmt == "json" else url, flush=True)


def cmd_ui(args: argparse.Namespace) -> None:
    """Serve the decision browser until interrupted or idle."""
    operations.require_init()
    agent_folder = common.user_path(args.as_agent) if args.as_agent is not None else None
    sock = bind(args.port)
    port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)
    url = f"http://{LOOPBACK}:{port}/?t={token}"
    announce(url, "agent" if agent_folder else "owner", args.format)
    from dmem.ui import server  # pylint: disable=import-outside-toplevel  # only this command needs the web stack
    if not args.no_open:
        webbrowser.open(url)
    reason = server.run(sock, server.Settings(token=token, port=port, agent_folder=agent_folder,
                                              idle_seconds=args.idle * 60.0))
    if reason:
        print(reason, file=sys.stderr)


def register(sub: Any) -> None:
    """Add the `ui` subcommand."""
    p = sub.add_parser("ui", help="browse and correct decisions in your web browser (this machine only)")
    p.add_argument("--as-agent", nargs="?", const=".", default=None, metavar="PATH",
                   help="read-only: show what the agent of the project at PATH sees (default: the current folder)")
    p.add_argument("--port", type=int, default=0, help="the port to listen on (default: a free one)")
    p.add_argument("--idle", type=common.positive_int, default=30, metavar="MINUTES",
                   help="stop after this many minutes without requests (default 30)")
    p.add_argument("--no-open", action="store_true", help="print the address without opening a browser")
    shared.add_format(p)
    p.set_defaults(fn=cmd_ui)
