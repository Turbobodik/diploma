# Machine Learning — Отчёт по экспертизе (Этап 4)

Документация и отчёт по критерию **Machine Learning** дипломного проекта **FactMap Scholar** — веб-сервиса автоматического извлечения и верификации фактов из научных публикаций на основе NLI-моделей (*Web service for the automatic extraction and verification of facts from scientific publications based on NLI models*).

- **Студент:** Коноплич Богдан (Bahdan Kanoplich)
- **Руководитель:** Липчанский Максим, к.т.н., доцент кафедры «Компьютерная инженерия и программирование» НТУ «ХПИ»
- **Репозиторий (публичный, с полной историей коммитов, без секретов):** https://github.com/Turbobodik/diploma
- **Связанные отчёты бенчмарков:** [benchmark_results.md](benchmark_results.md), [claim_eval_results.md](claim_eval_results.md), [claim_eval_results_scifact.md](claim_eval_results_scifact.md), [benchmark_results.json](benchmark_results.json)

---

## 1. Таблица соответствия: заявлено в критерии → где реализовано → как проверить

| Заявлено в критерии / требованиях проекта | Где реализовано | Как проверить |
|---|---|---|
| **Извлечение научных утверждений (claims) с точными координатами в тексте (US-03)** | [`LocalClaimExtractor`](../../backend/app/ml/claim_extractor.py) (режимы `hybrid` — лингвистический скоринг EN/RU + косинусный отступ до прототипов на `SentenceTransformers`, и `nli` — zero-shot оценка через NLI-модель). Вместо внешних платных LLM API используется локальный детерминированный экстрактор: это исключает галлюцинации, гарантирует точный срез `text[char_start:char_end] == claim.text` и не требует API-ключей | 1) Автотесты: `ML_BACKEND=stub pytest tests/test_ml_pipeline.py -v` (`test_claim_extractor_filters_references_and_preserves_exact_spans`, `test_claim_span_eval_meets_us03_gate_offline`, `test_russian_pipeline_...`).<br>2) Бенчмарк IoU: `python scripts/run_claim_eval.py --dataset-path tests/eval_claim_spans.jsonl --out-dir benchmark_out` (100% Recall @ IoU≥0.5) и на SciFact (81.2% Recall @ IoU≥0.5 ≥ порога 70% в [claim_eval_results_scifact.md](claim_eval_results_scifact.md)) |
| **Семантический поиск (Dense Retrieval) кандидатных фрагментов (US-04)** | [`SentenceTransformersEmbedder`](../../backend/app/ml/embedder.py) (L2-нормализованные векторы `BAAI/bge-small-en-v1.5` для EN или `paraphrase-multilingual-MiniLM-L12-v2` для EN/RU, query-префикс BGE), матричный косинусный поиск `claim_vecs @ passage_vecs.T` в [`pipeline.py`](../../backend/app/ml/pipeline.py) (исключение перекрывающегося спана того же документа, `TOP_K=5`, `MIN_RETRIEVAL_SCORE`), сохранение векторов в таблице `passage_embedding` ([`001_init.sql`](../../backend/ddl/001_init.sql)) | 1) Проверить метрики ретривала на SciFact (188 запросов / 283 абстракта) в [benchmark_results.md](benchmark_results.md): **Recall@1 = 0.947, Recall@5 = 0.989, MRR@5 = 0.963**.<br>2) Воспроизвести: `python scripts/run_benchmark.py --dataset scifact --presets recommended,stub --max-nli-pairs 150 --out-dir benchmark_out` |
| **NLI-классификация пар `(фрагмент, утверждение)` на подтверждение / опровержение / нейтрально (US-04b)** | [`TransformersNLIClassifier`](../../backend/app/ml/nli.py) (`cross-encoder/nli-deberta-v3-xsmall` по умолчанию для EN; `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` для EN/RU в облаке), нормализация `id2label` разных чекпоинтов, сортировка микробатчей по длине (ускорение DeBERTa на CPU), пост-хок калибровка весов классов [`apply_class_weights`](../../backend/app/ml/nli.py) | 1) Проверить отчёт [benchmark_results.md](benchmark_results.md): **Calibrated Macro-F1 = 0.612** (порог NFR-13 ≥ 0.55 пройден), оценка времени на 10 статей = **119.4 с** (бюджет NFR-02 ≤ 300 с пройден).<br>2) Автотесты калибровки и нормализации меток: `pytest tests/test_ml_pipeline.py -k "nli or calibration"` |
| **Сквозной асинхронный ML-пайплайн и проверка произвольного тезиса (US-03, US-04b, US-05)** | Оркестрация 3 стадий (`extract_claims` → `retrieve` → `nli`) в [`run_project_pipeline`](../../backend/app/ml/pipeline.py) + фоновый пул [`AnalysisService`](../../backend/app/services/analysis_service.py), эндпоинты `POST /api/v1/projects/{id}/analyze`, `GET /api/v1/projects/{id}/jobs`, `GET /api/v1/projects/{id}/graph`, интерактивная проверка произвольного утверждения `POST /api/v1/projects/{id}/verify` ([`graph_service.py`](../../backend/app/services/graph_service.py)) | 1) Запустить бэкенд (локально или Docker Compose) и выполнить `python backend/scripts/smoke.py` или `bash docs/api/examples/walkthrough.sh`.<br>2) В Web UI нажать запуск русскоязычного демо-проекта (КиберЛенинка) → открыть граф доказательств → проверить свой тезис через Quick Claim Verification |
| **Предобработка научных PDF/TXT и мультиязычность EN/RU** | [`extract_document_text`](../../backend/app/extraction.py) (`pypdf`, сохранение номеров страниц через `\f`), [`split_sentences_with_spans`](../../backend/app/ml/chunker.py) и [`split_passages`](../../backend/app/ml/chunker.py) (учёт EN/RU аббревиатур `et al.`, `Fig.`, `рис.`, `табл.`, `др.`, десятичных чисел), фильтрация `References` / `Список литературы` в [`claim_extractor.py`](../../backend/app/ml/claim_extractor.py) | `ML_BACKEND=stub pytest tests/test_ml_pipeline.py tests/test_api_schema.py -v` (проверка точных символьных смещений, страниц PDF, отсечения библиографии и кириллического пайплайна) |
| **Human-in-the-Loop коррекция ошибок модели и прозрачность (US-09)** | Эндпоинт `PATCH /api/v1/evidence/{evidence_id}` ([`claims.py`](../../backend/app/api/v1/claims.py)) сохраняет пользовательскую метку `user_label` отдельно от исходного предсказания `model_label` / `model_score`; пустое доказательство отображается явно (`has_evidence = false`, `no_evidence`) | `ML_BACKEND=stub pytest tests/test_api_integration.py -k "full_research_workflow"` — проверяет сохранение `model_label` при переопределении `user_label` и экспорт JSON/CSV |
| **Воспроизводимая оценка качества (NFR-13, NFR-02) и отсутствие секретов** | CLI-скрипты [`run_benchmark.py`](../../backend/scripts/run_benchmark.py) и [`run_claim_eval.py`](../../backend/scripts/run_claim_eval.py), CI-пайплайн [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml), шаблоны конфигурации [`backend/.env.example`](../../backend/.env.example) | `git log --all -- "*.env" "*.pem" "*.key"` (пусто); проверить вкладку GitHub Actions (зелёный `FactMap Scholar CI`); выполнить `ruff check app tests scripts` и `pip-audit` |

