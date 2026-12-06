const BASE = import.meta.env?.VITE_API_BASE || "";
export class APIError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}
export async function request(path, options = {}) {
  const response = await fetch(BASE + path, options);
  if (!response.ok) {
    let detail;
    try {
      detail = (await response.json()).detail;
    } catch {
      /* fall back to status */
    }
    throw new APIError(
      response.status,
      typeof detail === "string"
        ? detail
        : `Request failed (${response.status}). Please retry.`,
    );
  }
  return response.json();
}
export const query = (path, params) =>
  path +
  "?" +
  new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== "" && v != null),
  );
export const subscribe = (criteria) =>
  request("/alerts/subscribe", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(criteria),
  });
