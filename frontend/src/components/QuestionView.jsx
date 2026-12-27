import { useEffect, useRef, useState } from "react";
import { TYPE_LABEL } from "../lib/labels.js";

const LETTERS = ["A", "B", "C", "D"];

export default function QuestionView({ q, loading, onSubmit, onQuit }) {
  const [selected, setSelected] = useState(null);
  const [text, setText] = useState("");
  const isMcq = q.qtype === "mcq";
  const canSubmit = !loading && (isMcq ? selected !== null : text.trim().length > 0);

  // Always call the newest submit, even from the keyboard listener below.
  const submitRef = useRef();
  submitRef.current = () => {
    if (canSubmit) onSubmit(isMcq ? { choice: selected } : { answer: text });
  };

  // Keyboard for MCQ: press A-D or 1-4 to pick, Enter to submit.
  useEffect(() => {
    if (!isMcq) return undefined;
    function onKey(e) {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const key = e.key.toLowerCase();
      const index = LETTERS.findIndex((l) => l.toLowerCase() === key);
      const digit = /^[1-4]$/.test(key) ? Number(key) - 1 : -1;
      if (index >= 0) setSelected(index);
      else if (digit >= 0) setSelected(digit);
      else if (e.key === "Enter") submitRef.current();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isMcq]);

  return (
    <div className="play">
      <div className="hud">
        <ol className="dots" aria-label={`Question ${q.number} of ${q.total}`}>
          {Array.from({ length: q.total }, (_, i) => (
            <li key={i} className={i < q.number - 1 ? "done" : i === q.number - 1 ? "now" : ""} />
          ))}
        </ol>
        <span className="pill">
          Question {q.number} of {q.total}
        </span>
      </div>

      <section className="sheet question" aria-labelledby="prompt">
        <div className="margin" aria-hidden="true">
          <span className="qnum">{q.number}</span>
        </div>
        <div className="paper">
          <p className="meta">
            <span className="tag">{TYPE_LABEL[q.qtype]}</span>
            <span className="tag topic">{q.topic}</span>
            <span className={`tag diff-${q.difficulty}`}>{q.difficulty}</span>
          </p>
          <h2 id="prompt" className="prompt">
            {q.question}
          </h2>

          {isMcq ? (
            <div className="options" role="radiogroup" aria-labelledby="prompt">
              {q.options.map((opt, i) => (
                <button
                  key={i}
                  type="button"
                  role="radio"
                  aria-checked={selected === i}
                  className={`option ${selected === i ? "picked" : ""}`}
                  disabled={loading}
                  onClick={() => setSelected(i)}
                >
                  <span className="bubble">{LETTERS[i]}</span>
                  <span className="option-text">{opt}</span>
                </button>
              ))}
            </div>
          ) : (
            <div>
              <label htmlFor="answer" className="sr-only">
                Your answer
              </label>
              <textarea
                id="answer"
                rows={7}
                value={text}
                maxLength={5000}
                disabled={loading}
                placeholder="Write your answer in your own words. A few clear sentences is enough."
                onChange={(e) => setText(e.target.value)}
              />
            </div>
          )}

          <div className="actions">
            <button className="btn primary" disabled={!canSubmit} onClick={() => submitRef.current()}>
              {loading ? "Checking…" : "Submit answer"}
            </button>
            <button
              className="btn link"
              type="button"
              disabled={loading}
              onClick={() => {
                if (window.confirm("End the interview now? You'll get a report for the questions you've answered.")) onQuit();
              }}
            >
              End interview
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
