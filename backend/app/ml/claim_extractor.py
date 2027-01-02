from __future__ import annotations

import re
from typing import TYPE_CHECKING

import numpy as np

from app.extraction import page_number_at
from app.ml.chunker import split_sentences_with_spans
from app.ml.embedder import tokenize_multilingual
from app.ml.types import ExtractedClaim

if TYPE_CHECKING:
    from app.ml.embedder import Embedder
    from app.ml.nli import NLIClassifier

_WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё0-9]+")
_CYRILLIC_RE = re.compile(r"[А-Яа-яЁё]")

_REFERENCES_HEADING = re.compile(
    r"(?:^|\n|\f)[ \t]*(?:\d+\.?\s+)?(?:references|bibliography|acknowledg(?:e)?ments?|"
    r"список\s+(?:использованной\s+)?литературы|библиография|литература|благодарности)[ \t]*(?:\n|\f|$)",
    re.IGNORECASE,
)

_CAPTION_PREFIX = re.compile(
    r"^(?:fig(?:ure)?|table|algorithm|listing|рис(?:унок|\.)?|табл(?:ица|\.)?)\s+\d+[:.\-\s]",
    re.IGNORECASE,
)
_CITATION_LINE = re.compile(r"^\[\d+\]\s+|^\d+\.\s+[A-ZА-ЯЁ][a-zа-яё]+,\s+[A-ZА-ЯЁ]\.")
_URL_OR_EMAIL = re.compile(r"(?:https?://|www\.|[\w.+-]+@[\w-]+\.[\w.-]+)", re.IGNORECASE)

_REDUNDANT_OPENER = re.compile(
    r"^(?:таким\s+образом|в\s+заключение|итак|следовательно|подводя\s+итог|резюмируя|"
    r"in\s+conclusion|in\s+summary|to\s+summarize|therefore|thus|consequently)[,:\s]",
    re.IGNORECASE,
)

_DANGLING_ANAPHORA = re.compile(
    r"^(?:это|этот|эта|эти|он|она|оно|они|его|её|ее|их|такой|такая|такое|такие|"
    r"данный|данная|данное|данные|подобный|подобная|подобное|подобные|"
    r"при\s+этом|в\s+этой\s+связи|в\s+данном\s+случае|"
    r"this|these|that|those|it|they|their|such)\b",
    re.IGNORECASE,
)

_FINDING_VERBS = re.compile(
    r"\b(?:show|shows|showed|shown|demonstrate|demonstrates|demonstrated|find|finds|found|"
    r"indicate|indicates|indicated|suggest|suggests|suggested|confirm|confirms|confirmed|"
    r"contradict|contradicts|contradicted|refute|refutes|refuted|outperform|outperforms|outperformed|"
    r"improve|improves|improved|reduce|reduces|reduced|decrease|decreases|decreased|"
    r"increase|increases|increased|lower|lowers|lowered|suppress|suppresses|suppressed|"
    r"achieve|achieves|achieved|correlate|correlates|correlated|cause|causes|caused|"
    r"lead|leads|led|result|results|resulted|prevent|prevents|inhibit|inhibits|inhibited|"
    r"activate|activates|activation|associated|exceed|exceeds|yield|yields|produce|produces|"
    r"enable|enables|reveal|reveals|revealed|exhibit|exhibits|hallucinate|hallucinates|"
    r"account|accounts|preserve|preserving|eliminate|eliminates|eliminated|fail|fails|failed|"
    r"treat|treats|link|links|tie|ties|stay|stays|remain|remains|require|requires|required|depend|depends|"
    r"показывает|показывают|показал[аои]?|демонстриру(?:ет|ют)|подтвержда(?:ет|ют)|подтвердил[аои]?|"
    r"опроверга(?:ет|ют)|опроверг(?:ла|ли)?|противореч(?:ит|ат)|повыша(?:ет|ют)|повысил[аои]?|"
    r"снижа(?:ет|ют)|снизил[аои]?|увеличива(?:ет|ют)|уменьша(?:ет|ют)|улучша(?:ет|ют)|ухудша(?:ет|ют)|"
    r"привод(?:ит|ят)|вызыва(?:ет|ют)|коррелиру(?:ет|ют)|связан[аоы]?|ускоря(?:ет|ют)|замедля(?:ет|ют)|"
    r"сокраща(?:ет|ют)|способству(?:ет|ют)|препятству(?:ет|ют)|обеспечива(?:ет|ют)|доказыва(?:ет|ют)|"
    r"свидетельству(?:ет|ют)|выявлен[аоы]?|установлен[аоы]?|превосход(?:ит|ят)|ослабля(?:ет|ют)|растёт|растет|падает)\b",
    re.IGNORECASE,
)