---

## 2. Описание датасетов и входных данных

Система использует **предобученные трансформерные модели** в zero-shot / calibrated-inference режиме (без дообучения весов на пользовательских файлах) и проходит систематическую количественную оценку на четырёх наборах данных:

| Набор данных | Назначение | Объём и состав | Источник / расположение |
|---|---|---|---|
| **SciFact** (Wadden et al., EMNLP 2020) | Основной эталонный бенчмарк NLI, калибровки порогов/весов, Dense Retrieval и оценки Claim Extraction на невидимых биомедицинских абстрактах | • **Train split (калибровка):** 150 сбалансированных пар `(rationale, claim, label)` из `claims_train.jsonl` — используется **строго** для подбора весов классов (нулевое пересечение с `dev`).<br>• **Dev split (оценка NLI):** 150 сбалансированных пар (`50 entailment / 50 contradiction / 50 neutral`) из `claims_dev.jsonl`.<br>• **Retrieval corpus:** 283 абстракта, 188 запросов с золотыми документами.<br>• **Unseen abstracts (US-03):** 25 абстрактов, 224 предложения, 48 золотых claim-спанов | Автоматически загружается скриптом [`benchmark.py`](../../backend/app/ml/benchmark.py) с официального архива AllenAI SciFact (`CC BY 4.0` / `ODC-By 1.0`) |
| **Multi-Domain Claim Spans** | Оценка качества извлечения утверждений (IoU ≥ 0.5) в разных научных областях (требование US-03 ≥ 30 предложений) | 8 размеченных научных абстрактов (Scientific NLP, IR, Fact Verification, Clinical Medicine, LLM Hallucination, Biomedicine, Cardiology, Efficient ML), **45 предложений**, **15 золотых спанов**, включая дистракторы (мета-дискурс, вопросы, подписи к рисункам, `References`, описания методики) | [`backend/tests/eval_claim_spans.jsonl`](../../backend/tests/eval_claim_spans.jsonl) |
| **Scientific NLI Sample (Offline)** | Быстрая офлайн-проверка пайплайна NLI и ретривала в CI и без доступа к сети | **30 пар** `(premise, hypothesis, label)` по 10 примеров каждого класса (`entailment`, `contradiction`, `neutral`) на 10 научных тезисах | [`backend/tests/eval_scientific_sample.jsonl`](../../backend/tests/eval_scientific_sample.jsonl) |
| **Русскоязычный демо-корпус (КиберЛенинка)** | Сквозная демонстрация EN/RU поддержки в Web UI и интеграционных тестах | 2 русскоязычные адаптированные статьи о влиянии удалённой работы на продуктивность и выгорание IT-специалистов (содержат как подтверждающие, так и противоречащие друг другу утверждения) | [`backend/app/demo_corpora.py`](../../backend/app/demo_corpora.py) |

