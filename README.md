# Prepdojo

[![CI](https://github.com/rehanmallick-creater/INTERVIEW-COACH/actions/workflows/ci.yml/badge.svg)](https://github.com/rehanmallick-creater/INTERVIEW-COACH/actions/workflows/ci.yml)

**Live: https://prepdojo.online**

An AI interview-practice app. Pick a role, a difficulty (Easy, Medium, Hard or Adaptive) and a question style
(multiple choice, written, or mixed). Get instant feedback after every answer and a study-plan report at the end.
Sign in with Google to save your history and see your weak topics over time.

| Choose your mode | Instant feedback | Track your progress |
|---|---|---|
| ![Setup](docs/setup.png) | ![Feedback](docs/feedback.png) | ![Progress](docs/progress.png) |

**Stack:** LangGraph + Groq · FastAPI · React + Vite · Docker · GitHub Actions · AWS (EC2, ECR, SSM)

## How it works

A LangGraph graph loops `ask_question → get_answer → evaluate → route`, then `final_report`.
`get_answer` calls `interrupt()`, which pauses the graph until the browser sends the answer.

- **MCQ:** the LLM writes the question, four options and the correct index. The server shuffles the options and
  keeps the answer key; the browser never receives it. The answer is graded in code (10 or 0), with no LLM call.
- **Written:** the LLM scores the answer from 1 to 10 with strengths and improvements.
- **Modes:** Easy, Medium and Hard keep one difficulty for the whole interview. Adaptive starts at Medium and moves
  up or down based on the last two scores.
- **Mixed style** alternates MCQ and written questions.

## Where data lives

| What | Where |
|---|---|
| An interview in progress (current question, answer key) | Backend memory (LangGraph `MemorySaver`). Lost on restart, which is fine for a few minutes of play. |
| Finished interviews of signed-in users | **PostgreSQL** (tables `users`, `interviews`, `answers`) in its own container, on a Docker volume on the server's disk. |
| Who is logged in | A signed cookie (`SECRET_KEY`) holding only the user id. |
| Secrets (Groq key, Google secret, DB password) | `.env` on the server. Never in git. |

Guests can play without signing in, but nothing is saved for them.

## Google sign-in

Authorization-code flow, done on the backend with Authlib: `/api/auth/login` sends the browser to Google, Google
returns to `/api/auth/callback`, the backend reads the person's identity, creates or finds their row in `users`,
and sets the cookie. If `GOOGLE_CLIENT_ID` is empty, login is switched off and the app is guest-only.

Google only accepts `http://localhost` or an `https://` address with a real domain as a redirect, so a bare IP
address cannot be used for sign-in.

Setup: Google Cloud Console, create a project, configure the OAuth consent screen (External, Testing, add your own
Google account as a test user), then create an OAuth client of type *Web application* with the redirect URI
`http://localhost:5173/api/auth/callback`. Put the client id and secret in `.env` (see `.env.example`).

## Rate limits

Each interview costs several AI calls, so the backend limits abuse (`ratelimit.py`): 10 interviews per visitor per hour,
30 answers per visitor per minute, and 300 interviews for the whole site per rolling 24 hours. Visitors are identified
by the IP address Caddy puts in `X-Forwarded-For`. All three numbers can be changed in `.env`.

## Run locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload                    # needs GROQ_API_KEY in .env; uses a local SQLite file unless DATABASE_URL is set
cd frontend && npm install && npm run dev    # open http://localhost:5173 (not 127.0.0.1)
```

## Tests

`pip install -r requirements-dev.txt && pytest` (48 tests, no API key needed: a fake LLM stands in for Groq and a fake stands in for Google).
Tests use an in-memory SQLite database. To run them on Postgres: `TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost/dbname pytest`.

## CI/CD

Every push to `main` runs: backend tests → frontend build → Docker build → deploy
(push images to ECR, then AWS Systems Manager runs the pull and restart on EC2, followed by a health check).
The workflow signs in with an IAM user's access keys stored as GitHub Secrets.

Sessions in progress are held in memory, so the backend runs a single worker.
The production stack (`docker-compose.prod.yml`) runs `caddy` (HTTPS), `frontend`, `backend` and `db`; the server's `.env` must contain
`DOMAIN`, `POSTGRES_PASSWORD` and `SECRET_KEY`, or the deploy stops with a clear message and the old version keeps running.
