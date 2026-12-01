# T03 — Auth and settings
**Status:** IN PROGRESS
**Prereqs:** T02 · **Branch:** t03-auth-settings

## Goal
The Teacher can log in, stay logged in with a cookie, change the password and save preferred websites; every other
route refuses requests without the session. Part of M0 (PLAN.md §12, §10).

## Scope / files
Paths under `project/backend/`.
- `app/auth/passwords.py`: `hash_password`, `verify_password` (argon2).
- `app/auth/session.py`: signed session cookie (`itsdangerous`), name `cc_session`, `HttpOnly; SameSite=Lax`,
  `Secure` when `COOKIE_SECURE`; 30-day expiry.
- `app/auth/deps.py`: `current_teacher(request, session) -> Teacher` (401 `not_logged_in` without a valid cookie).
  T05 adds `teacher_action` here; leave room below `current_teacher`.
- `app/api/auth.py`: `POST /auth/login` (401 `bad_login`, message "That email and password don't match."),
  `POST /auth/logout`, `GET /me` (`Me`), `POST /auth/password` (`ChangePasswordRequest`; 400 `bad_password` when
  the current one is wrong).
- `app/api/settings.py`: `GET /settings`, `PUT /settings` → `{ preferredSites: string[] }` stored in
  `teacher.preferred_sites`. Trim entries, drop empties and duplicates.
- `app/api/files.py`: `GET /files/{area}/{name}`: serves `storage_path(area, name)` for areas `uploads` and
  `exports`, behind `current_teacher`; 404 when missing (A5).
- `app/cli.py` under `# --- auth ---`: `create-teacher --email --name` (prompts for the password),
  `set-password --email`.
- `tests/fixtures/auth.py`: fixtures `teacher` (a seeded Teacher) and `auth_client` (a `client` with a valid
  cookie).

## Details
- Every route except `/auth/login` and `/health` needs the session: add `dependencies=[Depends(current_teacher)]`
  on each router's `include_router` in `app/main.py` rather than per route. `auth.py` is the exception: put
  `Depends(current_teacher)` on its logout, `/me` and password routes only.
- One Teacher in v1, but every query filters by `teacher_id` (PLAN.md §4).

## Tests
- `tests/test_auth.py`: login sets the cookie; wrong password → 401 `bad_login`; `/me` with cookie → Teacher;
  logout clears it; change password works and the old one stops working.
- `tests/test_auth_required.py`: walk `app.routes` and assert every route except `/auth/login` and `/health`
  returns 401 without the cookie. This test protects every later ticket.
- `tests/test_settings.py`: PUT then GET returns the cleaned list.

## Check
`docker compose exec api python -m app.cli create-teacher --email t@example.com --name Teacher`, then
`curl -c jar -H 'Content-Type: application/json' -d '{"email":"t@example.com","password":"…"}' localhost:8000/auth/login`
and `curl -b jar localhost:8000/me` → the Teacher; `curl localhost:8000/me` → 401 with the error format.

## Done when
- [ ] Login, logout, `/me` and change password work with the cookie
- [ ] Every route but login and health returns 401 without a session (test walks all routes)
- [ ] `GET/PUT /settings` and `GET /files/...` work
- [ ] `create-teacher` CLI creates a Teacher who can log in
- [ ] Committed: `T03: auth and settings`