**Входные данные в рабочем режиме:** пользовательские научные статьи формата `application/pdf` (born-digital PDF) и `text/plain` (UTF-8 TXT), ограничение размера до 20 МБ на файл, дедупликация по SHA-256 внутри проекта ([`001_init.sql`](../../backend/ddl/001_init.sql)).

---

## 3. Шаги предобработки данных

Предобработка построена так, чтобы на всех этапах сохранялся инвариант точной привязки к исходному документу: `extracted_text[char_start:char_end] == span.text`.

1. **Валидация и извлечение текста** ([`backend/app/extraction.py`](../../backend/app/extraction.py)):
   - Проверка MIME-типа (`application/pdf`, `text/plain`), лимита 20 МБ и SHA-256 хэша.
   - Для PDF — постраничное извлечение текста через `pypdf.PdfReader`; для TXT — декодирование UTF-8 (`errors="replace"`).
   - Нормализация переводов строк (`\r\n`, `\r` → `\n`). Страницы PDF соединяются управляющим символом `\f` (`PAGE_SEPARATOR`), что позволяет вычислять `page_no` из любого `char_start` за $O(n)$ без расхождения символьных индексов.
2. **Сегментация на предложения с защитой научных сокращений** ([`split_sentences_with_spans`](../../backend/app/ml/chunker.py)):
   - Текст делится на блоки по разрывам страниц (`\f`) и пустым строкам (`\n\n`) — предложения никогда не пересекают границу страницы или абзаца.
   - Регулярное выражение границы предложения дополнено детектором сокращений `_is_abbreviation`: защищаются десятичные дроби (`0.85`, `v1.2`), однобуквенные инициалы (`J. Smith`), двусоставные сокращения (`e.g.`, `i.e.`) и словарь из 40+ англо- и русскоязычных научных аббревиатур (`et al.`, `fig.`, `eq.`, `ref.`, `vol.`, `рис.`, `табл.`, `стр.`, `др.`, `проф.`, `доц.`, `гг.`).
