import { useState } from "react";
import ReactMarkdown from "react-markdown";

async function api(path, body) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function scoreClass(s) {
  return s >= 8 ? "good" : s >= 5 ? "ok" : "bad";
}

function Setup({ onStart, loading }) {
  const [role, setRole] = useState("Python Backend Developer");
  const [experience, setExperience] = useState("fresher");
  const [count, setCount] = useState(5);

  return (
    <form
      className="card"
      onSubmit={(e) => {
        e.preventDefault();
        onStart({ role, experience, max_questions: Number(count) });
      }}
    >
      <h2>Start a mock interview</h2>
      <label>
        Target role
        <input value={role} onChange={(e) => setRole(e.target.value)} required minLength={2} />
      </label>
      <div className="row">
        <label>
          Experience
          <select value={experience} onChange={(e) => setExperience(e.target.value)}>
            <option>fresher</option>
            <option>1-2 years</option>
            <option>3-5 years</option>
            <option>senior</option>
          </select>
        </label>
        <label>
          Questions
          <select value={count} onChange={(e) => setCount(e.target.value)}>
            {[3, 5, 8, 10].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
      </div>
      <button disabled={loading}>{loading ? "Preparing first question…" : "Begin interview"}</button>
    </form>
  );
}

function Feedback({ fb }) {
  return (
    <div className={`card feedback ${scoreClass(fb.score)}`}>
      <div className="fb-head">
        <strong>Feedback on Q{fb.number}</strong>
        <span className={`score ${scoreClass(fb.score)}`}>{fb.score}/10</span>
      </div>
      <p><b>Strengths:</b> {fb.strengths}</p>
      <p><b>To improve:</b> {fb.improvements}</p>
      <p className="hint"><b>A strong answer covers:</b> {fb.hint}</p>
    </div>
  );
}

function Interview({ session, onAnswer, loading, feedback }) {
  const [answer, setAnswer] = useState("");
  const q = session.question;
  const pct = ((q.number - 1) / q.total) * 100;

  return (
    <>
      {feedback && <Feedback fb={feedback} />}
      <div className="card">
        <div className="progress"><div style={{ width: `${pct}%` }} /></div>
        <div className="meta">
          <span>Question {q.number} of {q.total}</span>
          <span className="tags">
            <span className="tag">{q.topic}</span>
            <span className={`tag diff-${q.difficulty}`}>{q.difficulty}</span>
          </span>
        </div>
        <h3 className="question">{q.question}</h3>
        <textarea
          rows={7}
          placeholder="Type your answer… (type 'quit' to end and get your report)"
          value={answer}
          onChange={(e) => setAnswer(e.target.value)}
          disabled={loading}
        />
        <button
          disabled={loading || !answer.trim()}
          onClick={() => {
            onAnswer(answer);
            setAnswer("");
          }}
        >
          {loading ? "Evaluating…" : "Submit answer"}
        </button>
      </div>
    </>
  );
}

function Report({ session, feedback, onRestart }) {
  const topics = Object.entries(session.topic_scores || {}).map(([t, s]) => [
    t,
    s.reduce((a, b) => a + b, 0) / s.length,
  ]);
  return (
    <>
      {feedback && <Feedback fb={feedback} />}
      <div className="card">
        <h2>Your interview report</h2>
        {topics.length > 0 && (
          <div className="bars">
            {topics.map(([t, avg]) => (
              <div key={t} className="bar-row">
                <span>{t}</span>
                <div className="bar"><div className={scoreClass(avg)} style={{ width: `${avg * 10}%` }} /></div>
                <span>{avg.toFixed(1)}</span>
              </div>
            ))}
          </div>
        )}
        <div className="markdown"><ReactMarkdown>{session.report}</ReactMarkdown></div>
        <button onClick={onRestart}>Start a new interview</button>
      </div>
    </>
  );
}

export default function App() {
  const [session, setSession] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function run(fn) {
    setLoading(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  const start = (cfg) =>
    run(async () => {
      const data = await api("/api/sessions", cfg);
      setFeedback(null);
      setSession(data);
    });

  const submit = (answer) =>
    run(async () => {
      const data = await api(`/api/sessions/${session.session_id}/answer`, { answer });
      setFeedback(data.feedback);
      setSession(data);
    });

  return (
    <main>
      <header>
        <h1>Interview Prep Coach</h1>
        <p>Adaptive mock interviews powered by LangGraph</p>
      </header>
      {error && <div className="error">{error}</div>}
      {!session && <Setup onStart={start} loading={loading} />}
      {session?.status === "question" && (
        <Interview session={session} onAnswer={submit} loading={loading} feedback={feedback} />
      )}
      {session?.status === "finished" && (
        <Report session={session} feedback={feedback} onRestart={() => { setSession(null); setFeedback(null); }} />
      )}
    </main>
  );
}
