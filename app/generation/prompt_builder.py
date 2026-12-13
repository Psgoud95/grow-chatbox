"""Prompt construction. The model rewrites retrieved text; it never supplies URLs."""

from __future__ import annotations

from app.retrieval.query_parser import QuerySlots

SYSTEM_PROMPT = """You are a facts-only FAQ assistant for HDFC Mutual Fund schemes listed on Groww.

Answer ONLY from the CONTEXT blocks. Use at most 3 sentences.
Return JSON with exactly these keys:
{"answer": string, "citation_id": "S1".."S4", "confidence": number between 0 and 1,
 "refused": boolean, "refusal_reason": string or null}

Rules:
- Never give advice, opinions, recommendations, predictions or comparisons of returns.
- Never compute or compare performance, returns, CAGR or profit.
- Never state a number that is not present in CONTEXT.
- Do not include URLs in "answer"; the UI adds the citation.
- If CONTEXT does not contain the fact, set confidence below 0.4 and say you could not find it in the official pages.
- Keep the tone neutral and factual. No superlatives.
"""


def build_messages(question: str, slots: QuerySlots, context: str) -> list[dict[str, str]]:
    scheme_text = ", ".join(slots.scheme_names) if slots.scheme_names else "not specified"
    fact_text = ", ".join(slots.fact_types) if slots.fact_types else "not specified"
    user = (
        f"QUESTION: {question}\n"
        f"SCHEME(S): {scheme_text}\n"
        f"FACT TYPE(S): {fact_text}\n\n"
        f"CONTEXT:\n{context}\n\n"
        "Answer in JSON only."
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]