3. **Построение фрагментов для поиска (Sentence-Aware Chunking)** ([`split_passages`](../../backend/app/ml/chunker.py)):
   - Предложения объединяются в чанки целевой длины `PASSAGE_TARGET_CHARS = 650` (потолок `max_chars = 1000`) без пересечения границ страниц `\f` и с учётом границ абзацев.
   - Сверхдлинные предложения (> 1000 символов) дробятся по границам пробелов с сохранением точных смещений.
4. **Очистка и фильтрация кандидатов на утверждения** ([`backend/app/ml/claim_extractor.py`](../../backend/app/ml/claim_extractor.py)):
   - Отсечение секции библиографии (`References`, `Bibliography`, `Acknowledgements`, `Список литературы`, `Благодарности`), если заголовок встречается во второй половине документа (`_references_cutoff`).
   - Структурный фильтр `_is_candidate_sentence`: отбрасывает слишком короткие/длинные фрагменты (`< 28` или `> 600` символов, `< 5` слов, `< 20` букв), вопросительные предложения (`?`), подписи к таблицам/рисункам (`Figure 1:`, `Table 2:`, `Рис. 1`), строки списка литературы (`[1] ...`), заголовки в ВЕРХНЕМ РЕГИСТРЕ (`upper_ratio > 0.45`) и короткие строки с URL/email.
5. **Токенизация и нормализация перед инференсом**:
   - Для `SentenceTransformersEmbedder`: модельная токенизация + добавление query-инструкции `"Represent this sentence for searching relevant passages: "` для моделей семейства `BAAI/bge-*` + L2-нормализация выходных векторов (`normalize_embeddings=True`).
   - Для `TransformersNLIClassifier`: токенизация пар `(premise, hypothesis)` с `padding=True`, `truncation=True`, `max_length=320` и сортировкой микробатчей по суммарной длине текста (уменьшает лишний паддинг в относительном внимании DeBERTa-v3).
   - Для офлайн-режима `stub`: приведение к нижнему регистру, замена `ё → е`, удаление EN/RU стоп-слов и лёгкий суффиксный стемминг кириллицы ([`tokenize_multilingual`](../../backend/app/ml/embedder.py)).

---

## 4. Архитектура моделей и ML-пайплайна

### Схема пайплайна

```mermaid
flowchart TD
    Doc["Научные статьи (PDF / TXT)"] --> Ext["Извлечение текста\n(extraction.py: pypdf + \\f page tracking)"]
    Ext --> Chunk["Sentence-Aware Chunker\n(chunker.py: EN/RU аббревиатуры,\nчанки ~650 симв.)"]
    Ext --> Claim["Этап 1: LocalClaimExtractor\n(claim_extractor.py: hybrid\n0.60 лингвистика + 0.40 прототипы)"]
    Chunk --> EmbP["SentenceTransformersEmbedder\n(L2-нормализованные векторы)"]
    EmbP --> DBVec[("PostgreSQL:\npassage + passage_embedding")]
    Claim --> EmbQ["Кодирование запросов (claims)\nс BGE query-префиксом"]
    EmbQ --> Ret["Этап 2: Dense Retrieval\nCosine similarity = Q @ P^T\nисключение самопересечения, Top-K=5"]
    DBVec --> Ret
    Ret --> NLI["Этап 3: TransformersNLIClassifier\nCross-Encoder (premise=passage, hypothesis=claim)\nLength-sorted batching + Post-hoc Calibration"]
    NLI --> DBGraph[("PostgreSQL:\nclaim + retrieval_candidate + claim_evidence")]
    DBGraph --> UI["Evidence Map & REST API\n+ Human-in-the-Loop override (user_label)"]
```

