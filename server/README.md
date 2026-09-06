# BranchVerse Community API v0.4

FastAPI + SQLite backend for the first shared-community prototype.

```bash
cd server
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000/docs` for Swagger UI.

The database defaults to `server/data/branchverse.db`; the two demo stories are seeded when the database is empty.

Public registration uses an HttpOnly session cookie. Set `BRANCHVERSE_SESSION_SECRET` to a long random value before sharing the server, and use `BRANCHVERSE_COOKIE_SECURE=1` behind HTTPS. Browsing remains public; publishing and likes require a logged-in account.

Run tests with:

```bash
cd server
pytest -q
```

Environment variables:

- `BRANCHVERSE_DB_PATH`
- `BRANCHVERSE_CORS_ORIGINS`
- `BRANCHVERSE_SEED_DEMO=0` to disable seed data

This milestone intentionally does **not** implement production authentication. A client supplies a local user id; the server already owns referential integrity, branch provenance, reactions and event counts so those cannot be forged by client-supplied ancestry fields.
