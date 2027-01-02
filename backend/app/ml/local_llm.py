from __future__ import annotations

import json
import logging
import os
import re
import threading
from pathlib import Path
from typing import Any

from app.ml.claim_extractor import LocalClaimExtractor, _token_containment
from app.ml.embedder import tokenize_multilingual
from app.ml.nli import NLIClassifier
from app.ml.types import ExtractedClaim, NliLabel, NLIResult

logger = logging.getLogger("factmap.local_llm")

_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_WHITESPACE_RE = re.compile(r"\s+")


def _is_russian(text: str) -> bool:
    alpha = sum(1 for ch in text if ch.isalpha())
    if alpha == 0:
        return False
    return (len(_CYRILLIC_RE.findall(text)) / alpha) >= 0.30


def _has_unexpected_cjk(output: str, source: str) -> bool:
    """Guard against occasional CJK code-switching by small multilingual models."""
    return bool(_CJK_RE.search(output)) and not bool(_CJK_RE.search(source))


def _strip_json_fences(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


class LocalLlamaRuntime:
    """Thread-safe wrapper around a local quantized GGUF model via `llama-cpp-python`."""

    def __init__(
        self,
        model_path: str,
        *,
        n_ctx: int = 2048,
        n_threads: int = 0,
    ) -> None:
        from llama_cpp import Llama

        resolved_path = Path(model_path)
        if not resolved_path.is_file():
            raise FileNotFoundError(f"Local GGUF model not found: {resolved_path}")

        threads = n_threads
        if threads <= 0:
            raw = os.environ.get("LOCAL_LLM_THREADS") or os.environ.get("OMP_NUM_THREADS")
            if raw and raw.isdigit() and int(raw) > 0:
                threads = int(raw)
            else:
                threads = max(1, min(4, os.cpu_count() or 2))

        self.model_path = str(resolved_path)
        self.model_label = resolved_path.stem
        self._lock = threading.Lock()
        self._llm = Llama(
            model_path=self.model_path,
            n_ctx=max(1024, n_ctx),
            n_threads=threads,
            n_threads_batch=threads,
            verbose=False,
        )

    def chat_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 96,
        temperature: float = 0.0,
    ) -> dict[str, Any]:
        with self._lock:
            resp = self._llm.create_chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                response_format={"type": "json_object"},
            )
        content = str((resp["choices"][0].get("message") or {}).get("content", ""))
        parsed = json.loads(_strip_json_fences(content))
        if not isinstance(parsed, dict):
            raise ValueError("Local LLM JSON response is not an object")
        return parsed


class LocalLlamaClaimExtractor:
    """Hybrid claim extractor: fast exact-span candidate selection + local LLM concise rewriting.

    Preserves exact `(char_start, char_end, page_no)` grounding in the PDF while turning
    wordy academic sentences into clean, short, self-contained statements.
    """

    def __init__(
        self,
        *,
        runtime: LocalLlamaRuntime,
        base_extractor: LocalClaimExtractor,
        max_claims_per_doc: int = 6,
    ) -> None:
        self.runtime = runtime
        self.base_extractor = base_extractor
        self.max_claims_per_doc = max(1, min(15, max_claims_per_doc))

    @property
    def name(self) -> str:
        return f"local-llm-claim-v1:{self.runtime.model_label}"[:200]

    def _distill_one(self, candidate_text: str) -> str:
        if _is_russian(candidate_text):
            sys_prompt = (
                "You are a concise Russian scientific editor. Rewrite the input excerpt into ONE short, "
                "clear, self-contained factual claim in pure Russian (10-18 words, Cyrillic only, "
                "NEVER use Chinese characters, no introductory phrases like 'Таким образом' or 'Согласно данным').\n"
                'Example input: "Таким образом, исследование показало, что регулярный сон повышает память студентов на 20%."\n'
                'Example output: {"claim": "Регулярный сон повышает показатели памяти у студентов на 20%."}\n'
                'Return ONLY valid JSON: {"claim": "..."}'
            )
        else:
            sys_prompt = (
                "You are a concise scientific editor. Rewrite the input excerpt into ONE short, clear, "
                "self-contained factual claim in English (10-18 words, no filler openers like 'Thus' or 'In conclusion').\n"
                'Example input: "Thus, our experiments demonstrate that dense retrieval increases recall by 18%."\n'
                'Example output: {"claim": "Dense retrieval increases scientific verification recall by 18%."}\n'
                'Return ONLY valid JSON: {"claim": "..."}'
            )

        data = self.runtime.chat_json(
            system_prompt=sys_prompt,
            user_prompt=candidate_text[:600],
            max_tokens=96,
            temperature=0.0,
        )
        rewritten = _WHITESPACE_RE.sub(" ", str(data.get("claim", ""))).strip().strip("«»\"'“”")
        if len(rewritten) < 16 or len(rewritten) > 260:
            return candidate_text
        if _has_unexpected_cjk(rewritten, candidate_text):
            logger.warning("local_llm_claim_cjk_rejected keeping original candidate")
            return candidate_text
        if not rewritten.endswith((".", "!")):
            rewritten = f"{rewritten}."
        return rewritten

    def extract(self, extracted_text: str, *, is_pdf: bool = False) -> list[ExtractedClaim]:
        base_claims = self.base_extractor.extract(extracted_text, is_pdf=is_pdf)
        if not base_claims:
            return []

        # Keep top highest-confidence candidates within local CPU budget, preserving reading order
        if len(base_claims) > self.max_claims_per_doc:
            top = sorted(base_claims, key=lambda c: c.confidence, reverse=True)[: self.max_claims_per_doc]
            top.sort(key=lambda c: c.char_start)
        else:
            top = base_claims

        distilled: list[ExtractedClaim] = []
        seen_tokens: list[set[str]] = []

        for claim in top:
            try:
                clean_text = self._distill_one(claim.text)
            except Exception as exc:
                logger.warning("local_llm_claim_rewrite_failed keeping original: %s", exc)
                clean_text = claim.text

            toks = set(tokenize_multilingual(clean_text))
            if any(_token_containment(toks, prev) >= 0.72 for prev in seen_tokens):
                continue
            seen_tokens.append(toks)

            distilled.append(
                ExtractedClaim(
                    char_start=claim.char_start,
                    char_end=claim.char_end,
                    page_no=claim.page_no,
                    text=clean_text,
                    confidence=claim.confidence,
                    extractor_name=self.name,
                )
            )

        return distilled or base_claims


