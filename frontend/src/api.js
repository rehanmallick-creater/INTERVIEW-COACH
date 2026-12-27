async function request(method, path, body) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin", // sends the login cookie
      body: body === undefined ? undefined : JSON.stringify(body),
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

export const startSession = (config) => request("POST", "/api/sessions", config);
export const sendAnswer = (sessionId, payload) => request("POST", `/api/sessions/${sessionId}/answer`, payload);
export const getMe = () => request("GET", "/api/me");
export const logout = () => request("POST", "/api/auth/logout");
export const getHistory = () => request("GET", "/api/history");
export const getInterview = (id) => request("GET", `/api/history/${id}`);
export const deleteHistory = () => request("DELETE", "/api/history");
