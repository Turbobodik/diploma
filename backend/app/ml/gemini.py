from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Protocol

import httpx

from app.extraction import page_number_at
from app.ml.chunker import split_sentences_with_spans
from app.ml.claim_extractor import LocalClaimExtractor, _references_cutoff, _token_containment
from app.ml.embedder import tokenize_multilingual
from app.ml.nli import NLIClassifier
from app.ml.types import ExtractedClaim, NliLabel, NLIResult

logger = logging.getLogger("factmap.llm")

_GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
_GROQ_API_BASE = "https://api.groq.com/openai/v1"
_WHITESPACE_RE = re.compile(r"\s+")

_CLAIM_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "claims": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "claim": {"type": "STRING"},
                    "source_quote": {"type": "STRING"},
                    "confidence": {"type": "NUMBER"},
                },
                "required": ["claim", "source_quote"],
            },
        }
    },
    "required": ["claims"],
}

_NLI_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "verdicts": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "INTEGER"},
                    "label": {"type": "STRING", "enum": ["entailment", "contradiction", "neutral"]},
                    "confidence": {"type": "NUMBER"},
                },
                "required": ["id", "label", "confidence"],
            },
        }
    },
    "required": ["verdicts"],
}


class StructuredLLMClient(Protocol):
    provider: str
    model: str

    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: dict[str, Any],
        temperature: float = 0.1,
    ) -> dict[str, Any]: ...


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


class GeminiClient:
    """Minimal REST client for Google AI Studio (Gemini API) structured JSON generation.

    Uses `x-goog-api-key` header so credentials never appear in URLs or access logs,
    and retries transient 429/503 responses gracefully for Free Tier usage.
    """

    provider = "gemini"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-2.5-flash",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        api_base: str = _GEMINI_API_BASE,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "gemini-2.5-flash"
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.api_base = api_base.rstrip("/")

    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: dict[str, Any],
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        url = f"{self.api_base}/{self.model}:generateContent"
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
                "responseSchema": response_schema,
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": self.api_key,
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=payload)

                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    delay = 1.5 * (2**attempt)
                    logger.warning(
                        "llm_retryable_status provider=gemini status=%d model=%s attempt=%d delay=%.1fs",
                        resp.status_code,
                        self.model,
                        attempt + 1,
                        delay,
                    )
                    time.sleep(delay)
                    continue

                resp.raise_for_status()
                body = resp.json()
                candidates = body.get("candidates") or []
                if not candidates:
                    raise ValueError("Gemini response contained no candidates")
                parts = (candidates[0].get("content") or {}).get("parts") or []
                text_chunks = [str(p.get("text", "")) for p in parts if p.get("text")]
                raw_json = _strip_json_fences("".join(text_chunks))
                if not raw_json:
                    raise ValueError("Gemini response contained empty text")
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict):
                    raise ValueError("Gemini JSON payload is not an object")
                return parsed
            except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
                last_exc = exc
                if attempt < self.max_retries and isinstance(exc, httpx.TimeoutException):
                    time.sleep(1.5 * (2**attempt))
                    continue
                break

        raise RuntimeError(f"Gemini API request failed ({self.model}): {last_exc}") from last_exc


