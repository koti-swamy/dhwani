# Notes for coding agents

Dhwani is a self-hosted player for Indian music: a Python backend (FastAPI, SQLite) and a React web app, usually run with Docker.

**Does the user want to install or use Dhwani?** Follow [docs/agent-setup.md](docs/agent-setup.md). Don't start the app by hand.

**Does the user want to change the code?**

| What | Where |
|---|---|
| Backend | `backend/` |
| Web app | `frontend/src/` |
| Android app, which shows the same web app | `android/`, see its README |
| Container start | `docker/` |
| Setup on Windows, and on Ubuntu or WSL | `setup.ps1`, `setup.sh`. Keep both the same |

- Tests, inside `backend`: `python -m pytest tests` and `npm --prefix ../frontend test`.
- Tests must use a temporary database, never the user's library. `backend/tests/conftest.py` takes care of it.
- `.sh` files need LF line endings.
- Never run `docker compose down -v`: it deletes the library.
- Never print or commit `.env`. It can hold a password and a token.
