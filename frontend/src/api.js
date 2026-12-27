async function post(path, body) {
  let res;
  try {
    res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail) ? "Some of the details sent were not valid." : data.detail;
    throw new Error(detail || `Something went wrong (error ${res.status}). Try again.`);
  }
  return data;
}

export const startSession = (config) => post("/api/sessions", config);
export const sendAnswer = (sessionId, payload) => post(`/api/sessions/${sessionId}/answer`, payload);
