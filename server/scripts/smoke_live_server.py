"""Walk the acceptance path against a real server, over a real socket.

Everything else in the suite meets the application in-process, which is fast and is why the suite
is worth running. This is the other half, and it is the shape a deployment actually has: a separate
process, HTTP on a socket, cookies the client carries, the built shell mounted at `/`, settings
loaded from the environment, and the verification link arriving somewhere outside the process.

It exists because the in-process tests were passing while a real run was broken. The console
mailer's link is an INFO record, nothing configured a handler for the application's loggers, and
Python's handler of last resort drops everything below WARNING - so on a run with no mail
credential the link was printed nowhere and no account could ever be confirmed. Only a process
whose output you can read tells you that.

    cd server
    python -m scripts.smoke_live_server

Exit code is the verdict. It is deliberately not a pytest test: binding a port and starting a
subprocess is the kind of thing that goes flaky in CI and is then deleted, and the CI image job
already smoke-tests the container it ships. This is for a person, before a deploy or after a scary
change.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

SERVER_ROOT = Path(__file__).resolve().parents[1]

PASSWORD = "a-long-enough-password"
ADDRESS = "reader@example.com"
KEY = "the-key-from-the-interrupted-publish"
BRANCH = {
    "title": "\u51b2\u8fdb\u96e8\u91cc",
    "choice_label": "\u8ffd\u51fa\u53bb",
    "body": "\u4f60\u8d8a\u8fc7\u5b89\u5168\u7ebf\u8ffd\u4e86\u51fa\u53bb\u3002",
    "kind": "community",
}


class Runner:
    """Counts what was checked, so a run that silently stops halfway cannot look like a pass."""

    def __init__(self) -> None:
        self.checks = 0
        self.failures: list[str] = []

    def check(self, label: str, condition: bool, detail: str = "") -> bool:
        self.checks += 1
        line = f"{'PASS' if condition else 'FAIL'}  {label}"
        if detail and not condition:
            line += f"  ->  {detail}"
        print(line)
        if not condition:
            self.failures.append(label)
        return condition


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_server(workdir: Path, port: int) -> tuple[subprocess.Popen, Path]:
    """A server configured the way the gated flow needs it, with its output kept.

    The link is the whole reason the output is captured rather than discarded: this deployment has
    no mail credential, so the console mailer printing it *is* the delivery.
    """
    log_path = workdir / "server.log"
    log = log_path.open("w", encoding="utf-8")
    environment = {
        **os.environ,
        "PORT": str(port),
        "PYTHONPATH": ".",
        "BRANCHVERSE_DB_PATH": str(workdir / "smoke.db"),
        "BRANCHVERSE_SESSION_SECRET": "smoke-live-server-secret",
        "BRANCHVERSE_COOKIE_SECURE": "0",
        "BRANCHVERSE_REQUIRE_VERIFIED_EMAIL": "1",
        "BRANCHVERSE_BOT_CHECK": "off",
        "BRANCHVERSE_AUTH_RATE_LIMIT_ATTEMPTS": "0",
        "BRANCHVERSE_SEED_DEMO": "1",
        "BRANCHVERSE_PUBLIC_URL": f"http://127.0.0.1:{port}",
    }
    environment.pop("BRANCHVERSE_RESEND_API_KEY", None)
    environment.pop("BRANCHVERSE_MAIL_FROM", None)
    # stdout to a file rather than a pipe: nothing reads a pipe here, and a full one would block the
    # server mid-run on a machine where the log is chatty.
    process = subprocess.Popen(
        [sys.executable, "-m", "app.serve"],
        cwd=SERVER_ROOT,
        env=environment,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    return process, log_path


def wait_for_health(client: httpx.Client, timeout: float) -> bool:
    """Wait for the server to answer, with `timeout` as the real bound.

    Two ways a naive version lies about that bound. A connection attempt to a port that is not
    listening can sit in the TCP stack for seconds where the firewall drops the SYN instead of
    refusing it, so one request could outlast the whole deadline; and a request that succeeds on
    its first attempt would return `True` without the deadline ever being consulted, which turns
    the flag into decoration. So the deadline is checked first, and each attempt is capped by what
    is left of it.
    """
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        try:
            if client.get("/health", timeout=min(2.0, remaining)).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))


def link_token(log_path: Path) -> str | None:
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = re.findall(r"verify=([A-Za-z0-9_-]+)", text)
    return found[-1] if found else None


def walk(runner: Runner, base_url: str, log_path: Path, timeout: float) -> None:
    """The path section 22 of docs/account-flow-v0.10.md describes, in the order a reader walks it.

    `trust_env=False` throughout: a developer's proxy variables are for the internet, and a machine
    whose `no_proxy` contains a bracketed IPv6 address makes httpx refuse to build a client at all.
    """
    with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as reader:
        server = runner.check("the process answers /health", wait_for_health(reader, timeout))
        if not server:
            return

        shell = reader.get("/")
        runner.check("the built shell is served at /", shell.status_code == 200 and 'id="app"' in shell.text)

        catalog = reader.get("/api/v1/stories")
        runner.check("the catalog is public", catalog.status_code == 200 and len(catalog.json()) >= 1)
        story = catalog.json()[0]
        parent = story["root_node_id"]
        runner.check("the seeded story has a root to branch from", bool(parent))
        if not parent:
            return

        runner.check("an anonymous reader has no account", reader.get("/api/v1/auth/me").status_code == 401)

        registered = reader.post("/api/v1/auth/register", json={
            "handle": "reader", "display_name": "\u8bfb\u8005", "password": PASSWORD, "email": ADDRESS,
        })
        body = registered.json() if registered.status_code < 500 else {}
        runner.check("registering creates the account", registered.status_code == 201, registered.text[:120])
        runner.check("and says it is waiting for the address", body.get("account_state") == "verification-pending")
        runner.check(
            "and denies publishing while allowing a like",
            body.get("capabilities", {}).get("can_publish_route") is False
            and body.get("capabilities", {}).get("can_like") is True,
            str(body.get("capabilities")),
        )

        payload = {**BRANCH, "parent_id": parent}
        refused = reader.post(f"/api/v1/stories/{story['id']}/nodes", json=payload, headers={"Idempotency-Key": KEY})
        runner.check(
            "the held publish is refused, and says why",
            refused.status_code == 403 and refused.json().get("code") == "EMAIL_NOT_VERIFIED",
            f"{refused.status_code} {refused.text[:80]}",
        )
        runner.check("the session survives the refusal", reader.get("/api/v1/auth/me").status_code == 200)

        token = link_token(log_path)
        if not runner.check("the verification link reached the console", token is not None):
            return

        # A mail client: its own connection, no cookie jar of its own.
        with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as mail_client:
            confirmed = mail_client.post("/api/v1/auth/verify", json={"token": token})
            runner.check("following the link confirms the address", confirmed.status_code == 200, confirmed.text[:120])
            runner.check("and does not sign that client in", mail_client.get("/api/v1/auth/me").status_code == 401)

        me = reader.get("/api/v1/auth/me").json()
        runner.check("the reader's own tab now sees an active account", me.get("account_state") == "active")
        runner.check("and is allowed to publish", me.get("capabilities", {}).get("can_publish_route") is True)

        published = reader.post(f"/api/v1/stories/{story['id']}/nodes", json=payload, headers={"Idempotency-Key": KEY})
        runner.check("the same request now goes through", published.status_code == 201, published.text[:160])
        node_id = published.json().get("id") if published.status_code == 201 else None

        repeated = reader.post(f"/api/v1/stories/{story['id']}/nodes", json=payload, headers={"Idempotency-Key": KEY})
        runner.check(
            "and retrying it makes no second route",
            repeated.status_code == 201 and repeated.json().get("id") == node_id,
            repeated.text[:120],
        )

        with httpx.Client(base_url=base_url, timeout=15, trust_env=False) as stranger:
            read = stranger.get(f"/api/v1/nodes/{node_id}")
            runner.check("a stranger can read what was published", read.status_code == 200, read.text[:80])
            runner.check("and the text survived the round trip", read.json().get("body") == BRANCH["body"])

        reused = reader.post(
            f"/api/v1/stories/{story['id']}/nodes",
            json={**payload, "body": BRANCH["body"] + "\u6539"},
            headers={"Idempotency-Key": KEY},
        )
        runner.check("the same key with different content is refused", reused.status_code == 409, reused.text[:120])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Walk the account flow against a real server over a socket.")
    parser.add_argument("--port", type=int, default=0, help="port to run the server on (default: any free one)")
    parser.add_argument("--timeout", type=float, default=30.0, help="seconds to wait for the server to answer")
    parser.add_argument("--keep", action="store_true", help="keep the temporary database and log for inspection")
    arguments = parser.parse_args(argv)

    runner = Runner()
    workdir = Path(tempfile.mkdtemp(prefix="branchverse-smoke-"))
    port = arguments.port or free_port()
    base_url = f"http://127.0.0.1:{port}"
    process: subprocess.Popen | None = None
    log_path = workdir / "server.log"
    try:
        print(f"starting a server on {base_url} with {workdir}")
        process, log_path = start_server(workdir, port)
        walk(runner, base_url, log_path, arguments.timeout)
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=10)
        if runner.failures:
            print("\n--- server output (tail) ---")
            try:
                print("\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]))
            except OSError:
                print("(no server output was captured)")
        if arguments.keep:
            print(f"\nkept: {workdir}")
        else:
            shutil.rmtree(workdir, ignore_errors=True)

    print(f"\n{runner.checks - len(runner.failures)}/{runner.checks} checks passed")
    for label in runner.failures:
        print(f"  failed: {label}")
    return 1 if runner.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
