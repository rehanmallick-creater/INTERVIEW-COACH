import { useState } from "react";
import { sendAnswer, startSession } from "./api.js";
import Setup from "./components/Setup.jsx";
import QuestionView from "./components/QuestionView.jsx";
import FeedbackView from "./components/FeedbackView.jsx";
import Results from "./components/Results.jsx";

// The screen shown is decided by one value, `phase`: setup -> question -> feedback -> (next question ...) -> results.
export default function App() {
  const [phase, setPhase] = useState("setup");
  const [config, setConfig] = useState(null);
  const [sessionId, setSessionId] = useState(null);
  const [question, setQuestion] = useState(null);
  const [feedback, setFeedback] = useState(null);
  const [next, setNext] = useState(null); // the server's reply, held back while feedback is shown
  const [finished, setFinished] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function start(cfg) {
    setLoading(true);
    setError("");
    try {
      const reply = await startSession(cfg);
      setConfig(cfg);
      setSessionId(reply.session_id);
      setQuestion(reply.question);
      setFeedback(null);
      setNext(null);
      setFinished(null);
      setPhase("question");
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  // Returns true when the server accepted the answer, so the question screen knows whether to allow a retry.
  async function submit(payload) {
    setLoading(true);
    setError("");
    try {
      const reply = await sendAnswer(sessionId, payload);
      if (reply.feedback) {
        setFeedback(reply.feedback);
        setNext(reply);
        setPhase("feedback");
      } else if (reply.status === "finished") {
        setFinished(reply);
        setPhase("results");
      }
      return true;
    } catch (e) {
      setError(e.message);
      return false;
    } finally {
      setLoading(false);
    }
  }

  function goNext() {
    if (next.status === "finished") {
      setFinished(next);
      setPhase("results");
    } else {
      setQuestion(next.question);
      setPhase("question");
    }
    setNext(null);
    setFeedback(null);
  }

  return (
    <div className="app">
      <header className="top">
        <div className="top-inner">
          <span className="brand">
            <span className="brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24"><path d="M4.5 12.5l5 5L19.5 6.5" /></svg>
            </span>
            Interview Coach
          </span>
          {config && phase !== "setup" && (
            <span className="top-info">
              {config.role}, {config.mode} mode
            </span>
          )}
        </div>
      </header>

      <main className="main">
        {error && (
          <div className="alert" role="alert">
            {error}
          </div>
        )}
        {phase === "setup" && <Setup onStart={start} loading={loading} last={config} />}
        {phase === "question" && question && (
          <QuestionView
            key={question.number}
            q={question}
            loading={loading}
            onSubmit={submit}
            onQuit={() => submit({ answer: "quit" })}
          />
        )}
        {phase === "feedback" && feedback && (
          <FeedbackView fb={feedback} isLast={next?.status === "finished"} onNext={goNext} />
        )}
        {phase === "results" && finished && (
          <Results data={finished} onAgain={() => setPhase("setup")} />
        )}
      </main>
    </div>
  );
}
