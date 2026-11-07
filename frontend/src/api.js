async function getJson(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let detail = `Server returned ${res.status}`;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      // the error body was not JSON; keep the status message
    }
    throw new Error(detail);
  }
  return res.json();
}

export const getExamples = () => getJson("/api/examples");

export function getAnswer({ system, question, mode, caseId }) {
  const params = new URLSearchParams({ system, q: question, mode });
  if (caseId) params.set("case", caseId);
  return getJson(`/api/answer?${params}`);
}

export function postRating(rating) {
  return getJson("/api/ratings", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(rating),
  });
}
