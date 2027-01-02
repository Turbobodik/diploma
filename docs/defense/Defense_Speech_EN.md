# Defense Speech Script (English) — FactMap Scholar

**Student:** Bahdan Kanoplich (4th year, Informatics, EHU)  
**Project Title:** Web Service for the Automatic Extraction and Verification of Facts from Scientific Publications Based on NLI Models  
**Target Duration:** 7–8 minutes (practice out loud with a timer; keep 1-minute buffer under a 10-minute slot)  
**Time Allocation (per EHU Defense Strategy):** ~70% on Elevator Pitch, ML Research & Verification, Live Product Demo, and Top Criteria (ML, Architecture/DB, Cloud); ~30% on Adaptive UI, API Docs, and Results/Conclusion.

---

## Slide 1 — Title & 30-Second Elevator Pitch *(0:00 – 0:45)*

> Good morning/afternoon, members of the Defense Committee. My name is Bahdan Kanoplich, and today I am presenting my bachelor project, **FactMap Scholar** — a web service for automatic extraction and verification of facts from scientific publications based on Natural Language Inference models.
>
> **In thirty seconds:** Imagine you are a graduate student or researcher who just downloaded ten scientific papers and needs to write a literature review. Reading and cross-checking every claim manually takes hours, while pasting PDFs into an LLM chatbot produces fluent summaries that frequently hallucinate citations or hide disagreements. **FactMap Scholar** solves this: you upload your PDFs, and the system automatically extracts verbatim claims with exact page coordinates, retrieves candidate evidence passages across your corpus, classifies each pair as **supporting**, **contradicting**, or **neutral** using NLI models, and renders an interactive, source-linked **Evidence Map** — never hiding when evidence is absent.

---

## Slide 2 — Problem, Goal & Objectives *(0:45 – 1:25)*

> Scientific literature doubles roughly every nine years, and recent surveys show that even frontier LLMs hallucinate a substantial share of atomic facts in long-form synthesis. Researchers do not need another black-box summary — they need an **auditable verification tool** over their own small corpus.
>
> **My goal** was to design, implement, evaluate, and deploy a full-stack web service that automates claim extraction and NLI-based evidence verification over a user-owned corpus of 5 to 20 scientific papers, ensuring 100% source traceability.
>
> To achieve this, I completed **five objectives**:
> 1. Analyzed literature-review workflows, scientific NLI benchmarks, and five competing tools (`scite.ai`, Elicit, Consensus, SciSpace, AI4citations).
> 2. Specified functional, non-functional, and GDPR requirements with MoSCoW prioritization.
> 3. Engineered a modular full-stack web service covering all five complexity criteria: Back-end & Front-end, Adaptive UI, Database & ML pipeline, Cloud CI/CD, and OpenAPI 3.1 documentation.
> 4. Conducted reproducible quantitative evaluations of claim extraction, dense retrieval, and NLI models against predefined success gates.
> 5. Deployed a live HTTPS production instance on Google Cloud Platform with zero secrets in version control.

---

## Slide 3 — Competitive Gap & Value Proposition *(1:25 – 1:55)*

> During business analysis, I performed hands-on trials of five existing tools. `scite.ai` excels at citation context across published papers, but does not build a personal claim graph over uploaded PDFs. Elicit, Consensus, and SciSpace optimize for Q&A answers rather than explicit contradiction mapping. Academic demos like MultiVerS and AI4citations validate NLI methods, but lack a project workspace, graph UI, or documented REST API.
>
> **FactMap Scholar fills this exact gap:** multi-document personal corpus upload, verbatim span-linked extraction, explicit 3-way NLI classification, an interactive Evidence Map with an explicit **"No evidence found"** state, and a first-class REST API.

---

## Slide 4 — System Architecture & Tech Stack *(1:55 – 2:35)*

> Let me walk you through the architecture. FactMap Scholar follows a clean, layered client–server architecture:
> - **Front-end:** A strict TypeScript React 19 + Vite 8 Single-Page Application with Redux Toolkit state management, Axios interceptors, and a custom zero-dependency SVG Evidence Map.
> - **Back-end:** A layered FastAPI application (`api → services → repositories → models → ml`) using SQLAlchemy 2.0 ORM, Argon2id password hashing, RFC 7519 Bearer JWT, sliding-window rate limiting, and `X-Request-ID` structured tracing.
> - **Database:** PostgreSQL 16 in strict Third Normal Form — 9 normalized tables created declaratively via `001_init.sql`, storing metadata, full PDF binaries (`bytea`) for the native in-browser PDF viewer, dense embeddings (`real[]`), claims, and NLI edges.
>
> **Problem → Solution highlight:** In my initial proposal, I considered adding Neo4j alongside PostgreSQL. During design, I realized a project corpus has tens to hundreds of claims — running two database engines would double operational overhead and break transactional GDPR cascade deletion. Storing graph nodes and edges in PostgreSQL with three PL/pgSQL triggers (`trg_claim_same_project`, `trg_candidate_same_project`, `trg_evidence_same_project`) guarantees project isolation, single-transaction cascade deletion, and keeps `model_label` immutable alongside optional human overrides (`user_label`).

