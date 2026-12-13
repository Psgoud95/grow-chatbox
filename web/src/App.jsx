import { useCallback, useEffect, useRef, useState } from "react";
import { streamChat } from "./api.js";
import Composer from "./components/Composer.jsx";
import Message from "./components/Message.jsx";
import SourcesPanel from "./components/SourcesPanel.jsx";
import Welcome from "./components/Welcome.jsx";
import { DatabaseIcon, RefreshIcon, SparkIcon } from "./icons.jsx";

let counter = 0;
const nextId = () => `m${++counter}`;

export default function App() {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [sessionId, setSessionId] = useState(null);
  const [panelOpen, setPanelOpen] = useState(false);

  const abortRef = useRef(null);
  const bottomRef = useRef(null);
  const pinnedRef = useRef(true);
  const busyRef = useRef(false);

  useEffect(() => {
    busyRef.current = busy;
  }, [busy]);

  useEffect(() => {
    if (!pinnedRef.current) return;
    bottomRef.current?.scrollIntoView({ block: "end", behavior: messages.length > 2 ? "smooth" : "auto" });
  }, [messages]);

  useEffect(() => {
    const onScroll = () => {
      const distance = document.documentElement.scrollHeight - window.scrollY - window.innerHeight;
      pinnedRef.current = distance < 160;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const patch = useCallback((id, changes) => {
    setMessages((prev) => prev.map((message) => (message.id === id ? { ...message, ...changes } : message)));
  }, []);

  const send = useCallback(
    async (raw) => {
      const text = raw.trim();
      if (!text || busyRef.current) return;

      pinnedRef.current = true;
      setInput("");
      setBusy(true);

      const userMessage = { id: nextId(), role: "user", text };
      const replyId = nextId();
      setMessages((prev) => [
        ...prev,
        userMessage,
        { id: replyId, role: "assistant", text: "", pending: true, status: "checking" },
      ]);

      const controller = new AbortController();
      abortRef.current = controller;
      let answer = "";

      try {
        for await (const event of streamChat({ message: text, sessionId, signal: controller.signal })) {
          if (event.event === "status" && event.data.stage === "answering") {
            patch(replyId, { status: "answering" });
          } else if (event.event === "delta") {
            answer += event.data.text || "";
            patch(replyId, { text: answer, status: "answering" });
          } else if (event.event === "citation") {
            patch(replyId, { citation: event.data });
          } else if (event.event === "done") {
            if (event.data.session_id) setSessionId(event.data.session_id);
            patch(replyId, {
              pending: false,
              lastUpdated: event.data.last_updated,
              verdict: event.data.verdict,
              mode: event.data.mode,
              confidence: event.data.confidence,
              sources: event.data.sources || [],
            });
          } else if (event.event === "error") {
            patch(replyId, { pending: false, error: event.data.message, text: answer });
          }
        }
      } catch (error) {
        if (error.name === "AbortError") {
          if (answer) {
            patch(replyId, { text: answer, pending: false, stopped: true });
          } else {
            setMessages((prev) => prev.filter((message) => message.id !== replyId));
          }
        } else {
          patch(replyId, {
            pending: false,
            error:
              error.message ||
              "I couldn't reach the answer service. Check that the API is running on port 8000.",
          });
        }
      } finally {
        patch(replyId, { pending: false });
        setBusy(false);
        abortRef.current = null;
      }
    },
    [patch, sessionId]
  );

  const stop = () => abortRef.current?.abort();

  const newChat = () => {
    abortRef.current?.abort();
    setMessages([]);
    setInput("");
    setSessionId(null);
    setBusy(false);
    pinnedRef.current = true;
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const hasConversation = messages.length > 0;

  return (
    <div className={`app ${hasConversation ? "has-thread" : "is-empty"}`}>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            <SparkIcon />
          </span>
          <span className="brand-text">
            <strong>Groww MF Answers</strong>
            <span>HDFC Mutual Fund · facts only</span>
          </span>
        </div>

        <nav className="topbar-actions" aria-label="Chat controls">
          <button type="button" className="ghost-btn" onClick={() => setPanelOpen(true)}>
            <DatabaseIcon />
            <span>Sources</span>
          </button>
          <button type="button" className="ghost-btn" onClick={newChat} disabled={!hasConversation}>
            <RefreshIcon />
            <span>New chat</span>
          </button>
        </nav>
      </header>

      <main className="thread" aria-live="polite">
        {!hasConversation ? (
          <Welcome onPick={send} />
        ) : (
          <div className="turns">
            {messages.map((message) => (
              <Message key={message.id} message={message} />
            ))}
            <div ref={bottomRef} className="thread-end" />
          </div>
        )}
      </main>

      <div className="composer-dock">
        <Composer
          value={input}
          onChange={setInput}
          onSubmit={send}
          onStop={stop}
          busy={busy}
          autoFocus={!hasConversation}
        />
      </div>

      <SourcesPanel open={panelOpen} onClose={() => setPanelOpen(false)} />
    </div>
  );
}
