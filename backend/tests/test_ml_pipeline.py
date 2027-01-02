from pathlib import Path

from app.extraction import PAGE_SEPARATOR
from app.ml.benchmark import evaluate_model_pair, fit_class_weights, load_jsonl_dataset
from app.ml.chunker import split_passages, split_sentences_with_spans
from app.ml.claim_extractor import LocalClaimExtractor
from app.ml.embedder import StubEmbedder
from app.ml.eval_claims import evaluate_extractor, load_claim_eval_dataset, span_iou
from app.ml.nli import _normalize_label, apply_class_weights


def test_sentence_splitter_handles_scientific_abbreviations_and_exact_spans():
    text = (
        "SciBERT (e.g. Beltagy et al. 2019) achieves 0.85 F1 on scientific tasks. "
        "See Fig. 2 for details.\n\n"
        "In contrast, baseline BERT does not reach 0.80 F1."
    )
    spans = split_sentences_with_spans(text)
    assert len(spans) == 3
    for start, end in spans:
        assert text[start:end] == text[start:end].strip()
        assert end > start
    assert "e.g. Beltagy et al. 2019" in text[spans[0][0] : spans[0][1]]
    assert "Fig. 2" in text[spans[1][0] : spans[1][1]]


def test_passage_splitter_respects_pdf_pages_and_exact_slices():
    page1 = "First study demonstrates a 15% improvement on SciFact. Retrieval recall improves accuracy."
    page2 = "Second page confirms contradiction detection works on CPU. Latency remains below 5 minutes."
    combined = page1 + PAGE_SEPARATOR + page2

    passages = split_passages(combined, is_pdf=True, target_chars=500)
    assert len(passages) == 2
    assert passages[0].page_no == 1
    assert passages[1].page_no == 2
    for p in passages:
        assert combined[p.char_start : p.char_end] == p.text
        assert PAGE_SEPARATOR not in p.text


def test_claim_extractor_filters_references_and_preserves_exact_spans():
    text = (
        "INTRODUCTION\n\n"
        "The rest of this paper is organized as follows in Sections 2 through 4. "
        "Our experiments demonstrate that dense retrieval significantly improves verification recall by 18%. "
        "Figure 1: System architecture overview.\n\n"
        "What happens when evidence is missing? "
        "In addition, NLI classification confirms that domain pretraining reduces contradiction errors.\n\n"
        "References\n"
        "[1] Wadden et al. Fact or Fiction: Verifying Scientific Claims. EMNLP 2020."
    )
    extractor = LocalClaimExtractor(mode="hybrid", embedder=StubEmbedder())
    claims = extractor.extract(text, is_pdf=False)
    assert len(claims) >= 2
    for c in claims:
        assert text[c.char_start : c.char_end] == c.text
        assert 0.0 <= c.confidence <= 1.0
        assert "Wadden et al." not in c.text
        assert not c.text.endswith("?")
        assert not c.text.startswith("Figure 1:")


def test_nli_label_normalization_covers_common_hf_models():
    assert _normalize_label("ENTAILMENT") == "entailment"
    assert _normalize_label("SUPPORTS") == "entailment"
    assert _normalize_label("contradiction") == "contradiction"
    assert _normalize_label("REFUTES") == "contradiction"
    assert _normalize_label("NEUTRAL") == "neutral"
    assert _normalize_label("NOT_ENOUGH_INFO") == "neutral"


def test_benchmark_runs_cleanly_on_bundled_sample_with_stub():
    sample_path = Path(__file__).resolve().parent / "eval_scientific_sample.jsonl"
    dataset = load_jsonl_dataset(sample_path)
    assert len(dataset.nli_pairs) == 30
    row, report = evaluate_model_pair("stub", "stub-bow-v1", "stub-overlap-v1", dataset)
    assert 0.0 <= row.macro_f1 <= 1.0
    assert 0.0 <= row.recall_at_5 <= 1.0
    assert "entailment" in report


def test_class_weight_calibration_promotes_underpredicted_entailment():
    raw = {"entailment": 0.32, "contradiction": 0.08, "neutral": 0.60}
    lbl_raw, _, _ = apply_class_weights(raw, (1.0, 1.0, 1.0))
    assert lbl_raw == "neutral"

    lbl_cal, score_cal, probs_cal = apply_class_weights(raw, (3.0, 1.0, 1.0))
    assert lbl_cal == "entailment"
    assert abs(sum(probs_cal.values()) - 1.0) < 1e-6
    assert 0.0 <= score_cal <= 1.0

    fitted = fit_class_weights(
        [
            {"entailment": 0.30, "contradiction": 0.05, "neutral": 0.65},
            {"entailment": 0.05, "contradiction": 0.80, "neutral": 0.15},
            {"entailment": 0.05, "contradiction": 0.05, "neutral": 0.90},
        ],
        ["entailment", "contradiction", "neutral"],
    )
    assert fitted[0] > 1.0


