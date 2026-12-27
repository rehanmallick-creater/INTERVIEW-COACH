import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { deleteHistory, getHistory, getInterview } from "../api.js";
import { TYPE_LABEL } from "../lib/labels.js";

const barLevel = (avg) => (avg >= 7 ? "good" : avg >= 4 ? "ok" : "low");
const fmtDate = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

function Trend({ runs }) {
  const W = 560;
  const H = 160;
  const pad = 30;
  const y = (v) => 12 + (1 - v / 10) * (H - 38);
  const x = (i) => (runs.length === 1 ? W / 2 : pad + (i / (runs.length - 1)) * (W - pad * 2));
  return (
    <svg className="trend" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Scores of your last ${runs.length} interviews`}>
      {[0, 5, 10].map((v) => (
        <g key={v}>
          <line x1={pad} x2={W - pad} y1={y(v)} y2={y(v)} className="gridline" />
          <text x={pad - 8} y={y(v) + 4} textAnchor="end" className="axis">
            {v}
          </text>
        </g>
      ))}
      {runs.length > 1 && <polyline points={runs.map((r, i) => `${x(i)},${y(r.score)}`).join(" ")} className="trend-line" />}
      {runs.map((r, i) => (
        <circle key={r.id} cx={x(i)} cy={y(r.score)} r="4.5" className="trend-dot">
          <title>{`${fmtDate(r.date)}: ${r.score}/10`}</title>
        </circle>
      ))}
    </svg>
  );
}

function Detail({ id }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    getInterview(id).then(setData).catch((e) => setError(e.message));
  }, [id]);
  if (error) return <p className="alert">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  return (
    <div className="detail">
      <ol className="answers">
        {data.answers.map((a) => (
          <li key={a.number}>
            <p className="meta">
              <span className="tag">{TYPE_LABEL[a.qtype]}</span>
              <span className="tag topic">{a.topic}</span>
              <span className={`tag ${a.correct ? "diff-easy" : "diff-hard"}`}>{a.correct ? "Correct" : "Missed"}</span>
            </p>
            <p className="prompt small">{a.question}</p>
            {a.qtype === "mcq" ? (
              <p className="muted">
                Your answer: {a.chosen === null ? "none" : a.options[a.chosen]}
                {!a.correct && (
                  <>
                    {" "}
                    · Correct: <strong>{a.options[a.correct_index]}</strong>
                  </>
                )}
              </p>
            ) : (
              <p className="muted">Score {a.score}/10</p>
            )}
          </li>
        ))}
      </ol>
      <div className="markdown">
        <ReactMarkdown>{data.report}</ReactMarkdown>
      </div>
    </div>
  );
}

export default function Progress({ user, authEnabled, onPractice }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState(null);

  useEffect(() => {
    if (!user) return;
    getHistory().then(setData).catch((e) => setError(e.message));
  }, [user]);

  if (!authEnabled) {
    return (
      <section className="sheet">
        <h2>Progress history is switched off</h2>
        <p className="muted">Google sign-in isn't set up on this server yet, so interviews aren't saved.</p>
      </section>
    );
  }
  if (!user) {
    return (
      <section className="sheet">
        <h2>Sign in to see your progress</h2>
        <p className="muted">Your scores, weak topics and past interviews are saved to your Google account's history.</p>
        <div className="actions">
          <a className="btn primary" href="/api/auth/login">
            Sign in with Google
          </a>
        </div>
      </section>
    );
  }
  if (error) return <div className="alert">{error}</div>;
  if (!data) return <p className="muted">Loading your history…</p>;

  const { summary, interviews } = data;
  if (interviews.length === 0) {
    return (
      <section className="sheet">
        <h2>No interviews yet</h2>
        <p className="muted">Finish an interview while signed in and it will appear here.</p>
        <div className="actions">
          <button className="btn primary" onClick={onPractice}>
            Start practising
          </button>
        </div>
      </section>
    );
  }

  const runs = [...interviews].reverse().slice(-12); // oldest to newest for the chart

  return (
    <div className="dash">
      <section className="sheet">
        <dl className="stat-row">
          <div>
            <dt>Interviews</dt>
            <dd>{summary.interviews}</dd>
          </div>
          <div>
            <dt>Average score</dt>
            <dd>
              {summary.average_score}
              <small>/10</small>
            </dd>
          </div>
          <div>
            <dt>Accuracy</dt>
            <dd>{summary.accuracy}%</dd>
          </div>
        </dl>
        <h2>Score per interview</h2>
        <Trend runs={runs} />
      </section>

      <section className="sheet">
        <h2>Topics, weakest first</h2>
        <ul className="bars">
          {summary.topics.map((t) => (
            <li key={t.topic}>
              <span className="bar-label">{t.topic}</span>
              <span className="bar" role="img" aria-label={`${t.topic}: ${t.average} out of 10 over ${t.answers} answers`}>
                <span className={`fill ${barLevel(t.average)}`} style={{ width: `${t.average * 10}%` }} />
              </span>
              <span className="bar-value">{t.average}</span>
            </li>
          ))}
        </ul>
      </section>

      <section className="sheet">
        <h2>Past interviews</h2>
        <ul className="recent">
          {interviews.map((i) => (
            <li key={i.id}>
              <button className="recent-row" aria-expanded={open === i.id} onClick={() => setOpen(open === i.id ? null : i.id)}>
                <span className="recent-role">{i.role}</span>
                <span className="muted">
                  {i.mode}, {fmtDate(i.date)}
                </span>
                <span className="recent-score">{i.score}/10</span>
              </button>
              {open === i.id && <Detail id={i.id} />}
            </li>
          ))}
        </ul>
        <div className="actions">
          <button
            className="btn link danger"
            onClick={async () => {
              if (window.confirm("Delete all of your saved interviews? This can't be undone.")) {
                await deleteHistory();
                setData(null);
                getHistory().then(setData);
              }
            }}
          >
            Delete my history
          </button>
        </div>
      </section>
    </div>
  );
}
