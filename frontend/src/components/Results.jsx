import ReactMarkdown from "react-markdown";
import { mean } from "../lib/labels.js";

const barLevel = (avg) => (avg >= 7 ? "good" : avg >= 4 ? "ok" : "low");

export default function Results({ data, signedIn, authEnabled, onAgain, onProgress }) {
  const t = data.transcript;

  if (t.length === 0) {
    return (
      <section className="sheet results">
        <h2 className="rank">Interview ended</h2>
        <p className="rank-sub">{data.report}</p>
        <div className="actions">
          <button className="btn primary" onClick={onAgain}>
            Start a new interview
          </button>
        </div>
      </section>
    );
  }

  const overall = mean(t.map((e) => e.score));
  const correct = t.filter((e) => e.correct).length;
  const topics = Object.entries(data.topic_scores || {})
    .map(([topic, scores]) => ({ topic, avg: mean(scores) }))
    .sort((a, b) => a.avg - b.avg);

  return (
    <section className="sheet results">
      <h2 className="rank">Interview complete</h2>
      <dl className="stat-row">
        <div>
          <dt>Score</dt>
          <dd>
            {overall.toFixed(1)}
            <small>/10</small>
          </dd>
        </div>
        <div>
          <dt>Correct</dt>
          <dd>
            {correct}
            <small>/{t.length}</small>
          </dd>
        </div>
      </dl>

      {topics.length > 0 && (
        <div className="block">
          <h3>Topics, weakest first</h3>
          <ul className="bars">
            {topics.map(({ topic, avg }) => (
              <li key={topic}>
                <span className="bar-label">{topic}</span>
                <span className="bar" role="img" aria-label={`${topic}: ${avg.toFixed(1)} out of 10`}>
                  <span className={`fill ${barLevel(avg)}`} style={{ width: `${avg * 10}%` }} />
                </span>
                <span className="bar-value">{avg.toFixed(1)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="block report">
        <h3>Your report</h3>
        <div className="markdown">
          <ReactMarkdown>{data.report}</ReactMarkdown>
        </div>
      </div>

      {data.saved && (
        <p className="saved-note">
          Saved to your history.{" "}
          <button className="btn link" onClick={onProgress}>
            See my progress
          </button>
        </p>
      )}
      {!signedIn && authEnabled && (
        <p className="saved-note">
          This interview wasn't saved. <a href="/api/auth/login">Sign in with Google</a> before your next one to keep
          your history.
        </p>
      )}

      <div className="actions">
        <button className="btn primary" onClick={onAgain}>
          Practice again
        </button>
      </div>
    </section>
  );
}
