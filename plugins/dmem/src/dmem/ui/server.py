"""The local web server behind `dmem ui`: loopback only, one token per run, and checks on every request.

Every request must name this server's own host and port, and carry the run's token (once in the address, then in a
cookie). A change must come from the page's own origin. Responses allow no other origin and load nothing from
elsewhere. The server stops on an interrupt, or by itself after a quiet period.
"""
from __future__ import annotations

import asyncio
import contextlib
import secrets
import socket
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from dmem.ui import api

STATIC = Path(__file__).with_name("static")
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                                "form-action 'self'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
READS = ("GET", "HEAD")


@dataclass(frozen=True)
class Settings:
    """One run's settings: its token and port, the agent view's folder (None for the owner view), the idle limit."""

    token: str
    port: int
    agent_folder: Path | None = None
    idle_seconds: float = 1800.0

    @property
    def hosts(self) -> tuple[str, ...]:
        """The Host header values this server answers to."""
        return (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    @property
    def cookie(self) -> str:
        """The session cookie's name (one per port, as cookies do not separate ports)."""
        return f"dmem-{self.port}"


@dataclass
class Activity:
    """When the last request arrived, and whether the server stopped for being idle."""

    last: float = field(default_factory=time.monotonic)
    idle_stop: bool = False


def _deny() -> Response:
    return PlainTextResponse("Forbidden", status_code=403)


def _handshake(request: Request, settings: Settings) -> Response:
    """The first request carries the token in the address: swap it for a cookie and drop it from the address."""
    if not secrets.compare_digest(request.query_params.get("t", ""), settings.token):
        return _deny()
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(settings.cookie, settings.token, httponly=True, samesite="strict", path="/")
    return response


def refusal(request: Request, settings: Settings) -> Response | None:
    """A 403 for a request this server must not answer, else None (design D3)."""
    host = request.headers.get("host", "")
    if host not in settings.hosts:
        return _deny()
    if not secrets.compare_digest(request.cookies.get(settings.cookie, ""), settings.token):
        return _deny()
    if request.method not in READS:
        if settings.agent_folder is not None or request.headers.get("origin") != f"http://{host}":
            return _deny()
    return None


def guard(settings: Settings, activity: Activity) -> Callable[[Request, Callable[..., Awaitable[Response]]],
                                                              Awaitable[Response]]:
    """The middleware: note the activity, check the request, add the security headers to every answer."""
    async def dispatch(request: Request, call_next: Callable[..., Awaitable[Response]]) -> Response:
        activity.last = time.monotonic()
        if request.url.path == "/" and "t" in request.query_params and request.headers.get("host") in settings.hosts:
            response = _handshake(request, settings)
        else:
            response = refusal(request, settings) or await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response
    return dispatch


def create_app(settings: Settings, activity: Activity | None = None,
               lifespan: Callable[[Starlette], contextlib.AbstractAsyncContextManager[None]] | None = None) -> Starlette:
    """The web application for one run."""
    routes = [Route("/", lambda _request: FileResponse(STATIC / "index.html")),
              Route("/api/view", api.snapshot(settings.agent_folder)),
              Mount("/static", StaticFiles(directory=STATIC))]
    if settings.agent_folder is None:
        routes.append(Route("/api/decisions/{project}/{decision}/{action}", api.change, methods=["POST"]))
    checks = Middleware(BaseHTTPMiddleware, dispatch=guard(settings, activity or Activity()))
    return Starlette(routes=routes, middleware=[checks], lifespan=lifespan)


def _idle_text(seconds: float) -> str:
    if seconds >= 60:
        minutes = round(seconds / 60)
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    return f"{seconds:g} seconds"


def run(sock: socket.socket, settings: Settings) -> str | None:
    """Serve on the bound socket until interrupted (None) or idle (returns a line saying so)."""
    activity = Activity()
    holder: dict[str, uvicorn.Server] = {}

    @contextlib.asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        task = asyncio.create_task(_watch(holder["server"], activity, settings.idle_seconds))
        yield
        task.cancel()

    config = uvicorn.Config(create_app(settings, activity, lifespan), log_level="warning", access_log=False)
    holder["server"] = uvicorn.Server(config)
    with contextlib.suppress(KeyboardInterrupt):
        holder["server"].run(sockets=[sock])
    if activity.idle_stop:
        return f"Stopped: no requests for {_idle_text(settings.idle_seconds)}."
    return None


async def _watch(server: uvicorn.Server, activity: Activity, idle_seconds: float) -> None:
    """Ask the server to stop once no request has arrived for `idle_seconds`."""
    while not server.should_exit:
        await asyncio.sleep(min(1.0, idle_seconds / 4))
        if time.monotonic() - activity.last >= idle_seconds:
            activity.idle_stop = True
            server.should_exit = True
