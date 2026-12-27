# Interview Coach

Practice interviews for a chosen role. Pick a **mode** (Easy, Medium, Hard or Adaptive) and a **question style**
(MCQ, written, or mixed). Get instant feedback after each answer and a study-plan report at the end.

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

There is no database. Each interview is held in the backend's memory (LangGraph `MemorySaver`) under a session id,
so it is lost when the container restarts or is redeployed. The browser keeps nothing between visits.
The Groq key is in a `.env` file on the server, never in the repo.

## Run locally

```bash
pip install -r requirements.txt
uvicorn main:app --reload                    # needs GROQ_API_KEY in .env
cd frontend && npm install && npm run dev    # http://localhost:5173
```

## Tests

`pip install -r requirements-dev.txt && pytest` (24 tests, no API key needed: a fake LLM stands in for Groq).

## CI/CD

Every push to `main` runs: backend tests → frontend build → Docker build → deploy
(push images to ECR, then AWS Systems Manager runs the pull and restart on EC2, followed by a health check).
The workflow signs in with an IAM user's access keys stored as GitHub Secrets.