_CONTRAST_OR_NEGATION = re.compile(
    r"\b(?:did not|does not|do not|were not|was not|cannot|no statistically significant|"
    r"however|in contrast|by contrast|conversely|whereas|unlike|"
    r"однако|напротив|в отличие от|вопреки|отсутству(?:ет|ют)|статистически\s+незначим\w*|"
    r"не\s+(?:повыша|снижа|увеличива|уменьша|улучша|ухудша|подтвержда|влия|привод|выявлен|обнаружен|наблюда|достига|обеспечива)\w*)\b",
    re.IGNORECASE,
)

_QUANT_CUES = re.compile(
    r"(?:\b\d+(?:[.,]\d+)?\s*%|\b\d+(?:\.\d+)?x\b|\bв\s+\d+(?:[.,]\d+)?\s+раз\w*|\bp\s*[<≤=]\s*0?[.,]\d+|"
    r"\b(?:f1|accuracy|precision|recall|auc|bleu|rouge|mmhg|latency|throughput)\b|"
    r"\b(?:higher|lower|faster|slower|better|worse|larger|smaller|significant(?:ly)?|statistically|"
    r"выше|ниже|больше|меньше|быстрее|медленнее|значимо|достоверно|статистически|корреляц\w*)\b)",
    re.IGNORECASE,
)

_META_DISCOURSE = re.compile(
    r"(?:\b(?:in this (?:paper|section|work|study|chapter) we (?:organize|structure|present an overview|outline|introduce)|"
    r"the rest of (?:this|the) paper is organized|"
    r"section \d+ (?:discusses|describes|presents|reviews)|"
    r"as shown in (?:fig|figure|table)|"
    r"see appendix|code (?:and weights )?(?:is|are) available at|"
    r"correspondence (?:and reprint requests )?should be addressed|"
    r"в\s+(?:данной|настоящей)\s+(?:статье|работе)\s+(?:рассматрива|анализиру|представлен|описан)\w*|"
    r"целью\s+(?:настоящего\s+)?(?:исследования|работы)\s+является|"
    r"ключевые\s+слова|аннотация)\b|"
    r"\b(?:acknowledg(?:e)?ments?|источник)\s*:|"
    r"\bжурнал\s+[«\"'])",
    re.IGNORECASE,
)

_METHOD_SETUP = re.compile(
    r"\b(?:were recruited|were housed|were collected|were measured|were implemented|"
    r"were exported|were split|were trained on a single|was downloaded|was funded|"
    r"completed a \d+-week|questionnaire|ad libitum|standard laboratory chow|"
    r"выборка\s+составила|анкетирование\s+проводилось|были\s+опрошены|"
    r"обработка\s+данных\s+выполнялась|период\s+исследования\s+охватывал)\b",
    re.IGNORECASE,
)

_POSITIVE_PROTOTYPES_EN = [
    "Experimental results demonstrate that the proposed method significantly improves accuracy over the baseline.",
    "Clinical evidence indicates that inhibiting this pathway reduces tumor growth in patients.",
    "Dense retrieval finds candidate passages before a classifier determines entailment or contradiction.",
    "Our evaluation confirms that domain-specific pretraining outperforms general language models on scientific text.",
]