---

## Slide 5 — ML Research Methodology, Hypotheses & Baselines *(2:35 – 3:20)*

> Because Machine Learning is the core research component of this project, I structured the evaluation around three explicit hypotheses and predefined acceptance gates:
> - **H1 (Claim Extraction):** A hybrid linguistic + embedding-prototype extractor can achieve **≥ 70% span recall at IoU ≥ 0.5** (US-03 gate) while preserving exact verbatim offsets (`text[char_start:char_end]`).
> - **H2 (Retrieval + NLI):** A two-stage pipeline — dense retrieval followed by a calibrated DeBERTa-v3 cross-encoder — can surpass **Macro-F1 ≥ 0.55** (NFR-13 gate) on balanced **SciFact dev** pairs while running within **≤ 300 seconds for 10 papers on CPU** (NFR-02 gate).
> - **H3 (Adversarial Local LLM NLI):** A self-hosted quantized **Qwen2.5-3B-Instruct (Q4_K_M GGUF)** with polarity-agreement rules and anaphoric premise enrichment can resolve hard scientific edge cases (negation, hedging, anaphora) where small MNLI cross-encoders fail.
>
> All experiments use zero-leakage splits: class-weight calibration is fitted strictly on 150 **SciFact train** pairs and evaluated on 150 unseen **SciFact dev** pairs, compared against deterministic baselines (`db-stub-500char` and `stub-overlap-v1`).

---

## Slide 6 — Quantitative ML Results & Interpretation *(3:20 – 4:15)*

> Here are the measured results — all reproducible from `backend/scripts/run_benchmark.py`, `run_claim_eval.py`, and `eval_local_llm_nli.py`:
> 1. **Claim-Span Extraction:** On our 8-abstract multi-domain benchmark (45 sentences), the hybrid extractor reached **100% Recall** and **96.8% F1** (baseline: 0%). On 25 unseen **SciFact** abstracts (224 sentences), it achieved **81.2% Recall @ IoU ≥ 0.5** vs. 27.1% baseline — clearing the 70% gate with exact 1.000 mean IoU.
> 2. **Dense Retrieval (`BAAI/bge-small-en-v1.5`):** Across 188 SciFact queries over 283 abstracts, retrieval reached **Recall@5 = 0.989** and **MRR@5 = 0.963** (vs. 0.277 Recall@5 baseline).
> 3. **NLI Classification:** `cross-encoder/nli-deberta-v3-xsmall` with train-calibrated class weights `(16.0, 1.5, 1.0)` achieved **Calibrated Macro-F1 = 0.612** (Contradiction F1 = **0.700**), clearing the 0.55 NFR-13 gate in an estimated **119.4 seconds for 10 papers on CPU** — well under the 300-second NFR-02 budget. Notably, `minilm-nli` failed the gate at 0.534, empirically justifying our choice of DeBERTa-v3.
> 4. **Multilingual & Self-Hosted Local LLM Evolution:** For bilingual EN/RU production on Cloud Run, we added `intfloat/multilingual-e5-small`, `mDeBERTa-v3-base-mnli-xnli`, and self-hosted **Qwen2.5-3B-Instruct GGUF** via `llama-cpp-python`. After adding anaphoric premise enrichment and pre-verdict polarity reasoning, local LLM NLI reached **91.7% accuracy (22/24)** on our adversarial edge-case benchmark — while keeping full document texts 100% self-hosted in compliance with GDPR.

---

## Slide 7 — Live Product Demo Walkthrough *(4:15 – 5:35)*

*(Switch to live browser tab at `https://factmap-web-1005533418141.europe-west1.run.app` — pre-warmed 2 minutes before presentation! Have local Docker backup ready in a second tab.)*