class OpenAICompatClient:
    """Minimal REST client for OpenAI-compatible JSON APIs (Groq Free Tier, OpenRouter, etc.)."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "llama-3.3-70b-versatile",
        base_url: str = _GROQ_API_BASE,
        provider: str = "groq",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or "llama-3.3-70b-versatile"
        self.base_url = base_url.rstrip("/")
        self.provider = provider.strip() or "groq"
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def generate_json(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: dict[str, Any],  # noqa: ARG002 - schema described in system prompt for broad provider support
        temperature: float = 0.1,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/chat/completions"
        payload: dict[str, Any] = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=payload)

                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    delay = 2.0 * (2**attempt)
                    logger.warning(
                        "llm_retryable_status provider=%s status=%d model=%s attempt=%d delay=%.1fs",
                        self.provider,
                        resp.status_code,
                        self.model,
                        attempt + 1,
                        delay,
                    )
                    time.sleep(delay)
                    continue

                resp.raise_for_status()
                body = resp.json()
                choices = body.get("choices") or []
                if not choices:
                    raise ValueError(f"{self.provider} response contained no choices")
                content = str((choices[0].get("message") or {}).get("content", ""))
                raw_json = _strip_json_fences(content)
                if not raw_json:
                    raise ValueError(f"{self.provider} response contained empty content")
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict):
                    raise ValueError(f"{self.provider} JSON payload is not an object")
                return parsed
            except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
                last_exc = exc
                if attempt < self.max_retries and isinstance(exc, httpx.TimeoutException):
                    time.sleep(2.0 * (2**attempt))
                    continue
                break

        raise RuntimeError(f"{self.provider} API request failed ({self.model}): {last_exc}") from last_exc


def _locate_quote_span(
    extracted_text: str,
    quote: str,
    claim_text: str,
    sentence_spans: list[tuple[int, int]],
) -> tuple[int, int]:
    """Map an LLM-returned quote back to exact `(char_start, char_end)` offsets in `extracted_text`."""
    cleaned_quote = quote.strip().strip("«»\"'“”")
    if cleaned_quote:
        exact = extracted_text.find(cleaned_quote)
        if exact != -1:
            return exact, exact + len(cleaned_quote)

        lower_idx = extracted_text.lower().find(cleaned_quote.lower())
        if lower_idx != -1:
            return lower_idx, lower_idx + len(cleaned_quote)

        norm_quote = _WHITESPACE_RE.sub(" ", cleaned_quote)
        if len(norm_quote) >= 24:
            anchor = norm_quote[:36].lower()
            anchor_idx = extracted_text.lower().find(anchor)
            if anchor_idx != -1:
                end_idx = min(len(extracted_text), anchor_idx + len(norm_quote))
                return anchor_idx, end_idx

    if sentence_spans:
        target_tokens = set(tokenize_multilingual(cleaned_quote or claim_text))
        if not target_tokens:
            target_tokens = set(tokenize_multilingual(claim_text))
        best_span = sentence_spans[0]
        best_score = -1.0
        for s, e in sentence_spans:
            sent_tokens = set(tokenize_multilingual(extracted_text[s:e]))
            score = _token_containment(target_tokens, sent_tokens)
            if score > best_score:
                best_score = score
                best_span = (s, e)
        return best_span

    return 0, min(len(extracted_text), max(1, len(claim_text)))


class GeminiClaimExtractor:
    """Distills concise, atomic scientific claims with an LLM while grounding exact PDF spans.

    Works with any `StructuredLLMClient` (Groq Free Tier, OpenRouter, or Gemini).
    Automatically falls back to `LocalClaimExtractor` if the API call fails or returns empty.
    """

    def __init__(
        self,
        *,
        client: StructuredLLMClient,
        fallback: LocalClaimExtractor,
        max_claims_per_doc: int = 10,
        max_input_chars: int = 24000,
    ) -> None:
        self.client = client
        self.fallback = fallback
        self.max_claims_per_doc = max(1, min(20, max_claims_per_doc))
        self.max_input_chars = max_input_chars

    @property
    def name(self) -> str:
        provider = getattr(self.client, "provider", "gemini")
        return f"{provider}-claim-v1:{self.client.model}"[:200]

    def extract(self, extracted_text: str, *, is_pdf: bool = False) -> list[ExtractedClaim]:
        cutoff = _references_cutoff(extracted_text)
        body_text = extracted_text[:cutoff].strip() or extracted_text.strip()
        if not body_text:
            return []

        sentence_spans = [
            (s, e)
            for (s, e) in split_sentences_with_spans(extracted_text)
            if e <= cutoff
        ] or split_sentences_with_spans(extracted_text)

        excerpt = body_text[: self.max_input_chars]
        system_instruction = (
            "You are a precise scientific research editor. "
            "Extract the most important, verifiable, atomic factual claims or empirical findings from the paper.\n"
            "Rules:\n"
            "- Write each `claim` in the SAME language as the paper (Russian for Russian papers, English for English papers).\n"
            "- Make each `claim` concise, clear, complete, and self-contained (one crisp grammatical sentence, 8-22 words).\n"
            "- Never output truncated sentences or mid-phrase fragments.\n"
            "- Remove filler openers like 'Thus,', 'In conclusion,', 'Таким образом,', 'В данной статье...'.\n"
            "- Do NOT duplicate the same idea across abstract, body, and conclusion — merge repeats into ONE crisp claim.\n"
            "- Exclude bibliography, author bios, table/figure captions, study logistics, and vague truisms.\n"
            "- For `source_quote`, copy a short exact verbatim sentence or phrase from the paper that supports the claim.\n"
            "- Set `confidence` between 0.65 and 0.99.\n"
            '- Return ONLY valid JSON matching: {"claims": [{"claim": "...", "source_quote": "...", "confidence": 0.9}]}'
        )
        user_prompt = (
            f"Extract between 3 and {self.max_claims_per_doc} distinct, concise key claims from this paper:\n\n"
            f"{excerpt}"
        )

        try:
            data = self.client.generate_json(
                system_instruction=system_instruction,
                user_prompt=user_prompt,
                response_schema=_CLAIM_RESPONSE_SCHEMA,
                temperature=0.1,
            )
            raw_claims = data.get("claims") or []
        except Exception as exc:
            logger.warning("llm_claim_extraction_failed falling back to local extractor: %s", exc)
            return self.fallback.extract(extracted_text, is_pdf=is_pdf)

        results: list[ExtractedClaim] = []
        seen_tokens: list[set[str]] = []

        for item in raw_claims:
            if not isinstance(item, dict):
                continue
            claim_text = _WHITESPACE_RE.sub(" ", str(item.get("claim", ""))).strip()
            quote_text = str(item.get("source_quote", "")).strip()
            if len(claim_text) < 16:
                continue

            toks = set(tokenize_multilingual(claim_text))
            if any(_token_containment(toks, prev) >= 0.68 for prev in seen_tokens):
                continue
            seen_tokens.append(toks)

            char_start, char_end = _locate_quote_span(extracted_text, quote_text, claim_text, sentence_spans)
            raw_conf = item.get("confidence", 0.85)
            try:
                conf = round(max(0.5, min(0.99, float(raw_conf))), 3)
            except (TypeError, ValueError):
                conf = 0.850

            results.append(
                ExtractedClaim(
                    char_start=char_start,
                    char_end=char_end,
                    page_no=page_number_at(extracted_text, char_start, is_pdf=is_pdf),
                    text=claim_text[:450],
                    confidence=conf,
                    extractor_name=self.name,
                )
            )
            if len(results) >= self.max_claims_per_doc:
                break

        if not results:
            logger.warning("llm_claim_extraction_empty falling back to local extractor")
            return self.fallback.extract(extracted_text, is_pdf=is_pdf)

        results.sort(key=lambda c: c.char_start)
        return results


class GeminiNLIClassifier:
    """Batched 3-way NLI verifier backed by a structured LLM (Groq / OpenRouter / Gemini) with local fallback."""

    def __init__(
        self,
        *,
        client: StructuredLLMClient,
        fallback: NLIClassifier,
        batch_size: int = 12,
        min_verdict_confidence: float = 0.65,
    ) -> None:
        self.client = client
        self.fallback = fallback
        self.batch_size = max(1, min(20, batch_size))
        self.min_verdict_confidence = min_verdict_confidence
        provider = getattr(client, "provider", "gemini")
        self.model_name = f"{provider}-nli-v1:{client.model}"[:200]

    def _classify_chunk(self, pairs: list[tuple[str, str]]) -> list[NLIResult]:
        items_payload = [
            {
                "id": idx,
                "claim": hypothesis[:500],
                "passage": premise[:900],
            }
            for idx, (premise, hypothesis) in enumerate(pairs)
        ]
        system_instruction = (
            "You are a strict scientific Natural Language Inference (NLI) fact-verification judge.\n"
            "For each item with a `claim` and an evidence `passage`, output one label:\n"
            "- `entailment`: the passage DIRECTLY supports, confirms, or provides evidence for the EXACT specific assertion in `claim`.\n"
            "- `contradiction`: the passage DIRECTLY refutes, denies, or reports the opposite effect of the EXACT specific assertion in `claim`.\n"
            "- `neutral`: the passage merely discusses the same broad topic, makes a DIFFERENT/adjacent argument, or lacks direct proof.\n"
            "CRITICAL RULE: Shared topic or shared keywords (e.g. both texts mention AI risks or cognition) is NOT `entailment`! "
            "For example, if `claim` says 'Easy AI answers lower perceived task difficulty' and `passage` says "
            "'Delegating tasks to AI reduces critical thinking', those are DIFFERENT claims on a similar topic -> label MUST be `neutral`.\n"
            "POLARITY RULE: If `claim` asserts a negative effect (e.g. 'X weakens/reduces Y') and `passage` also reports "
            "that negative effect (e.g. 'memory weakens, creativity fails to develop'), they AGREE -> `entailment`, NOT `contradiction`.\n"
            "When in doubt, ALWAYS choose `neutral`.\n"
            '- Return ONLY valid JSON matching: {"verdicts": [{"id": 0, "label": "entailment"|"contradiction"|"neutral", "confidence": 0.85}]}'
        )
        user_prompt = "Classify each (claim, passage) pair:\n" + json.dumps(items_payload, ensure_ascii=False)

        data = self.client.generate_json(
            system_instruction=system_instruction,
            user_prompt=user_prompt,
            response_schema=_NLI_RESPONSE_SCHEMA,
            temperature=0.0,
        )
        verdicts_raw = data.get("verdicts") or []
        by_id: dict[int, tuple[NliLabel, float]] = {}
        for row in verdicts_raw:
            if not isinstance(row, dict) or "id" not in row:
                continue
            try:
                idx = int(row["id"])
                conf = float(row.get("confidence", 0.7))
            except (TypeError, ValueError):
                continue
            raw_lbl = str(row.get("label", "neutral")).strip().lower()
            if raw_lbl not in ("entailment", "contradiction", "neutral"):
                raw_lbl = "neutral"
            lbl: NliLabel = raw_lbl  # type: ignore[assignment]
            conf = round(max(0.0, min(1.0, conf)), 3)
            if lbl != "neutral" and conf < self.min_verdict_confidence:
                lbl = "neutral"
            by_id[idx] = (lbl, conf)

        results: list[NLIResult] = []
        for idx in range(len(pairs)):
            lbl, conf = by_id.get(idx, ("neutral", 0.500))
            rem = round(max(0.0, (1.0 - conf) / 2.0), 3)
            probs: dict[NliLabel, float] = {"entailment": rem, "contradiction": rem, "neutral": rem}
            probs[lbl] = conf
            results.append(
                NLIResult(
                    label=lbl,
                    score=conf,
                    model_name=self.model_name,
                    probabilities=probs,
                )
            )
        return results

    def predict_batch(self, pairs: list[tuple[str, str]]) -> list[NLIResult]:
        if not pairs:
            return []
        out: list[NLIResult] = []
        for start in range(0, len(pairs), self.batch_size):
            chunk = pairs[start : start + self.batch_size]
            try:
                out.extend(self._classify_chunk(chunk))
            except Exception as exc:
                logger.warning("llm_nli_batch_failed falling back to local NLI: %s", exc)
                out.extend(self.fallback.predict_batch(chunk))
        return out