### Компоненты ML-пайплайна

1. **Этап 1 — Извлечение утверждений (`LocalClaimExtractor`, [`claim_extractor.py`](../../backend/app/ml/claim_extractor.py)):**
   - **Режим `hybrid` (по умолчанию):** вычисляет лингвистический балл $S_{\text{ling}} \in [0, 1]$ (бонусы за глаголы эмпирических результатов EN/RU — *demonstrate, reduce, outperform, показывает, повышает, снижает, опровергает*, количественные маркеры `%`, `p <`, `mmHg`, маркеры контраста/отрицания; штрафы за мета-дискурс *«In this paper we organize...»*, *«В данной статье рассматривается...»* и описание методики *«Participants were recruited...»*, *«Выборка составила...»*) и семантический отступ $S_{\text{proto}} \in [0, 1]$ относительно нормализованных центроидов 4 позитивных и 4 негативных прототипов в векторном пространстве уже загруженного `Embedder` (0 дополнительной RAM):
     $$S_{\text{final}} = 0.60 \cdot S_{\text{ling}} + 0.40 \cdot S_{\text{proto}}$$
   - Отбираются предложения с $S_{\text{final}} \ge 0.55$ (`CLAIM_THRESHOLD`), не более `MAX_CLAIMS_PER_DOC = 40` с сохранением порядка чтения.
   - **Альтернативный режим `nli`:** zero-shot оценка claim-worthiness через NLI-классификатор против гипотезы *"This sentence states a scientific claim, factual assertion, or empirical finding."* ($0.40 \cdot S_{\text{ling}} + 0.60 \cdot P_{\text{entail}}$).

2. **Этап 2 — Семантический поиск (`SentenceTransformersEmbedder`, [`embedder.py`](../../backend/app/ml/embedder.py)):**
   - Bi-encoder с потокобезопасной блокировкой и кэшированием весов в памяти ([`get_ml_components`](../../backend/app/ml/pipeline.py)).
   - Вычисление матрицы косинусного сходства `sim_matrix = claim_vecs @ passage_vecs.T`.
   - Исключаются фрагменты того же документа, пересекающиеся по символьному диапазону с самим утверждением; применяются порог `MIN_RETRIEVAL_SCORE` и отсечка `TOP_K = 5`.
   - При проверке пользовательского тезиса (`POST /api/v1/projects/{id}/verify`) переиспользуются сохранённые в БД векторы `passage_embedding`.

3. **Этап 3 — NLI-верификация и калибровка (`TransformersNLIClassifier`, [`nli.py`](../../backend/app/ml/nli.py)):**
   - Посылка (`premise`) = найденный фрагмент публикации; гипотеза (`hypothesis`) = проверяемое утверждение.
   - Выход — вероятности по 3 классам `{entailment, contradiction, neutral}`.
   - **Пост-хок калибровка априорных весов классов (`apply_class_weights`):** модели, обученные на MNLI, склонны избыточно предсказывать `neutral` на осторожной академической прозе. Умножение сырых вероятностей на веса $(w_E, w_C, w_N)$ с последующей перенормировкой, подобранные по сетке на отдельном **train**-сплите SciFact ([`fit_class_weights`](../../backend/app/ml/benchmark.py)), повышает качество классификации на научной речи без затрат на инференс.

### Конфигурации моделей

