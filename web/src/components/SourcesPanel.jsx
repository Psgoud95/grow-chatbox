import { useEffect, useState } from "react";
import { getCorpus } from "../api.js";
import { ArrowUpRight, CloseIcon, DatabaseIcon } from "../icons.jsx";

function formatDate(value) {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export default function SourcesPanel({ open, onClose }) {
  const [corpus, setCorpus] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!open || corpus) return;
    let active = true;
    getCorpus()
      .then((data) => active && setCorpus(data))
      .catch(() => active && setError("Could not load the source list."));
    return () => {
      active = false;
    };
  }, [open, corpus]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => event.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="panel-layer" role="dialog" aria-modal="true" aria-label="Source pages">
      <button type="button" className="panel-scrim" aria-label="Close sources" onClick={onClose} />
      <aside className="panel">
        <header className="panel-head">
          <div>
            <p className="panel-kicker">
              <DatabaseIcon /> Knowledge base
            </p>
            <h2>Five official pages</h2>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <CloseIcon />
          </button>
        </header>

        <p className="panel-note">
          The assistant reads only these Groww pages. Nothing else is crawled, guessed or remembered.
        </p>

        {error ? <p className="panel-error">{error}</p> : null}
        {!corpus && !error ? <p className="panel-loading">Loading sources…</p> : null}

        <ul className="corpus-list">
          {(corpus?.pages || []).map((page) => (
            <li key={page.id}>
              <a href={page.url} target="_blank" rel="noreferrer noopener">
                <span className="corpus-title">{page.title}</span>
                <span className="corpus-meta">
                  {page.category || page.doc_type} · {page.chunks} chunks
                  {formatDate(page.fetched_at) ? ` · fetched ${formatDate(page.fetched_at)}` : ""}
                </span>
                <span className="corpus-go" aria-hidden="true">
                  <ArrowUpRight />
                </span>
              </a>
            </li>
          ))}
        </ul>

        <footer className="panel-foot">
          <span>Corpus version {corpus?.corpus_version || "—"}</span>
          <span>Facts-only. No investment advice.</span>
        </footer>
      </aside>
    </div>
  );
}