def test_claim_span_eval_meets_us03_gate_offline():
    assert span_iou((0, 10), (5, 15)) == 5 / 15
    assert span_iou((0, 10), (0, 10)) == 1.0
    assert span_iou((0, 10), (20, 30)) == 0.0

    eval_path = Path(__file__).resolve().parent / "eval_claim_spans.jsonl"
    docs = load_claim_eval_dataset(eval_path)
    assert sum(d.total_sentences for d in docs) >= 30

    extractor = LocalClaimExtractor(mode="hybrid", threshold=0.55, embedder=None)
    row = evaluate_extractor("local-linguistic", lambda t: [(c.char_start, c.char_end) for c in extractor.extract(t)], docs)
    assert row.us03_pass is True
    assert row.span_detection_rate >= 0.70
    assert row.mean_matched_iou >= 0.90


def test_russian_pipeline_extracts_claims_and_detects_entailment_and_contradiction():
    from app.ml.nli import StubNLIClassifier

    ru_text = (
        "Аннотация. В данной статье рассматривается удалённая работа.\n"
        "Источник: адаптация научных публикаций (КиберЛенинка), 2024.\n\n"
        "Результаты исследования показывают, что удалённая работа повышает продуктивность разработчиков на 16%. "
        "Гибридный формат занятости повышает удержание персонала в IT-компаниях на 27%.\n\n"
        "Список литературы\n"
        "[1] Соколов И. А. Эффективность дистанционной занятости. 2024."
    )
    spans = split_sentences_with_spans(ru_text)
    assert len(spans) >= 4

    extractor = LocalClaimExtractor(mode="hybrid", threshold=0.55, embedder=StubEmbedder())
    claims = extractor.extract(ru_text, is_pdf=False)
    assert len(claims) >= 2
    for c in claims:
        assert ru_text[c.char_start : c.char_end] == c.text
        assert "Источник:" not in c.text
        assert "Соколов" not in c.text

    nli = StubNLIClassifier()
    preds = nli.predict_batch(
        [
            (
                "Наши расчёты подтверждают, что гибридный формат занятости повышает удержание персонала в IT-компаниях на 25%.",
                "Гибридный формат занятости повышает удержание персонала в IT-компаниях на 27%.",
            ),
            (
                "Удалённая работа не повышает продуктивность разработчиков в кросс-функциональных командах.",
                "Удалённая работа повышает продуктивность разработчиков на 16%.",
            ),
        ]
    )
    assert preds[0].label == "entailment"
    assert preds[1].label == "contradiction"


def test_clean_pdf_page_text_fixes_russian_hyphenation_and_keeps_references():
    from app.extraction import clean_pdf_page_text

    raw = (
        "Постоянная подключенность к циф- ровым технологиям и нейро- сеть ослабляет\n"
        "когнитивные навыки, а ин-\nтеллектом и ин- струментов ИИ управляет высо- козначимый эффект.\n"
        "Онлайн-обучение и аудио- и видеофайлы остаются без изменений.\n\n"
        "Список литературы\n"
        "[1] Иванов И. И. Когнитивная нагрузка. 2025."
    )
    cleaned = clean_pdf_page_text(raw)
    assert "цифровым" in cleaned
    assert "нейросеть" in cleaned
    assert "интеллектом" in cleaned
    assert "инструментов" in cleaned
    assert "высокозначимый" in cleaned
    assert "Онлайн-обучение" in cleaned
    assert "аудио- и видеофайлы" in cleaned
    assert "\nСписок литературы\n" in cleaned


def test_claim_extractor_deduplicates_abstract_and_conclusion_repeats():
    text = (
        "Постоянная подключенность к цифровым технологиям и тесное партнерство с умными устройствами "
        "не обеспечивают усиление умственных способностей индивида, напротив, нейросеть ослабляет когнитивные навыки.\n\n"
        "Легкость получения информации при общении с искусственным интеллектом снижает субъективную сложность задачи.\n\n"
        "Таким образом, партнерство с умным устройством не обеспечивает усиление умственных способностей индивида, "
        "напротив, нейросеть снижает его когнитивные навыки."
    )
    extractor = LocalClaimExtractor(mode="hybrid", threshold=0.42, embedder=StubEmbedder())
    claims = extractor.extract(text, is_pdf=False)
    assert len(claims) == 2
    assert all(not c.text.startswith("Таким образом") for c in claims)


