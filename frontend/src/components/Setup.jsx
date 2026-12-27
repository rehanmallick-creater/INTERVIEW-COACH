import { useState } from "react";

const ROLES = [
  "Python Backend Developer",
  "Frontend Developer",
  "Data Analyst",
  "DevOps Engineer",
  "Machine Learning Engineer",
  "Java Developer",
];
const LEVELS = ["fresher", "1-2 years", "3-5 years", "senior"];
const COUNTS = [5, 8, 10];
const MODES = [
  { value: "easy", label: "Easy", hint: "Basics and definitions" },
  { value: "medium", label: "Medium", hint: "Everyday working knowledge" },
  { value: "hard", label: "Hard", hint: "Deep and tricky" },
  { value: "adaptive", label: "Adaptive", hint: "Gets harder when you do well" },
];
const FORMATS = [
  { value: "mixed", label: "Mixed", hint: "MCQ and written, taking turns" },
  { value: "mcq", label: "MCQ only", hint: "Pick the right option" },
  { value: "written", label: "Written only", hint: "Answer in your own words" },
];

function Choice({ legend, name, options, value, onChange }) {
  return (
    <fieldset className="field">
      <legend>{legend}</legend>
      <div className="seg">
        {options.map((o) => {
          const opt = typeof o === "object" ? o : { value: o, label: String(o) };
          return (
            <label key={opt.value} className={value === opt.value ? "on" : ""}>
              <input type="radio" name={name} checked={value === opt.value} onChange={() => onChange(opt.value)} />
              <span>{opt.label}</span>
              {opt.hint && <small>{opt.hint}</small>}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export default function Setup({ onStart, loading, last }) {
  const [role, setRole] = useState(last?.role || ROLES[0]);
  const [experience, setExperience] = useState(last?.experience || LEVELS[0]);
  const [mode, setMode] = useState(last?.mode || "medium");
  const [format, setFormat] = useState(last?.format || "mixed");
  const [count, setCount] = useState(last?.max_questions || 5);

  return (
    <div className="setup">
      <h1 className="hero">Practice the interview before the real one.</h1>
      <p className="lede">
        Choose a role, a difficulty and a question style. You get instant feedback after every answer and a
        study plan at the end.
      </p>

      <form
        className="sheet form"
        onSubmit={(e) => {
          e.preventDefault();
          onStart({ role: role.trim(), experience, mode, format, max_questions: count });
        }}
      >
        <div className="field">
          <label htmlFor="role">Role you are preparing for</label>
          <input id="role" value={role} onChange={(e) => setRole(e.target.value)} required minLength={2} maxLength={100} autoComplete="off" />
          <div className="chips" aria-label="Suggested roles">
            {ROLES.map((r) => (
              <button type="button" key={r} className={`chip ${role === r ? "on" : ""}`} onClick={() => setRole(r)}>
                {r}
              </button>
            ))}
          </div>
        </div>

        <Choice legend="Your experience" name="experience" options={LEVELS} value={experience} onChange={setExperience} />
        <Choice legend="Mode" name="mode" options={MODES} value={mode} onChange={setMode} />
        <Choice legend="Question style" name="format" options={FORMATS} value={format} onChange={setFormat} />
        <Choice legend="Number of questions" name="count" options={COUNTS} value={count} onChange={setCount} />

        <button className="btn primary big" disabled={loading || role.trim().length < 2}>
          {loading ? "Writing your first question…" : "Start interview"}
        </button>
      </form>
    </div>
  );
}