_NEGATIVE_PROTOTYPES_EN = [
    "The remainder of this paper is organized as follows in Sections 2 through 5.",
    "Acknowledgements: This research was partially supported by a national science grant.",
    "Figure 3 illustrates the overall workflow and system interface.",
    "Correspondence and reprint requests should be addressed to the department email.",
]

_POSITIVE_PROTOTYPES_RU = [
    "Результаты исследования показывают, что предложенный метод статистически значимо повышает точность анализа.",
    "Эмпирические данные подтверждают, что высокая зависимость от инструментов ИИ снижает навыки критического мышления.",
    "Гибридный формат работы увеличивает удержание специалистов и снижает уровень профессионального выгорания.",
    "Эксперимент доказывает, что использование внешней памяти ослабляет самостоятельное запоминание информации.",
]

_NEGATIVE_PROTOTYPES_RU = [
    "В данной статье рассматривается обзор существующих подходов и структура работы по разделам.",
    "Благодарности: исследование выполнено при финансовой поддержке научного фонда.",
    "На рисунке 2 представлена общая схема архитектуры системы и пользовательского интерфейса.",
    "Ключевые слова: машинное обучение, анализ данных, цифровые технологии, образование.",
]

_CLAIM_NLI_HYPOTHESIS = "This sentence states a scientific claim, factual assertion, or empirical finding."


def _references_cutoff(text: str) -> int:
    """Return char offset where References/Bibliography starts (only in last 50% of doc)."""
    half = len(text) // 2
    for match in _REFERENCES_HEADING.finditer(text):
        if match.start() >= half:
            return match.start()
    return len(text)


def _is_candidate_sentence(sentence: str) -> bool:
    stripped = sentence.strip()
    if len(stripped) < 28 or len(stripped) > 450:
        return False
    words = _WORD_RE.findall(stripped)
    if len(words) < 5:
        return False
    if stripped.endswith("?"):
        return False
    # Skip mid-sentence fragments cut off by PDF page breaks (must end with a complete sentence)
    if not re.search(r"[.!][\"'”’»)\]]*$", stripped):
        return False
    if _CAPTION_PREFIX.match(stripped) or _CITATION_LINE.match(stripped):
        return False
    # Skip mostly uppercase headings or symbol/number tables
    alpha = [ch for ch in stripped if ch.isalpha()]
    if len(alpha) < 20:
        return False
    upper_ratio = sum(1 for ch in alpha if ch.isupper()) / len(alpha)
    if upper_ratio > 0.45:
        return False
    if _URL_OR_EMAIL.search(stripped) and len(words) < 12:
        return False
    return True


def _linguistic_score(sentence: str) -> float:
    score = 0.25
    if _FINDING_VERBS.search(sentence):
        score += 0.32
    if _CONTRAST_OR_NEGATION.search(sentence):
        score += 0.14
    if _QUANT_CUES.search(sentence):
        score += 0.18
    words = len(_WORD_RE.findall(sentence))
    if 8 <= words <= 34:
        score += 0.10
    elif 35 <= words <= 48:
        score += 0.04
    elif words > 55:
        score -= 0.14
    if _REDUNDANT_OPENER.match(sentence.strip()):
        score -= 0.08
    if _DANGLING_ANAPHORA.match(sentence.strip()):
        score -= 0.25
    if _META_DISCOURSE.search(sentence):
        score -= 0.45
    if _METHOD_SETUP.search(sentence):
        score -= 0.35
    if sentence.rstrip().endswith("."):
        score += 0.05
    return max(0.0, min(1.0, score))