def test_nli_confidence_floor_downgrades_uncertain_verdicts_to_neutral():
    uncertain = {"entailment": 0.44, "contradiction": 0.31, "neutral": 0.25}
    lbl, _, _ = apply_class_weights(uncertain, (1.0, 1.0, 1.0), min_verdict_confidence=0.62)
    assert lbl == "neutral"

    confident = {"entailment": 0.78, "contradiction": 0.10, "neutral": 0.12}
    lbl2, score2, _ = apply_class_weights(confident, (1.0, 1.0, 1.0), min_verdict_confidence=0.62)
    assert lbl2 == "entailment"
    assert score2 == 0.78


def test_gemini_claim_extractor_distills_claims_grounds_spans_and_falls_back():
    from app.ml.gemini import GeminiClaimExtractor

    class _StubGeminiClient:
        model = "gemini-2.5-flash"

        def __init__(self, payload: dict | None = None, should_fail: bool = False) -> None:
            self._payload = payload
            self._should_fail = should_fail

        def generate_json(self, **_kwargs):
            if self._should_fail:
                raise RuntimeError("429 quota exceeded")
            assert self._payload is not None
            return self._payload

    doc_text = (
        "Постоянная подключенность к цифровым технологиям и эффект внешней памяти не обеспечивают "
        "усиление умственных способностей индивида, напротив, нейросеть ослабляет когнитивные навыки.\n\n"
        "Легкость получения ответов от ИИ снижает субъективную оценку сложности познавательной задачи."
    )
    local_fb = LocalClaimExtractor(mode="hybrid", threshold=0.42, embedder=StubEmbedder())

    ok_client = _StubGeminiClient(
        payload={
            "claims": [
                {
                    "claim": "Постоянное использование нейросетей ослабляет когнитивные навыки.",
                    "source_quote": "нейросеть ослабляет когнитивные навыки.",
                    "confidence": 0.91,
                },
                {
                    "claim": "Легкость ответов от ИИ снижает субъективную сложность задачи.",
                    "source_quote": "Легкость получения ответов от ИИ снижает субъективную оценку сложности познавательной задачи.",
                    "confidence": 0.86,
                },
            ]
        }
    )
    extractor = GeminiClaimExtractor(client=ok_client, fallback=local_fb, max_claims_per_doc=8)  # type: ignore[arg-type]
    claims = extractor.extract(doc_text, is_pdf=False)
    assert len(claims) == 2
    assert claims[0].text == "Постоянное использование нейросетей ослабляет когнитивные навыки."
    assert claims[0].extractor_name == "gemini-claim-v1:gemini-2.5-flash"
    assert doc_text[claims[0].char_start : claims[0].char_end] == "нейросеть ослабляет когнитивные навыки."

    # On API error, seamlessly falls back to local extractor
    failing = GeminiClaimExtractor(client=_StubGeminiClient(should_fail=True), fallback=local_fb)  # type: ignore[arg-type]
    fb_claims = failing.extract(doc_text, is_pdf=False)
    assert len(fb_claims) >= 1
    assert fb_claims[0].extractor_name.startswith("local-")


def test_gemini_nli_classifier_batches_applies_confidence_floor_and_falls_back():
    from app.ml.gemini import GeminiNLIClassifier
    from app.ml.nli import StubNLIClassifier

    class _StubGeminiClient:
        model = "gemini-2.5-flash"

        def __init__(self, verdicts: list[dict] | None = None, should_fail: bool = False) -> None:
            self._verdicts = verdicts or []
            self._should_fail = should_fail

        def generate_json(self, **_kwargs):
            if self._should_fail:
                raise RuntimeError("503 unavailable")
            return {"verdicts": self._verdicts}

    pairs = [
        ("Passage A confirms AI tools reduce critical thinking.", "AI tools weaken critical thinking."),
        ("Passage B reports the opposite: AI tools improve analytical depth.", "AI tools weaken critical thinking."),
        ("Passage C mentions smartphones casually.", "AI tools weaken critical thinking."),
    ]
    client = _StubGeminiClient(
        verdicts=[
            {"id": 0, "label": "entailment", "confidence": 0.92},
            {"id": 1, "label": "contradiction", "confidence": 0.88},
            {"id": 2, "label": "entailment", "confidence": 0.48},  # below 0.65 floor -> neutral
        ]
    )
    verifier = GeminiNLIClassifier(
        client=client,  # type: ignore[arg-type]
        fallback=StubNLIClassifier(),
        min_verdict_confidence=0.65,
    )
    preds = verifier.predict_batch(pairs)
    assert [p.label for p in preds] == ["entailment", "contradiction", "neutral"]
    assert preds[0].model_name == "gemini-nli-v1:gemini-2.5-flash"

    # Fallback works cleanly when Gemini throws
    fb_verifier = GeminiNLIClassifier(
        client=_StubGeminiClient(should_fail=True),  # type: ignore[arg-type]
        fallback=StubNLIClassifier(),
    )
    fb_preds = fb_verifier.predict_batch(pairs)
    assert len(fb_preds) == 3
    assert fb_preds[0].model_name == "stub-overlap-v1"


