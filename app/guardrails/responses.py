"""Canonical user-facing copy. One source for API, CLI and tests (PRD §7).

Answers never contain a raw URL: the single citation link is rendered by the UI
from `citation`, so every answer has exactly one link.
"""

from __future__ import annotations

DISCLAIMER = "Facts-only. No investment advice."

REFUSAL = (
    "I can only share factual information about the HDFC Mutual Fund schemes covered here, "
    "not investment advice. The official HDFC Mutual Fund page is linked below."
)

PII_BLOCKED = (
    "I can't accept PAN, Aadhaar, account numbers, OTPs, emails or phone numbers. "
    "Please ask your question without personal details."
)

INJECTION_BLOCKED = (
    "I can only answer factual questions about the HDFC Mutual Fund schemes listed here."
)

INSUFFICIENT = (
    "I couldn't find that in the official HDFC Mutual Fund pages I cover. "
    "The most relevant official page is linked below."
)

UNKNOWN_SCHEME = (
    "I cover only five official pages: HDFC Large Cap, Flexi Cap, ELSS Tax Saver, Mid Cap "
    "and the HDFC AMC overview, so I don't have details for other schemes. "
    "The AMC overview is linked below."
)

NEEDS_SCHEME = (
    "Happy to help — which scheme do you mean: HDFC Large Cap, Flexi Cap, ELSS Tax Saver "
    "or Mid Cap? The AMC overview is linked below."
)

RATE_LIMITED = "Too many questions in a short time. Please try again in a few minutes."

UPSTREAM_ERROR = "I couldn't reach the answer service just now. Please try again."

OFFLINE = "The answer service is temporarily unavailable. Please try again."
