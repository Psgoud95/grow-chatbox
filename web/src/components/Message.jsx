import { useState } from "react";
import { CheckIcon, CopyIcon, ExternalIcon, LinkIcon, SparkIcon } from "../icons.jsx";

function RichText({ text }) {
  const lines = text.split("\n");
  return lines.map((line, index) => {
    const parts = line.split(/(\*\*[^*]+\*\*)/g).filter(Boolean);
    return (
      <span key={index} className="rich-line">
        {parts.map((part, i) =>
          part.startsWith("**") && part.endsWith("**") ? (
            <strong key={i}>{part.slice(2, -2)}</strong>
          ) : (
            <span key={i}>{part}</span>
          )
        )}
        {index < lines.length - 1 && <br />}
      </span>
    );
  });
}

function hostname(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

function CitationCard({ citation }) {
  if (!citation) return null;
  return (
    <a className="citation" href={citation.url} target="_blank" rel="noreferrer noopener">
      <span className="citation-badge" aria-hidden="true">
        <LinkIcon />
      </span>
      <span className="citation-body">
        <span className="citation-title">{citation.title}</span>
        <span className="citation-meta">
          {hostname(citation.url)}
          {citation.section ? ` · ${citation.section}` : ""}
        </span>
      </span>
      <span className="citation-go" aria-hidden="true">
        <ExternalIcon />
      </span>
    </a>
  );
}

function TypingDots() {
  return (
    <span className="dots" aria-hidden="true">
      <i />
      <i />
      <i />
    </span>
  );
}

export default function Message({ message, onCopy }) {
  const [copied, setCopied] = useState(false);
  const isUser = message.role === "user";

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(message.text);
      setCopied(true);
      onCopy?.();
      setTimeout(() => setCopied(false), 1600);
    } catch {
      /* clipboard unavailable */
    }
  };

  if (isUser) {
    return (
      <div className="turn turn-user">
        <div className="bubble-user">{message.text}</div>
      </div>
    );
  }

  const showAnswer = Boolean(message.text) && !message.error;
  const sources = message.sources || [];

  return (
    <article className="turn turn-assistant">
      <div className="avatar" aria-hidden="true">
        <SparkIcon />
      </div>
      <div className="turn-body">
        {message.pending && !message.text ? (
          <div className="thinking" role="status">
            <TypingDots />
            <span>Searching the official pages…</span>
          </div>
        ) : null}

        {showAnswer ? (
          <div className="answer">
            <div className="answer-text" aria-live="polite">
              <RichText text={message.text} />
              {message.pending ? <span className="caret" aria-hidden="true" /> : null}
            </div>
            {!message.pending ? (
              <button
                type="button"
                className={`copy-btn ${copied ? "is-copied" : ""}`}
                onClick={copy}
                aria-label={copied ? "Answer copied" : "Copy answer"}
                title={copied ? "Copied" : "Copy answer"}
              >
                {copied ? <CheckIcon /> : <CopyIcon />}
              </button>
            ) : null}
          </div>
        ) : null}

        {message.error ? (
          <div className="answer-error" role="alert">
            {message.error}
          </div>
        ) : null}

        {!message.pending && message.citation ? (
          <div className="answer-footer">
            <CitationCard citation={message.citation} />
            {message.lastUpdated ? (
              <p className="updated-line">Last updated from sources: {message.lastUpdated}</p>
            ) : null}
            {sources.length ? (
              <details className="sources">
                <summary>
                  Retrieved sources <span className="sources-count">{sources.length}</span>
                </summary>
                <ul>
                  {sources.map((source) => (
                    <li key={`${source.section}-${source.score}`}>
                      <span className="source-section">{source.section}</span>
                      <span className="source-score">{source.scheme}</span>
                      <span className="source-score">score {Number(source.score).toFixed(3)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
            <p className="disclaimer">Facts-only. No investment advice.</p>
          </div>
        ) : null}

        {!message.pending && !message.citation && !message.error ? (
          <div className="answer-footer">
            <p className="disclaimer">Facts-only. No investment advice.</p>
          </div>
        ) : null}
      </div>
    </article>
  );
}
