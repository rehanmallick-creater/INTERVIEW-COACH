# Interview Prep Coach

An adaptive mock-interview app. A **LangGraph** agent asks questions, scores your answers, raises or lowers the difficulty based on how you do, steers toward your weak topics, and finishes with a personalised study plan.

**Stack:** LangGraph · FastAPI · React (Vite) · Claude / OpenAI (configurable)

## How the graph works

```
START → ask_question → get_answer (interrupt) → evaluate → route
             ↑                                              │
             └──────────── more questions ──────────────────┤
                                                            ↓
                                                      final_report → END
```

- **Human-in-the-loop:** `get_answer` calls `interrupt()`, pausing the graph until the user replies (`Command(resume=...)`).
- **Checkpointing:** each interview is a thread (`MemorySaver`), so the API is stateless between requests.
- **Adaptive logic:** difficulty goes up after two strong answers and down after two weak ones; the next question targets the weakest topics.
- **Structured outputs:** questions and evaluations are validated Pydantic models.

## Run it

**1. Backend**
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # add your API key
uvicorn main:app --reload --port 8000
```

**2. Frontend** (new terminal)
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173

## API

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/sessions` | Start an interview `{role, experience, max_questions}` |
| POST | `/api/sessions/{id}/answer` | Submit an answer, get feedback + next question or final report |
| GET | `/api/health` | Health check |

## Ideas to extend (good resume talking points)

- Swap `MemorySaver` for `SqliteSaver` / `PostgresSaver` for persistent sessions
- Stream tokens to the UI with `graph.stream` + SSE
- Upload a resume and generate role-specific questions
- Add LLM-as-judge evals to measure scoring consistency
- Deploy: backend on Render/Railway, frontend on Vercel