def test_claim_extractor_rejects_truncated_pdf_fragments_and_supports_groq_provider():
    from app.ml.gemini import GeminiClaimExtractor, GeminiNLIClassifier
    from app.ml.nli import StubNLIClassifier

    text = (
        "В результате постоянно растет влияние объективированного уровня духовной сферы, который во все большей мере\n\n"
        "Легкость получения информации при общении с искусственным интеллектом снижает субъективную сложность задачи."
    )
    extractor = LocalClaimExtractor(mode="hybrid", threshold=0.42, embedder=StubEmbedder())
    claims = extractor.extract(text, is_pdf=True)
    assert len(claims) == 1
    assert claims[0].text.endswith(".")

    class _StubGroqClient:
        provider = "groq"
        model = "llama-3.3-70b-versatile"

        def generate_json(self, **_kwargs):
            return {"verdicts": [{"id": 0, "label": "neutral", "confidence": 0.91}]}

    groq_ext = GeminiClaimExtractor(client=_StubGroqClient(), fallback=extractor)  # type: ignore[arg-type]
    groq_nli = GeminiNLIClassifier(client=_StubGroqClient(), fallback=StubNLIClassifier())  # type: ignore[arg-type]
    assert groq_ext.name == "groq-claim-v1:llama-3.3-70b-versatile"
    assert groq_nli.model_name == "groq-nli-v1:llama-3.3-70b-versatile"
    assert groq_nli.predict_batch([("p", "h")])[0].label == "neutral"


def test_anaphora_claim_expands_to_include_subject_and_pdf_passages_drop_broken_tails():
    # 1. Dangling "Это..." claim pulls in its preceding same-paragraph sentence so subject is clear
    doc_text = (
        "ИИ-ассистенты берут на себя рутинный поиск и первичный анализ данных. "
        "Это приводит к когнитивной разгрузке, освобождая ресурсы мозга для более творческих задач."
    )
    extractor = LocalClaimExtractor(mode="hybrid", threshold=0.42, embedder=StubEmbedder())
    claims = extractor.extract(doc_text, is_pdf=False)
    assert len(claims) == 1
    assert claims[0].text.startswith("ИИ-ассистенты берут на себя")
    assert "когнитивной разгрузке" in claims[0].text
    assert doc_text[claims[0].char_start : claims[0].char_end] == claims[0].text

    # 2. Truncated mid-sentence fragment at PDF page break is dropped from evidence passages
    pdf_text = (
        "Первое полноценное предложение подтверждает рост когнитивной нагрузки при работе с ИИ. "
        "Происходит замещение собственных когнитивных усилий алгоритмизированными решениями ИИ или же искусственная нейронная"
        + PAGE_SEPARATOR
        + "сеть берет на себя часть анализа. Второе полное предложение описывает снижение критического мышления."
    )
    passages = split_passages(pdf_text, is_pdf=True, target_chars=420)
    assert len(passages) == 2
    assert "искусственная нейронная" not in passages[0].text
    assert passages[0].text.endswith(".")
    assert not passages[1].text.startswith("сеть ")
    for p in passages:
        assert pdf_text[p.char_start : p.char_end] == p.text