def calibrate_nli_confidence(label: NliLabel, raw_confidence: float) -> float:
    """Compress chronically overconfident verbalized LLM confidence (VERDI, 2026) into a realistic band."""
    conf = max(0.0, min(1.0, raw_confidence))
    if label == "neutral":
        return round(min(0.84, 0.50 + 0.34 * conf), 3)
    return round(min(0.90, 0.50 + 0.40 * conf), 3)


class LocalLlamaNLIClassifier:
    """Calibrated single-pair 3-way NLI verifier backed by a local quantized GGUF LLM.

    Uses a compact pre-verdict reasoning prompt (`reason` before `label`) tuned on
    `tests/eval_nli_edge_cases.jsonl` to preserve high polarity/scope precision on 3B
    models without prompt-bloat degradation, plus conservative confidence calibration.
    """

    def __init__(
        self,
        *,
        runtime: LocalLlamaRuntime,
        fallback: NLIClassifier,
        min_verdict_confidence: float = 0.70,
    ) -> None:
        self.runtime = runtime
        self.fallback = fallback
        self.min_verdict_confidence = min_verdict_confidence
        self.model_name = f"local-llm-nli-v2:{runtime.model_label}"[:200]

    def _classify_one(self, premise: str, hypothesis: str) -> NLIResult:
        sys_prompt = (
            "You are a strict scientific fact-verification (NLI) judge. Compare whether Passage's author agrees with or opposes Claim.\n"
            "CRITICAL RULES:\n"
            "- POLARITY AGREEMENT: If Claim states a NEGATIVE or NULL effect ('weakens/reduces/harms/almost no effect') and Passage ALSO "
            "reports negative or null effects ('weakens, declines, fails to develop, slows down, statistically insignificant / p>0.05'), "
            "they AGREE -> label MUST be 'entailment', NEVER 'contradiction'!\n"
            "- CONTRADICTION: ONLY if Passage's own conclusion states the OPPOSITE direction (e.g. 'improves/strengthens' vs 'weakens', "
            "or 'our experiment did not confirm X / found opposite'), or gives a direct counterexample to an absolute claim.\n"
            "- NEUTRAL: if Passage discusses a different topic/group, or ONLY states reverse correlation ('people who already have B do more A' "
            "does NOT confirm or refute 'A causes B').\n"
            "Example:\n"
            'Claim: "Хронический недосып ослабляет когнитивные функции человека."\n'
            'Passage: "В этой связи может слабеть память, не развиваться творческое мышление и снижаться внимание."\n'
            'Output: {"reason": "Both state the factor weakens cognitive functions.", "label": "entailment", "confidence": 0.92}\n'
            'Return ONLY valid JSON with keys "reason" (<=12 words), "label" ("entailment"|"contradiction"|"neutral"), "confidence" (0.0-1.0).'
        )

        data = self.runtime.chat_json(
            system_prompt=sys_prompt,
            user_prompt=f"Claim: {hypothesis[:400]}\nPassage: {premise[:750]}",
            max_tokens=72,
            temperature=0.0,
        )
        raw_lbl = str(data.get("label", "neutral")).strip().lower()
        lbl: NliLabel = raw_lbl if raw_lbl in ("entailment", "contradiction", "neutral") else "neutral"  # type: ignore[assignment]
        try:
            raw_conf = max(0.0, min(1.0, float(data.get("confidence", 0.8))))
        except (TypeError, ValueError):
            raw_conf = 0.8

        if lbl != "neutral" and raw_conf < self.min_verdict_confidence:
            lbl = "neutral"

        conf = calibrate_nli_confidence(lbl, raw_conf)
        rem = round(max(0.0, (1.0 - conf) / 2.0), 3)
        probs: dict[NliLabel, float] = {"entailment": rem, "contradiction": rem, "neutral": rem}
        probs[lbl] = conf
        return NLIResult(
            label=lbl,
            score=conf,
            model_name=self.model_name,
            probabilities=probs,
        )

    def predict_batch(self, pairs: list[tuple[str, str]]) -> list[NLIResult]:
        if not pairs:
            return []
        results: list[NLIResult] = []
        for premise, hypothesis in pairs:
            try:
                results.append(self._classify_one(premise, hypothesis))
            except Exception as exc:
                logger.warning("local_llm_nli_failed falling back: %s", exc)
                results.extend(self.fallback.predict_batch([(premise, hypothesis)]))
        return results
