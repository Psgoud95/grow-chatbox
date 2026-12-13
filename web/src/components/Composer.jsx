import { useEffect, useRef } from "react";
import { SendIcon, StopIcon } from "../icons.jsx";

const MAX = 500;

export default function Composer({ value, onChange, onSubmit, onStop, busy, autoFocus = false }) {
  const areaRef = useRef(null);

  useEffect(() => {
    const area = areaRef.current;
    if (!area) return;
    area.style.height = "auto";
    area.style.height = `${Math.min(area.scrollHeight, 148)}px`;
  }, [value]);

  useEffect(() => {
    if (autoFocus) areaRef.current?.focus();
  }, [autoFocus]);

  const submit = () => {
    if (busy) return;
    const trimmed = value.trim();
    if (!trimmed) return;
    onSubmit(trimmed);
  };

  const onKeyDown = (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const nearLimit = value.length > MAX - 60;

  return (
    <div className="composer-wrap">
      <form
        className={`composer ${busy ? "is-busy" : ""}`}
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <label className="sr-only" htmlFor="composer-input">
          Ask a factual question about HDFC Mutual Fund schemes
        </label>
        <textarea
          id="composer-input"
          ref={areaRef}
          rows={1}
          value={value}
          maxLength={MAX}
          placeholder="Ask about expense ratio, exit load, SIP minimums…"
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={onKeyDown}
          disabled={busy}
        />

        <div className="composer-actions">
          {nearLimit ? (
            <span className={`counter ${value.length >= MAX ? "at-limit" : ""}`}>
              {value.length}/{MAX}
            </span>
          ) : null}
          {busy ? (
            <button type="button" className="send-btn stop" onClick={onStop} aria-label="Stop generating">
              <StopIcon />
            </button>
          ) : (
            <button type="submit" className="send-btn" disabled={!value.trim()} aria-label="Send question">
              <SendIcon />
            </button>
          )}
        </div>
      </form>
      <p className="composer-note">
        Answers are drawn only from five official Groww pages · <strong>Facts-only. No investment advice.</strong>
      </p>
    </div>
  );
}
