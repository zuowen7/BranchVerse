"""End-to-end creator/reader smoke test, run once by hand rather than in CI.

    cd server && PYTHONPATH=. python scripts/smoke_creator_flow.py

(PYTHONPATH is what the CI test job sets; without it this directory's `app` package is not on the
path when the script is run as a file rather than as a module.)

It walks the whole slice over HTTP against a temporary database: a fresh account is not a Creator
and is refused, the CLI-style grant turns it into one, the Story it creates is a private draft that
the catalogue does not show, publishing refuses an empty Story, and once it has an opening scene the
catalogue and the reader aggregate both serve it. Nothing here is a substitute for the test suite;
it is the one path a human can watch print.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.repository import Repository
from app.services.creator import CreatorService

PASSWORD = "a-long-enough-password"


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        database = Path(directory) / "smoke.db"
        app = create_app(database, seed=True)
        with TestClient(app) as client:
            register = client.post("/api/v1/auth/register", json={
                "handle": "smoke", "display_name": "Smoke", "password": PASSWORD,
                "email": "smoke@example.com",
            })
            assert register.status_code == 201, register.text
            user = register.json()

            refused = client.post("/api/v1/stories", json={"title": "还不存在的世界"})
            assert refused.status_code == 403 and refused.json()["code"] == "CREATOR_REQUIRED", refused.text
            print("a member without a grant is refused:", refused.status_code, refused.json()["code"])

            CreatorService(Repository(app.state.repository.db)).grant(user["id"], note="smoke")
            granted = client.get("/api/v1/creator/me").json()
            assert granted["is_creator"] is True and granted["capabilities"]["can_create_original_story"] is True

            created = client.post("/api/v1/stories", json={"title": "蒸气世界", "tags": ["smoke"]})
            assert created.status_code == 201, created.text
            story = created.json()
            assert story["status"] == "draft", story
            print("created a draft:", story["id"], story["status"], story["visibility"])

            catalogue = client.get("/api/v1/stories").json()
            assert not any(item["id"] == story["id"] for item in catalogue), "a draft leaked into the catalogue"
            # A second, cookie-less client: the one above is signed in as the owner, and an owner
            # reading their own draft is the point, not a leak. What has to be refused is a
            # stranger, and the answer must be 404 rather than 403 - a distinct 403 would let a
            # stranger enumerate drafts by the shape of the refusal.
            with TestClient(app) as stranger:
                assert stranger.get(f"/api/v1/stories/{story['id']}").status_code == 404
                assert stranger.get(f"/api/v1/stories/{story['id']}/nodes").status_code == 404
            print("the draft is invisible to the public catalogue and to a stranger")

            early = client.post(f"/api/v1/stories/{story['id']}/publish")
            assert early.status_code in {400, 409}, early.text
            print("publishing an empty story is refused:", early.status_code)

            root = client.post(f"/api/v1/stories/{story['id']}/nodes", json={
                "title": "开篇", "choice_label": "开始", "body": "蒸气从地板缝里升上来。", "kind": "canon",
            })
            assert root.status_code == 201, root.text
            published = client.post(f"/api/v1/stories/{story['id']}/publish")
            assert published.status_code == 200, published.text
            print("published:", published.json()["status"])

            catalogue = client.get("/api/v1/stories").json()
            assert any(item["id"] == story["id"] for item in catalogue), "a published story is missing"
            reader = client.get(f"/api/v1/stories/{story['id']}/reader/{root.json()['id']}")
            assert reader.status_code == 200, reader.text
            assert reader.json()["authors"], "the reader aggregate carries no public author summary"
            print("reader aggregate:", reader.json()["current_node"]["title"])

        print("7/7 checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
