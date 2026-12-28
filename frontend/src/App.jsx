import { useEffect, useState } from "react";
import { getMe, logout, sendAnswer, startSession } from "./api.js";
import Setup from "./components/Setup.jsx";
import QuestionView from "./components/QuestionView.jsx";
import FeedbackView from "./components/FeedbackView.jsx";
import Results from "./components/Results.jsx";
import Progress from "./components/Progress.jsx";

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
  const [view, setView] = useState("practice"); // practice | progress
  const [me, setMe] = useState({ auth_enabled: false, user: null });
  const inRound = phase === "question" || phase === "feedback";

  // Who is signed in? Asked once when the page loads.
  useEffect(() => {
    getMe().then(setMe).catch(() => {});
    if (new URLSearchParams(window.location.search).get("login") === "failed") {
      setError("Google sign-in didn't finish. Try again.");
      window.history.replaceState({}, "", "/");
    }
  }, []);

  async function signOut() {
    await logout().catch(() => {});
    setMe((m) => ({ ...m, user: null }));
    setView("practice");
    setPhase("setup");
  }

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
          {me.auth_enabled && (
            <nav className="tabs" aria-label="Sections">
              <button className={view === "practice" ? "on" : ""} disabled={inRound} onClick={() => setView("practice")}>
                Practice
              </button>
              <button className={view === "progress" ? "on" : ""} disabled={inRound} onClick={() => setView("progress")}>
                My progress
              </button>
            </nav>
          )}
          <div className="account">
            {me.user ? (
              <>
                {me.user.picture && <img src={me.user.picture} alt="" referrerPolicy="no-referrer" />}
                <span className="account-name">{me.user.name || me.user.email}</span>
                <button className="btn-small" onClick={signOut} disabled={inRound}>
                  Sign out
                </button>
              </>
            ) : (
              me.auth_enabled && (
                <a className="btn-small solid" href="/api/auth/login">
                  Sign in with Google
                </a>
              )
            )}
          </div>
        </div>
      </header>

      <main className="main">
        {error && (
          <div className="alert" role="alert">
            {error}
          </div>
        )}
        {view === "progress" && <Progress user={me.user} authEnabled={me.auth_enabled} onPractice={() => setView("practice")} />}
        {view === "practice" && phase === "setup" && <Setup onStart={start} loading={loading} last={config} />}
        {view === "practice" && phase === "question" && question && (
          <QuestionView
            key={question.number}
            q={question}
            loading={loading}
            onSubmit={submit}
            onQuit={() => submit({ answer: "quit" })}
          />
        )}
        {view === "practice" && phase === "feedback" && feedback && (
          <FeedbackView fb={feedback} isLast={next?.status === "finished"} onNext={goNext} />
        )}
        {view === "practice" && phase === "results" && finished && (
          <Results
            data={finished}
            signedIn={!!me.user}
            authEnabled={me.auth_enabled}
            onAgain={() => setPhase("setup")}
            onProgress={() => setView("progress")}
          />
        )}
      </main>

      <footer className="foot">
        <a href="/privacy.html">Privacy</a> &nbsp; <a href="/terms.html">Terms</a>
      </footer>
    </div>
  );
}