def _token_containment(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    smaller = min(len(tokens_a), len(tokens_b))
    return len(tokens_a & tokens_b) / smaller


class LocalClaimExtractor:
    """Local scientific claim extractor with exact character-span guarantees.

    Two modes:
    - `hybrid` (default): combines scientific linguistic signals with semantic
      similarity to EN/RU claim vs. non-claim prototypes using the loaded Embedder
      (zero extra model weights in RAM), followed by near-duplicate removal.
    - `nli`: scores each candidate sentence with the loaded NLIClassifier
      against a claim-worthiness hypothesis.
    """

    def __init__(
        self,
        *,
        mode: str = "hybrid",
        threshold: float = 0.42,
        max_claims_per_doc: int = 12,
        dedup_sim_threshold: float = 0.85,
        dedup_lexical_threshold: float = 0.62,
        embedder: Embedder | None = None,
        nli_classifier: NLIClassifier | None = None,
    ) -> None:
        self.mode = mode
        self.threshold = threshold
        self.max_claims_per_doc = max_claims_per_doc
        self.dedup_sim_threshold = dedup_sim_threshold
        self.dedup_lexical_threshold = dedup_lexical_threshold
        self.embedder = embedder
        self.nli_classifier = nli_classifier
        self._protos: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    @property
    def name(self) -> str:
        if self.mode == "nli" and self.nli_classifier is not None:
            return f"local-nli-claim-v1:{self.nli_classifier.model_name}"[:200]
        if self.embedder is not None:
            return f"local-hybrid-claim-v1:{self.embedder.model_name}"[:200]
        return "local-linguistic-claim-v1"

    def _get_prototypes(self, lang: str) -> tuple[np.ndarray, np.ndarray]:
        assert self.embedder is not None
        if lang not in self._protos:
            pos_texts = _POSITIVE_PROTOTYPES_RU if lang == "ru" else _POSITIVE_PROTOTYPES_EN
            neg_texts = _NEGATIVE_PROTOTYPES_RU if lang == "ru" else _NEGATIVE_PROTOTYPES_EN
            pos = self.embedder.encode_passages(pos_texts).mean(axis=0)
            pos /= np.linalg.norm(pos) + 1e-12
            neg = self.embedder.encode_passages(neg_texts).mean(axis=0)
            neg /= np.linalg.norm(neg) + 1e-12
            self._protos[lang] = (pos, neg)
        return self._protos[lang]

    def _prototype_margin(self, texts: list[str]) -> tuple[list[float], np.ndarray]:
        assert self.embedder is not None
        sample = " ".join(texts[:10])
        cyrillic_chars = len(_CYRILLIC_RE.findall(sample))
        alpha_chars = sum(1 for ch in sample if ch.isalpha())
        lang = "ru" if alpha_chars > 0 and (cyrillic_chars / alpha_chars) >= 0.35 else "en"
        pos_proto, neg_proto = self._get_prototypes(lang)

        vecs = self.embedder.encode_passages(texts)
        pos_sim = vecs @ pos_proto
        neg_sim = vecs @ neg_proto
        # Map similarity margin roughly from [-0.25, +0.25] into [0, 1]
        margins = 0.5 + 2.0 * (pos_sim - neg_sim)
        return [float(max(0.0, min(1.0, m))) for m in margins], vecs

    def _deduplicate_and_cap(
        self,
        selected: list[tuple[int, int, str, float, np.ndarray | None]],
    ) -> list[tuple[int, int, str, float]]:
        # Rank highest-scoring claims first so clean statements beat repetitive conclusion summaries
        ranked = sorted(selected, key=lambda item: item[3], reverse=True)
        kept: list[tuple[int, int, str, float, set[str], np.ndarray | None]] = []

        for s, e, text, score, vec in ranked:
            toks = set(tokenize_multilingual(text))
            is_dup = False
            for _, _, _, _, prev_toks, prev_vec in kept:
                if _token_containment(toks, prev_toks) >= self.dedup_lexical_threshold:
                    is_dup = True
                    break
                if vec is not None and prev_vec is not None:
                    sim = float(np.dot(vec, prev_vec))
                    if sim >= self.dedup_sim_threshold:
                        is_dup = True
                        break
            if is_dup:
                continue
            kept.append((s, e, text, score, toks, vec))
            if len(kept) >= self.max_claims_per_doc:
                break

        # Restore original document reading order
        kept.sort(key=lambda item: item[0])
        return [(s, e, text, score) for s, e, text, score, _, _ in kept]

    def extract(self, extracted_text: str, *, is_pdf: bool = False) -> list[ExtractedClaim]:
        cutoff = _references_cutoff(extracted_text)
        all_spans = [
            (s, e)
            for (s, e) in split_sentences_with_spans(extracted_text)
            if e <= cutoff
        ]
        if not all_spans:
            all_spans = split_sentences_with_spans(extracted_text)
        if not all_spans:
            return []

        candidates: list[tuple[int, int, str]] = []
        for idx, (s, e) in enumerate(all_spans):
            sent = extracted_text[s:e]
            if not _is_candidate_sentence(sent):
                continue
            if _DANGLING_ANAPHORA.match(sent.strip()) and idx > 0:
                prev_s, prev_e = all_spans[idx - 1]
                gap = extracted_text[prev_e:s]
                prev_sent = extracted_text[prev_s:prev_e]
                if (
                    "\f" not in gap
                    and "\n\n" not in gap
                    and (e - prev_s) <= 420
                    and _is_candidate_sentence(prev_sent)
                    and not _META_DISCOURSE.search(prev_sent)
                    and not _DANGLING_ANAPHORA.match(prev_sent.strip())
                ):
                    candidates.append((prev_s, e, extracted_text[prev_s:e]))
                    continue
            candidates.append((s, e, sent))
        if not candidates:
            # Guarantee >=1 claim on valid short scientific samples (US-03)
            s, e = max(all_spans, key=lambda pair: pair[1] - pair[0])
            return [
                ExtractedClaim(
                    char_start=s,
                    char_end=e,
                    page_no=page_number_at(extracted_text, s, is_pdf=is_pdf),
                    text=extracted_text[s:e],
                    confidence=0.500,
                    extractor_name=self.name,
                )
            ]

        cand_texts = [t for _, _, t in candidates]
        ling_scores = [_linguistic_score(t) for t in cand_texts]
        cand_vecs: np.ndarray | None = None

        if self.mode == "nli" and self.nli_classifier is not None:
            nli_results = self.nli_classifier.predict_batch([(t, _CLAIM_NLI_HYPOTHESIS) for t in cand_texts])
            ml_scores = [res.probabilities["entailment"] for res in nli_results]
            final_scores = [round(0.40 * ls + 0.60 * ms, 3) for ls, ms in zip(ling_scores, ml_scores, strict=True)]
        elif self.embedder is not None:
            proto_scores, cand_vecs = self._prototype_margin(cand_texts)
            final_scores = [round(0.60 * ls + 0.40 * ps, 3) for ls, ps in zip(ling_scores, proto_scores, strict=True)]
        else:
            final_scores = [round(ls, 3) for ls in ling_scores]

        scored: list[tuple[int, int, str, float, np.ndarray | None]] = [
            (
                s,
                e,
                t,
                max(0.0, min(1.0, sc)),
                cand_vecs[idx] if cand_vecs is not None else None,
            )
            for idx, ((s, e, t), sc) in enumerate(zip(candidates, final_scores, strict=True))
        ]

        selected = [item for item in scored if item[3] >= self.threshold]
        if not selected:
            # Always keep the single strongest candidate if document is non-empty
            selected = [max(scored, key=lambda item: item[3])]

        deduped = self._deduplicate_and_cap(selected)

        return [
            ExtractedClaim(
                char_start=s,
                char_end=e,
                page_no=page_number_at(extracted_text, s, is_pdf=is_pdf),
                text=t,
                confidence=round(sc, 3),
                extractor_name=self.name,
            )
            for s, e, t, sc in deduped
        ]
