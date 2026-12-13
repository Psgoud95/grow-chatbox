import { ShieldIcon } from "../icons.jsx";

const EXAMPLES = [
  { label: "Expense ratio of HDFC Mid Cap Fund?", prompt: "What is the expense ratio of HDFC Mid Cap Fund?" },
  { label: "What is the ELSS lock-in period?", prompt: "What is the lock-in period for HDFC ELSS Tax Saver Fund?" },
  { label: "Minimum SIP for HDFC Large Cap Fund?", prompt: "What is the minimum SIP for HDFC Large Cap Fund?" },
];

export default function Welcome({ onPick }) {
  return (
    <section className="welcome">
      <div className="welcome-mark" aria-hidden="true">
        <span className="mark-ring" />
        <span className="mark-core" />
      </div>

      <h1>
        Ask about <span className="accent">HDFC Mutual Fund</span> schemes.
      </h1>
      <p className="welcome-sub">
        Clear, factual answers from five official Groww pages — expense ratio, exit load, minimum SIP,
        lock-in, riskometer and more.
      </p>

      <div className="chips">
        {EXAMPLES.map((example) => (
          <button
            key={example.label}
            type="button"
            className="chip"
            onClick={() => onPick(example.prompt)}
          >
            <span>{example.label}</span>
            <span className="chip-arrow" aria-hidden="true">
              →
            </span>
          </button>
        ))}
      </div>

      <p className="trust">
        <ShieldIcon />
        Never asks for PAN, Aadhaar, OTPs, account numbers or contact details.
      </p>
    </section>
  );
}