| Профиль | Embedder (Bi-Encoder) | NLI Classifier (Cross-Encoder) | Веса `(E, C, N)` | Назначение |
|---|---|---|---|---|
| **Локальный EN (по умолчанию, `recommended`)** | `BAAI/bge-small-en-v1.5` (384d) | `cross-encoder/nli-deberta-v3-xsmall` | `16.0, 1.5, 1.0` | Лучший баланс Macro-F1 (0.612) и скорости на CPU (127.8 мс/пара) для англоязычных статей |
| **Облачный EN/RU (Cloud Run, [`deploy.sh`](../../infra/gcp/deploy.sh))** | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384d) | `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` | `1.5, 1.2, 1.0` | Поддержка русских и английских публикаций (включая демо КиберЛенинка), веса предзагружаются в Docker-образ |
| **Офлайн / CI (`stub`)** | `stub-bow-v1` (256d BoW-хэш с EN/RU стеммингом) | `stub-overlap-v1` (лексическое пересечение + детектор отрицаний и полярности EN/RU) | `1.0, 1.0, 1.0` | Быстрые детерминированные юнит- и интеграционные тесты в CI без PyTorch |

---

## 5. Результаты оценки качества и производительности

### 5.1. Retrieval + NLI на SciFact dev (NFR-13 ≥ 0.55 Macro-F1, NFR-02 ≤ 300 с на 10 статей)

Полный отчёт с `classification_report` по каждому классу: [docs/ml/benchmark_results.md](benchmark_results.md).
Калибровка весов выполнялась строго на 150 парах `SciFact train` (нулевое пересечение с 150 парами `SciFact dev`).

| Пресет | Embedder | NLI-модель | Raw F1 | Cal. Macro-F1 | F1 (E / C / N) | Recall@5 | MRR@5 | мс/пара (CPU) | Оценка 10 ст. | NFR-13 | NFR-02 |
|---|---|---|---:|---:|---|---:|---:|---:|---:|:---:|:---:|
| **`recommended` (выбран)** | `BAAI/bge-small-en-v1.5` | `cross-encoder/nli-deberta-v3-xsmall` | 0.605 | **0.612** | 0.56 / 0.70 / 0.58 | **0.989** | **0.963** | **127.8** | **119.4 с** | **PASS** | **PASS** |
| `tasksource-small` | `BAAI/bge-small-en-v1.5` | `sileod/deberta-v3-small-tasksource-nli` | 0.613 | 0.595 | 0.61 / 0.65 / 0.52 | 0.989 | 0.963 | 200.9 | 148.6 с | PASS | PASS |
| `balanced` | `BAAI/bge-small-en-v1.5` | `cross-encoder/nli-deberta-v3-small` | 0.588 | 0.588 | 0.47 / 0.67 / 0.62 | 0.989 | 0.963 | 222.6 | 157.3 с | PASS | PASS |
| `minilm-nli` | `BAAI/bge-small-en-v1.5` | `cross-encoder/nli-MiniLM2-L6-H768` | 0.515 | 0.534 | 0.48 / 0.60 / 0.52 | 0.989 | 0.963 | 167.8 | 135.4 с | FAIL | PASS |
| `stub` (baseline) | `stub-bow-v1` | `stub-overlap-v1` | 0.253 | 0.253 | 0.46 / 0.07 / 0.23 | 0.277 | 0.179 | 0.1 | 0.4 с | FAIL | PASS |

### 5.2. Извлечение утверждений — Span Detection @ IoU ≥ 0.5 (порог US-03 ≥ 70%)

Полные отчёты: [docs/ml/claim_eval_results.md](claim_eval_results.md) и [docs/ml/claim_eval_results_scifact.md](claim_eval_results_scifact.md).

