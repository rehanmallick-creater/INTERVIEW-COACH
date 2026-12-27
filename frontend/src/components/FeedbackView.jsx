import { TYPE_LABEL } from "../lib/labels.js";

const HEADLINE = {
  correct: "Correct",
  partial: "Partly there",
  incorrect: "Not quite",
};

function Tick() {
  return (
    <svg className="mark tick" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4.5 12.5l5 5L19.5 6.5" pathLength="1" />
    </svg>
  );
}

function Cross() {
  return (
    <svg className="mark cross" viewBox="0 0 24 24" aria-hidden="true">
      <path d="M6 6l12 12" pathLength="1" />
      <path d="M18 6L6 18" pathLength="1" />
    </svg>
  );
}

export default function FeedbackView({ fb, isLast, onNext }) {
  const objective = fb.qtype === "mcq";
  const letters = ["A", "B", "C", "D"];
  const verdict = fb.correct ? "correct" : !objective && fb.score >= 4 ? "partial" : "incorrect";

  return (
    <div className="play">
      <section className={`sheet verdict ${verdict}`} aria-live="polite">
        <div className="verdict-head">
          <h2>{HEADLINE[verdict]}</h2>
          <span className="pill">Score {fb.score}/10</span>
        </div>
        <p className="meta">
          <span className="tag">{TYPE_LABEL[fb.qtype]}</span>
          <span className="tag topic">{fb.topic}</span>
          <span className={`tag diff-${fb.difficulty}`}>{fb.difficulty}</span>
        </p>
        <p className="prompt small">{fb.question}</p>

        {objective ? (
          <>
            <ol className="options review">
              {fb.options.map((opt, i) => {
                const right = i === fb.correct_index;
                const chosen = i === fb.chosen;
                const state = right ? "right" : chosen ? "wrong" : "idle";
                return (
                  <li key={i} className={`option ${state}`}>
                    <span className="bubble">{right ? <Tick /> : chosen ? <Cross /> : letters[i]}</span>
                    <span className="option-text">{opt}</span>
                    {chosen && <span className="option-note">Your answer</span>}
                    {right && !chosen && <span className="option-note">Correct answer</span>}
                  </li>
                );
              })}
            </ol>
            {fb.chosen === null && <p className="note">No answer was selected.</p>}
            {fb.hint && (
              <div className="explain">
                <h3>Explanation</h3>
                <p>{fb.hint}</p>
              </div>
            )}
          </>
        ) : (
          <div className="short-feedback">
            <div className="explain">
              <h3>Your answer</h3>
              <p className="quote">{fb.answer || "No answer was submitted."}</p>
            </div>
            {fb.strengths && (
              <div className="explain">
                <h3>What worked</h3>
                <p>{fb.strengths}</p>
              </div>
            )}
            {fb.improvements && (
              <div className="explain">
                <h3>What to improve</h3>
                <p>{fb.improvements}</p>
              </div>
            )}
            {fb.hint && (
              <div className="explain">
                <h3>A strong answer covers</h3>
                <p>{fb.hint}</p>
              </div>
            )}
          </div>
        )}

        <div className="actions">
          <button className="btn primary" onClick={onNext} autoFocus>
            {isLast ? "See results" : "Next question"}
          </button>
        </div>
      </section>
    </div>
  );
}
