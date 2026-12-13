const API_BASE = import.meta.env.VITE_API_BASE || "";

function parseEvent(raw) {
  let event = "message";
  const dataLines = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!dataLines.length) return null;
  try {
    return { event, data: JSON.parse(dataLines.join("\n")) };
  } catch {
    return { event, data: { text: dataLines.join("\n") } };
  }
}

/**
 * POST /api/chat and yield parsed SSE events as they arrive.
 * EventSource cannot POST, so the stream is read manually.
 */
export async function* streamChat({ message, sessionId, signal }) {
  const response = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, session_id: sessionId, stream: true }),
    signal,
  });

  if (!response.ok || !response.body) {
    let detail = "Something went wrong. Please try again.";
    try {
      const body = await response.json();
      detail = body.message || detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const parsed = parseEvent(raw);
      if (parsed) yield parsed;
    }
  }
}

export async function getExamples() {
  const response = await fetch(`${API_BASE}/api/examples`);
  if (!response.ok) throw new Error("Could not load examples");
  return response.json();
}

export async function getCorpus() {
  const response = await fetch(`${API_BASE}/api/corpus`);
  if (!response.ok) throw new Error("Could not load sources");
  return response.json();
}