> Let me demonstrate the live deployed application on Google Cloud Run.
> 1. **One-click Demo / Project Workspace:** I open a realistic bilingual scientific project — here we have two Russian IT productivity studies from CyberLeninka containing both corroborating and contradicting findings.
> 2. **Big Picture & Evidence Map:** At the top, the scrollable Big Picture synthesizes key agreements and conflicts. Below is the interactive **Evidence Map** — green edges show **Entailment**, red edges show **Contradiction**, and users can filter by label or document in under 2 seconds.
> 3. **Claim Inspector & Native PDF Viewer:** Clicking a contradicting claim opens the fullscreen Claim Inspector showing the exact claim, confidence score, and highlighted evidence excerpt. Clicking **"Open in PDF"** streams the original PDF directly from PostgreSQL into the native browser PDF viewer with quote search.
> 4. **Human-in-the-Loop & Quick Verify:** If a researcher disagrees with the model, they can override the label — the original `model_label` is preserved alongside `user_label` and exported cleanly to JSON or CSV. And with **Quick Claim Verification**, a researcher can type any custom thesis statement and verify it against the indexed corpus in real time.

---

## Slide 8 — Adaptive UI & Accessibility *(5:35 – 6:00)*

> For the **Adaptive UI** criterion, the frontend adapts cleanly across **six viewport tiers** from 320px foldables to 2560px ultrawide displays using relative CSS tokens (`rem`, `clamp()`, `100dvh`) and a custom `useDeviceProfile` hook. On mobile (375px), the sidebar switches to a bottom navigation bar with ≥44px touch targets and card-based claim lists with zero horizontal overflow. Both light and dark themes exceed **WCAG 2.1 AA** contrast ratios (primary text 16.4:1, NLI badges 6.1:1–12.1:1), verified automatically by Playwright E2E tests across all six viewports plus a live `/design-system` showcase route.

---

## Slide 9 — Cloud Architecture, Security & CI/CD *(6:00 – 6:30)*

> For the **Cloud** criterion, FactMap Scholar is containerized with non-root Docker images and deployed to **Google Cloud Platform (`europe-west1`)**:
> - Two serverless **Cloud Run** services (`factmap-web` on Nginx, `factmap-api` on 4 vCPU / 6 GiB RAM with preloaded ML + GGUF weights).
> - **Cloud SQL for PostgreSQL 16** with **zero external Authorized Networks** (port 5432 is completely closed to the internet; access is strictly via mTLS IAM-authenticated Cloud SQL Auth Proxy).
> - **Secret Manager** + least-privilege IAM service account (`factmap-api-sa`) — zero secrets in Git history.
> - Automated **GitHub Actions CI/CD** running Ruff, 32 Pytest tests (>80% coverage), `pip-audit`, Redocly OpenAPI lint, ESLint, 51 Vitest checks, Playwright E2E, and Docker builds on every push.

---

## Slide 10 — API Documentation & Integration Contract *(6:30 – 6:50)*

> For **API Documentation**, all **21 REST paths (25 operations)** under `/api/v1` are exported from FastAPI Pydantic v2 schemas into a validated **OpenAPI 3.1.0** specification (`openapi.yaml` and `openapi.json`) passing Redocly CLI with **0 errors and 0 warnings**. Integrators get live Swagger UI (`/docs`), live and offline static ReDoc (`redoc.html`), an error catalog for the unified `ErrorOut` envelope, an executable cURL walkthrough script, and a Postman v2.1 collection with automatic JWT capture.

---

## Slide 11 — Results, Trade-offs & Conclusion *(6:50 – 7:30)*

> To summarize the project outcomes:
> - **All 5 diploma complexity criteria** and **100% of the 16 Must-have user stories** (plus Should/Could items like JWT auth, JSON/CSV export, human label override, and bilingual EN/RU support) are implemented, tested, and publicly deployed.
> - **Honest limitations:** Formal peer-timed usability testing (KPI-1/KPI-4) was deferred to post-deployment validation; rate limiting uses an in-memory sliding window suitable for single-replica demos (upgradable to Redis); and scanned image-only PDFs require external OCR.
> - **Conclusion:** FactMap Scholar demonstrates that transparent, self-hosted scientific fact verification — combining dense retrieval, calibrated NLI cross-encoders, and quantized local LLMs inside a grounded relational evidence graph — is practical on modest CPU cloud infrastructure without exposing user papers to third-party APIs.
>
> Thank you for your attention. I am ready to answer your questions.

---

## Prepared Q&A — Anticipated Committee & Reviewer Questions