def test_local_llama_claim_extractor_rewrites_guards_cjk_and_preserves_spans():
    from app.ml.local_llm import LocalLlamaClaimExtractor, _has_unexpected_cjk

    assert _has_unexpected_cjk("Нейросеть ослабляет 能力 человека.", "Нейросеть ослабляет навыки.") is True
    assert _has_unexpected_cjk("Нейросеть ослабляет когнитивные навыки.", "Нейросеть ослабляет навыки.") is False

    class _StubRuntime:
        model_label = "qwen2.5-3b-instruct-q4_k_m"

        def __init__(self, responses: list[dict | Exception]) -> None:
            self._responses = list(responses)
            self._idx = 0

        def chat_json(self, **_kwargs):
            item = self._responses[min(self._idx, len(self._responses) - 1)]
            self._idx += 1
            if isinstance(item, Exception):
                raise item
            return item

    doc_text = (
        "Таким образом, постоянная подключенность к цифровым технологиям не обеспечивает усиление "
        "умственных способностей индивида, напротив, нейросеть ослабляет когнитивные навыки.\n\n"
        "Легкость получения ответов от ИИ снижает субъективную сложность познавательной задачи."
    )
    base = LocalClaimExtractor(mode="hybrid", threshold=0.42, embedder=StubEmbedder())

    runtime = _StubRuntime(
        [
            {"claim": "Постоянное использование нейросетей ослабляет когнитивные навыки человека."},
            {"claim": "Легкость ответов ИИ снижает 认知 сложность задачи."},  # CJK -> must reject & keep original
        ]
    )
    extractor = LocalLlamaClaimExtractor(
        runtime=runtime,  # type: ignore[arg-type]
        base_extractor=base,
        max_claims_per_doc=6,
    )
    claims = extractor.extract(doc_text, is_pdf=False)
    assert len(claims) == 2
    assert claims[0].text == "Постоянное использование нейросетей ослабляет когнитивные навыки человека."
    assert claims[0].extractor_name == "local-llm-claim-v1:qwen2.5-3b-instruct-q4_k_m"
    assert claims[0].char_start >= 0 and claims[0].char_end > claims[0].char_start
    # Second claim had CJK leakage so original candidate was preserved cleanly
    assert "认知" not in claims[1].text
    assert "субъективную сложность" in claims[1].text

    # On runtime failure, gracefully keeps base candidate text without raising
    failing_ext = LocalLlamaClaimExtractor(
        runtime=_StubRuntime([RuntimeError("llama crash")]),  # type: ignore[arg-type]
        base_extractor=base,
        max_claims_per_doc=6,
    )
    fb_claims = failing_ext.extract(doc_text, is_pdf=False)
    assert len(fb_claims) == 2


def test_local_llama_nli_classifier_verdicts_confidence_floor_and_fallback():
    from app.ml.local_llm import LocalLlamaNLIClassifier
    from app.ml.nli import StubNLIClassifier

    class _StubRuntime:
        model_label = "qwen2.5-3b-instruct-q4_k_m"

        def __init__(self, responses: list[dict | Exception]) -> None:
            self._responses = list(responses)
            self._idx = 0

        def chat_json(self, **_kwargs):
            item = self._responses[min(self._idx, len(self._responses) - 1)]
            self._idx += 1
            if isinstance(item, Exception):
                raise item
            return item

    pairs = [
        ("Исследование подтверждает, что ИИ снижает критическое мышление.", "ИИ ослабляет критическое мышление."),
        ("Опрос показал, что ИИ усиливает аналитические навыки студентов.", "ИИ ослабляет критическое мышление."),
        ("Смартфоны используются студентами в быту.", "ИИ ослабляет критическое мышление."),
    ]
    runtime = _StubRuntime(
        [
            {"label": "entailment", "confidence": 0.92},
            {"label": "contradiction", "confidence": 0.89},
            {"label": "entailment", "confidence": 0.55},  # below 0.70 floor -> neutral
        ]
    )
    verifier = LocalLlamaNLIClassifier(
        runtime=runtime,  # type: ignore[arg-type]
        fallback=StubNLIClassifier(),
        min_verdict_confidence=0.70,
    )
    preds = verifier.predict_batch(pairs)
    assert [p.label for p in preds] == ["entailment", "contradiction", "neutral"]
    assert preds[0].model_name == "local-llm-nli-v2:qwen2.5-3b-instruct-q4_k_m"
    assert 0.70 <= preds[0].score <= 0.90

    # Fallback kicks in per-pair when local runtime throws
    fb_verifier = LocalLlamaNLIClassifier(
        runtime=_StubRuntime([RuntimeError("oom")]),  # type: ignore[arg-type]
        fallback=StubNLIClassifier(),
    )
    fb_preds = fb_verifier.predict_batch(pairs)
    assert len(fb_preds) == 3
    assert fb_preds[0].model_name == "stub-overlap-v1"


def test_anaphoric_premise_enrichment_prepends_previous_sentence_only_when_needed():
    from app.ml.pipeline import _enrich_anaphoric_premise

    prev = "Введение про образование. Постоянная работа с цифровыми инструментами меняет структуру памяти."
    anaphoric = "В этой связи может слабеть память и снижаться познавательная активность."
    enriched = _enrich_anaphoric_premise(anaphoric, prev)
    assert enriched.startswith("Постоянная работа с цифровыми инструментами")
    assert enriched.endswith(anaphoric)

    standalone = "У человека растет зависимость от готовой информации."
    assert _enrich_anaphoric_premise(standalone, prev) == standalone





