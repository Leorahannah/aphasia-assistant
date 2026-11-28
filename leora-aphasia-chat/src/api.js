// All requests go to the local backend; nothing leaves this computer.
export const API = process.env.REACT_APP_API_URL || "http://127.0.0.1:5001";

async function call(path, body) {
  let res;
  try {
    res = await fetch(`${API}${path}`, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new Error("Can't reach the assistant. Make sure the backend is running, then try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}

export const createProfile = (profile) => call("/profile", profile);
export const getProfile = (id) => call(`/profile/${id}`);
export const generate = (body) => call("/generate", body);
export const sendFeedback = (body) => call("/feedback", body);
export async function transcribe(profile_id, blob) {
  const form = new FormData();
  form.append("audio", blob, "speech.webm");
  form.append("profile_id", profile_id);
  let res;
  try {
    res = await fetch(`${API}/transcribe`, { method: "POST", body: form });
  } catch {
    throw new Error("Can't reach the assistant. Make sure the backend is running, then try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Couldn't transcribe that.");
  return data.text;
}
export async function importSources(profile_id, files, keep) {
  const form = new FormData();
  [...files].forEach((f) => form.append("files", f));
  form.append("profile_id", profile_id);
  form.append("keep", keep ? "true" : "false");
  let res;
  try {
    res = await fetch(`${API}/sources/import`, { method: "POST", body: form });
  } catch {
    throw new Error("Can't reach the assistant. Make sure the backend is running, then try again.");
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Couldn't read those files.");
  return data;
}
export const modelStatus = () => call("/model/status");
export const graphQuery = (profile_id, q) =>
  call(`/graph/query?${new URLSearchParams({ profile_id, q })}`).catch(() => ({ facts: [], nodes: [], entities: [] }));
export const simplify = (text, sender) => call("/simplify", { text, sender });
export const addToWorld = (profile_id, item) => call("/ontology/add", { profile_id, ...item });
export const removeFromWorld = (profile_id, key) => call("/ontology/remove", { profile_id, key });
export const completeWord = (profile_id, prefix, prev) =>
  call(`/complete?${new URLSearchParams({ profile_id, prefix, prev })}`).then((d) => d.words).catch(() => []);
export const warmup = () => call("/warmup", {}).catch(() => {});

const KEY = "aphasia-chat-profile-id";
export const storedProfileId = () => {
  try { return localStorage.getItem(KEY); } catch { return null; }
};
export const storeProfileId = (id) => {
  try { id ? localStorage.setItem(KEY, id) : localStorage.removeItem(KEY); } catch {}
};