### 1. Why did you drop Neo4j from your initial diploma application and use only PostgreSQL 16?
> In a 5–20 paper literature-review project, the evidence graph contains roughly 50–300 claims and 200–1,500 edges. Querying that graph in PostgreSQL takes single-digit milliseconds via indexed foreign keys (`ix_claim_project`, `ix_claim_evidence_claim`). Keeping both metadata and graph edges in one 3NF PostgreSQL database gave us ACID transactional integrity, cross-project isolation enforced by PL/pgSQL triggers, single-statement GDPR `ON DELETE CASCADE` erasure, and zero extra cloud cost/maintenance compared to managing a separate AuraDB/Neo4j cluster.

### 2. Why is your SciFact Macro-F1 0.612 instead of 0.85+? Is that high enough?
> Yes — and there are two important reasons. First, we evaluated **zero-shot / post-hoc calibrated** general-domain NLI models (`nli-deberta-v3-xsmall`, 22M parameters) on biomedical SciFact abstracts **without fine-tuning** on SciFact, running on CPU under a 5-minute budget. Second, MNLI models are heavily biased toward `neutral` on hedged scientific prose; our train-split class-weight calibration lifted Macro-F1 to **0.612** (with **0.700 F1 on Contradictions**, the highest-value signal for researchers), clearly passing our predefined NFR-13 gate of 0.55. For harder edge cases like double negation and anaphora, our calibrated self-hosted **Qwen2.5-3B-Instruct** classifier achieved **91.7% (22/24)**. Most importantly, FactMap Scholar is designed as a **decision-support triage tool**, never an oracle — every verdict links to the exact source excerpt and supports human override (`user_label`).

### 3. Why store embeddings as `real[]` instead of `pgvector`?
> Using standard PostgreSQL `real[]` with a `CHECK (dimensions = cardinality(vector))` constraint keeps the schema 100% portable across standard PostgreSQL 16 installations and Cloud SQL Free Trial without requiring extension privileges. For 20 papers (~250 passages), exact cosine similarity in NumPy (`claim_vecs @ passage_vecs.T`) executes in under 2 milliseconds. If the corpus ever scales to tens of thousands of papers, migrating the column to `vector(384)` with an HNSW index is a single schema migration.

### 4. How do you prevent LLM hallucinations if you added Qwen2.5-3B-Instruct?
> Two architectural guardrails eliminate citation hallucination. First, candidate selection always starts from exact verbatim spans extracted from the PDF (`text[char_start:char_end]`), so every distilled claim remains permanently anchored to its source document, page number, and character offsets. Second, the local LLM operates strictly at `temperature=0.0` with JSON schema constraints, unexpected-CJK guards, and automatic fallback to the verbatim sentence if validation fails — and all evidence passages shown in the UI are verbatim quotes from the uploaded files, never generated text.

### 5. What happens to GDPR compliance if Groq or Gemini is enabled?
> External cloud LLMs (Groq / Gemini) are **strictly disabled by default** (`GROQ_API_KEY` and `GEMINI_API_KEY` unset). By default, 100% of inference — embeddings, mDeBERTa NLI, and Qwen2.5-3B GGUF — runs self-hosted inside our Cloud Run container so no publication text leaves our controlled GCP environment. Furthermore, users can delete any project with immediate cascading erasure of database rows, embeddings, claims, and stored file bytes (GDPR Art. 17).

### 6. Why did you only have a provisional author baseline for KPI-1 instead of a full peer study?
> As documented honestly in Section 4 (Retrospective), implementing and empirically evaluating all five technical complexity criteria plus bilingual EN/RU support and local LLM calibration took priority as a sole developer. The ethics consent form (Appendix 4) and evaluation protocol are ready, and running the 5-user timed usability study is the immediate next step for post-thesis validation.

### 7. What happens on Cloud Run cold start with a 6 GiB ML container?
> With `min-instances=0`, the service scales to zero when idle to stay within the GCP Free Tier (\$0). Cold start loads pre-baked Hugging Face and GGUF weights from the container image (zero internet downloads at startup) in ~20–35 seconds. For production SLAs or live defense windows, setting `--min-instances=1` eliminates cold starts completely, and our `lifespan` hook pre-warms models at startup.

### 8. How did you handle PDF extraction issues like hyphenation, multi-column breaks, and References sections?
> We implemented dedicated academic PDF cleaning in `extraction.py`, `chunker.py`, and `claim_extractor.py`: form-feed (`\f`) page markers track exact `page_no` without breaking character offsets; Russian and English line-break hyphenation is rejoined; truncated page-break fragments and dangling pronouns are detected and expanded with preceding context; 40+ EN/RU scientific abbreviations (`et al.`, `Fig.`, `рис.`, `табл.`) protect sentence boundaries; and `References` / `Список литературы` sections in the second half of a paper are automatically trimmed so citations are never misclassified as claims.