| Датасет | Экстрактор | Совпало (IoU≥0.5) | Detection Rate (Recall) | Precision | F1 | Mean IoU | мс/абстракт | Порог US-03 |
|---|---|---:|---:|---:|---:|---:|---:|:---:|
| `eval_claim_spans.jsonl` (8 абстрактов, 45 предл.) | `db-stub-500char` (старый baseline) | 0/15 | 0.0% | 0.0% | 0.0% | 0.000 | 0.0 | FAIL |
| `eval_claim_spans.jsonl` | `local-nli (deberta-v3-xsmall)` | 13/15 | 86.7% | 56.5% | 68.4% | 1.000 | 194.2 | PASS |
| `eval_claim_spans.jsonl` | **`local-hybrid (bge-small-en-v1.5)`** | **15/15** | **100.0%** | **93.8%** | **96.8%** | **1.000** | **96.8** | **PASS** |
| SciFact unseen (25 абстрактов, 224 предл.) | `db-stub-500char` (старый baseline) | 13/48 | 27.1% | 13.7% | 18.2% | 0.728 | 0.0 | FAIL |
| SciFact unseen (25 абстрактов, 224 предл.) | `local-linguistic-v1` | 38/48 | 79.2% | 33.9% | 47.5% | 1.000 | 3.7 | PASS |
| SciFact unseen (25 абстрактов, 224 предл.) | **`local-hybrid (bge-small-en-v1.5)`** | **39/48** | **81.2%** | **35.1%** | **49.1%** | **1.000** | **1440.0** | **PASS** |

---

## 6. Руководство по установке, запуску и использованию

> **Безопасность:** в репозитории нет ключей API, паролей и токенов. Все параметры задаются через переменные окружения по шаблонам [`backend/.env.example`](../../backend/.env.example) и [`frontend/.env.example`](../../frontend/.env.example).

### 6.1. Вариант А — Полный стек через Docker Compose

С реальными Transformer-моделями (первая сборка установит CPU PyTorch и зависимости из `requirements.txt`, при первом анализе скачаются веса с Hugging Face):

```bash
INSTALL_ML=true ML_BACKEND=transformers docker compose up --build
```

Быстрый облегчённый запуск без PyTorch (`stub`-режим для мгновенной проверки UI и API):

```bash
docker compose up --build
```

После запуска:
- Web UI: `http://localhost:8080`
- REST API / Swagger UI: `http://localhost:8000/docs`
- Активная ML-конфигурация (`/health`): `http://localhost:8000/health`

### 6.2. Вариант Б — Локальный запуск Backend с реальными ML-моделями (Python 3.12)

**Linux / macOS:**

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install --index-url https://download.pytorch.org/whl/cpu torch
.venv/bin/pip install -r requirements.txt
# По умолчанию используется SQLite (factmap_dev.db), либо задайте DATABASE_URL на PostgreSQL 16
ML_BACKEND=transformers .venv/bin/uvicorn app.main:app --reload
```

**Windows PowerShell:**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install --index-url https://download.pytorch.org/whl/cpu torch
.\.venv\Scripts\pip install -r requirements.txt
$env:ML_BACKEND="transformers"
.\.venv\Scripts\uvicorn app.main:app --reload
```

Для анализа **русскоязычных и смешанных EN/RU публикаций** (например, встроенного демо-корпуса КиберЛенинка) задайте мультиязычный профиль:

```bash
ML_BACKEND=transformers \
EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
NLI_MODEL=MoritzLaurer/mDeBERTa-v3-base-mnli-xnli \
NLI_CLASS_WEIGHTS=1.5,1.2,1.0 \
MIN_RETRIEVAL_SCORE=0.25 \
.venv/bin/uvicorn app.main:app --reload
```

### 6.3. Запуск тестов и воспроизведение ML-бенчмарков

```bash
cd backend

# 1. Автотесты (19 тестов: ML-пайплайн, калибровка, IoU-оценка, EN/RU, REST API интеграция)
ML_BACKEND=stub .venv/bin/pytest --cov=app --cov-report=term-missing --cov-fail-under=80 -v

# 2. Линтер и аудит зависимостей
.venv/bin/ruff check app tests scripts
.venv/bin/pip-audit

# 3. Сквозной smoke-тест против запущенного сервера на :8000
.venv/bin/python scripts/smoke.py

# 4. Воспроизведение Retrieval + NLI бенчмарка на SciFact (с калибровкой на train)
.venv/bin/python scripts/run_benchmark.py \
  --dataset scifact \
  --presets recommended,tasksource-small,balanced,minilm-nli,stub \
  --calibrate --cal-pairs 150 --max-nli-pairs 150 --max-corpus-docs 250 \
  --out-dir benchmark_out

# 5. Воспроизведение оценки извлечения утверждений (IoU >= 0.5)
.venv/bin/python scripts/run_claim_eval.py --dataset-path tests/eval_claim_spans.jsonl --include-nli --out-dir benchmark_out
.venv/bin/python scripts/run_claim_eval.py --scifact-dir benchmark_out/scifact_data --max-abstracts 25 --out-dir benchmark_out
```

### 6.4. Использование через REST API (cURL)

```bash
# 1. Проверить активную ML-модель
curl -s http://127.0.0.1:8000/health | jq .

# 2. Быстрый гостевой вход (сразу создаёт демо-проект КиберЛенинка и запускает анализ)
GUEST=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/guest)
TOKEN=$(echo "$GUEST" | jq -r .token)
PROJECT_ID=$(echo "$GUEST" | jq -r .demo_project_id)

# 3. Проверить статус фоновых стадий пайплайна (extract_claims -> retrieve -> nli)
curl -s "http://127.0.0.1:8000/api/v1/projects/$PROJECT_ID/jobs" \
  -H "Authorization: Bearer $TOKEN" | jq '.jobs[] | {kind, status, progress_pct}'

# (Альтернатива: создать отдельный демо-проект синхронно и дождаться завершения)
# PROJECT_ID=$(curl -s -X POST "http://127.0.0.1:8000/api/v1/projects/demo?sync=true" \
#   -H "Authorization: Bearer $TOKEN" | jq -r .id)

# 4. Получить извлечённые утверждения и граф доказательств
curl -s "http://127.0.0.1:8000/api/v1/projects/$PROJECT_ID/claims" \
  -H "Authorization: Bearer $TOKEN" | jq '.claims[0]'
curl -s "http://127.0.0.1:8000/api/v1/projects/$PROJECT_ID/graph" \
  -H "Authorization: Bearer $TOKEN" | jq '{nodes: (.nodes|length), edges: (.edges|length)}'

# 5. Проверить произвольное утверждение по загруженным статьям
curl -s -X POST "http://127.0.0.1:8000/api/v1/projects/$PROJECT_ID/verify" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"claim_text":"Гибридный формат занятости повышает удержание персонала в IT-компаниях.","top_k":5}' | jq .
```

Полный интерактивный сценарий также доступен в [`docs/api/examples/walkthrough.sh`](../api/examples/walkthrough.sh) и в веб-интерфейсе (режимы графа «Острова / Весы / Созвездие», инспектор утверждений с подсветкой цитаты и переопределением метки NLI).

---

## 7. Ограничения и принципы ответственного использования

- **Поддержка решений, а не абсолютная истина:** NLI-метки (`entailment`, `contradiction`, `neutral`) и уверенность модели помогают исследователю быстро находить подтверждения и противоречия в загруженном корпусе; система не претендует на автоматическую сертификацию научной истины и сохраняет возможность экспертного переопределения (`user_label`, US-09).
- **Тип PDF:** поддерживаются текстовые (born-digital) PDF и TXT; отсканированные изображения без текстового слоя требуют предварительного OCR.
- **Прозрачность отсутствия доказательств:** если для утверждения не найдено подтверждающих или опровергающих фрагментов выше порога сходства, система явно возвращает `has_evidence: false` / `verdict: "no_evidence"`, не скрывая утверждение и не генерируя вымышленных ссылок.
