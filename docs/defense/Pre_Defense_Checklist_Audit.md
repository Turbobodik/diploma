# Pre-Defense & Final Defense Compliance Audit — FactMap Scholar

**Student:** Bahdan Kanoplich (`20230498@student.ehu.lt`)  
**Programme:** Informatics (4th year), Academic Department of Informatics, European Humanities University (EHU)  
**Supervisor:** Assoc. Prof., PhD Maxim Lipchansky (NTU "KhPI")  
**Project Title:** Web Service for the Automatic Extraction and Verification of Facts from Scientific Publications Based on NLI Models  
**Audit Date:** December 27, 2026  

---

## 1. Key Deadlines (EHU 2026/27 Guidelines §9)

| Milestone | Official Date / Rule | Action Status |
|---|---|---|
| **Final thesis sent to supervisor** | ≥ 5 working days before pre-defense (**~Dec 29–30, 2026**) | **READY TO REVIEW & SIGN** (`docs/thesis/Kanoplich_Bahdan_Explanatory_Note_2027.docx` + `.pdf`) |
| **Pre-defense (Предзащита)** | **January 6–9, 2027** | **IN PROGRESS** — complete manual items in Section 5 below |
| **Supervisor admission decision & advisor review** | ≥ 3 weeks before defense (~Jan 11–15, 2027) | Pending supervisor review (`advisors-review.docx`) |
| **Electronic thesis submission to department** | ≥ 2 weeks before defense (~Jan 18, 2027) | Ready once supervisor approves |
| **Upload to eLABa (`talpykla.elaba.lt`)** | Before final defense (required to receive reviewer contact) | Metadata prepared in Section 4 below |
| **Send package to independent reviewer** | ≥ 10 working days before defense (~Jan 18–20, 2027) | Cover letter template ready in Section 4 below |
| **Receive independent review** | 1–2 working days before defense | Pending reviewer |
| **Final Defense (Защита)** | **February 1–6, 2027** | Presentation + EN speech ready in `docs/defense/` |

---

## 2. Final Deliverables Checklist Audit (Stage 7 Hard Blockers)

| # | Deliverable | Hard Blocker? | Current Status | Location / Notes |
|---|---|---|---|---|
| 1 | **Thesis Document (Пояснительная записка PDF + DOCX)** | **YES** | **DONE (verified: 27 core pp. / 52,776 chars; 48 pp. total; 24 Chicago footnotes; needs signature + video link)** | `docs/thesis/Kanoplich_Bahdan_Explanatory_Note_2027.docx` & `.pdf` |
| 2 | **Abstract (EN, ≤2000 chars) + Resume (RU, ≤2000 chars)** | Yes | **DONE (EN: 1,730 chars; RU: 1,898 chars)** | Embedded on pp. 3–4 of thesis (excluded from TOC & core count) |
| 3 | **Defense Presentation (Slides)** | Yes | **DONE (12 widescreen 16:9 slides + PDF)** | `docs/defense/Kanoplich_Bahdan_Defense_Presentation_2027.pptx` & `.pdf` |
| 4 | **English Defense Speech & Q&A Prep** | Recommended | **DONE** | `docs/defense/Defense_Speech_EN.md` |
| 5 | **Demo Video (30s – 2 min)** | **YES (Pre-defense!)** | **DONE (87.9 s / 1:28, Full HD 1920×1080, 6.23 MB, zero dead air, verified frame-by-frame)** | `docs/defense/FactMap_Scholar_Demo_Kanoplich_Bahdan.mp4` — upload to YouTube Unlisted / Google Drive and paste public link into Appendix 1 & Slide 12 |
| 6 | **Live Public Deployment (HTTPS)** | **YES (Pre-defense!)** | **DONE — VERIFIED LIVE (`HTTP 200`, `factmap-pg-micro` RUNNABLE, TCP 5432 closed)** | `https://factmap-web-1005533418141.europe-west1.run.app` & `factmap-api-...run.app/health` (`factmap-pg-micro`, `db-f1-micro`, 10 GB HDD) |
| 7 | **Technical Diagrams (Architecture, ER, ML, Cloud, Sequence)** | Yes | **DONE** | High-res 300 DPI PNGs in `docs/thesis/diagrams/` embedded in both Thesis & Slides |
| 8 | **Advisor Report (`advisors-review.docx`)** | Yes | **PENDING SUPERVISOR** | Obtain from Maxim Lipchansky after thesis approval |
| 9 | **Independent Review (`review-template.docx`)** | Yes | **PENDING POST-PRE-DEFENSE** | Pre-fill personal/project fields and email reviewer (template in Section 4) |

---

## 3. Repository & Code Quality Audit Findings

| Area | Finding | Severity | Recommended Action |
|---|---|---|---|
| **Cloud SQL Free Trial Expiry** | `docs/cloud/README.md` mentions a 30-day Free Trial for `factmap-pg` and a Dec 23 teardown note. Defense runs until **Feb 6, 2027**, and live deployment is a **hard blocker** for both pre-defense and final defense! | **CRITICAL** | Verify `factmap-pg` status in GCP Console **today**. If the 30-day free trial expired or auto-suspended, either keep it running on GCP \$300 credits (~€8–12/mo for `db-f1-micro` / Enterprise micro) or re-provision cleanly before Jan 6, 2027. Also consider `--min-instances=1` on `factmap-api` during the pre-defense/defense hours to eliminate 30s cold starts. |
| **OpenAPI Spec Drift (`/file`)** | Commit `ad87e7f` added `GET /api/v1/projects/{project_id}/documents/{document_id}/file` (inline PDF streaming), making **21 paths** in FastAPI, while `docs/api/openapi.yaml` still lists **20 paths** (pre-`/file`). | **MEDIUM** | Run `python backend/scripts/export_openapi.py` and rebuild `docs/api/redoc.html` with `@redocly/cli` before freezing the final commit. |
| **Git Branch Hygiene** | Repository is currently on branch `wip/remote-agent-context`. Reviewers & eLABa links point to `https://github.com/Turbobodik/diploma` (default branch `main`). | **HIGH** | Merge `wip/remote-agent-context` into `main` once all thesis/defense files and final checks pass, and verify the repository is **Public** with green GitHub Actions CI. |
| **Realistic Database Seed Data** | EHU Defense Prep explicitly requires realistic database records (no `test` / `admin` / `123`). | **LOW (PASS)** | Built-in CyberLeninka Russian corpus (`backend/app/demo_corpora.py`) + realistic scientific project names satisfy this. Avoid leaving test projects named `test1` or `asdf` in your live demo account! |
| **Secrets Hygiene** | No `.env`, `.pem`, `.key`, or hardcoded API keys found in repository. | **PASS** | Verified; keep `GROQ_API_KEY` / `GEMINI_API_KEY` out of Git. |
| **Automated Test Suites** | Backend: **32 pytest tests** (`test_api_integration.py`, `test_ml_pipeline.py`, `test_api_schema.py`). Frontend: **51 Vitest cases** + **5 Playwright E2E specs** across 6 viewports (`320px–2560px`). | **PASS** | Run full CI after merging to `main`. |

---

## 4. eLABa Upload & Independent Reviewer Email Templates

### 4.1. Exact eLABa Repository Upload Settings (`https://talpykla.elaba.lt`)

| Field | Exact Value |
|---|---|
| **Work type** | `Bachelor thesis` |
| **Classification does not apply — Weight (%)** | `100%` |
| **Scientific Field** | `Informatikos mokslai - Informatika` *(Computer Science - Informatics)* |
| **Primary File** | `Kanoplich_Bahdan_Explanatory_Note_2027.pdf` (must include **signed Declaration** + all Appendices!) |
| **Project Artifact** | Electronic version of project archive / ZIP (if requested by department) |
| **Additional Resources (Links)** | • GitHub: `https://github.com/Turbobodik/diploma`<br>• Live Web App: `https://factmap-web-1005533418141.europe-west1.run.app`<br>• Live API Docs: `https://factmap-api-1005533418141.europe-west1.run.app/docs`<br>• Demo Video: `[INSERT YOUTUBE/GDRIVE LINK]` |
| **Optional Attachment** | Advisor review (`advisors-review.docx` / PDF) — *recommended* |

### 4.2. Ready-to-Send English Cover Letter for the Independent Reviewer

> **Subject:** Bachelor Project Review Request — Bahdan Kanoplich (EHU, Informatics)  
> **To:** `<Reviewer Name> <reviewer@email>`  
> **CC:** `<EHU Department Administration Email>`  
> **Attachments:** `Kanoplich_Bahdan_Explanatory_Note_2027.pdf`, `review-template_Kanoplich_Bahdan.docx`  
>
> Dear `<Title / Name>`,
>
> I hope this message finds you well. My name is Bahdan Kanoplich, a fourth-year student in the Informatics bachelor's programme at the European Humanities University (EHU). You have been appointed as the independent reviewer for my bachelor project titled *"Web Service for the Automatic Extraction and Verification of Facts from Scientific Publications Based on NLI Models"* (*FactMap Scholar*).
>
> Please find attached:
> 1. The final approved explanatory note (`Kanoplich_Bahdan_Explanatory_Note_2027.pdf`, including all technical appendices).
> 2. The pre-filled review template (`review-template_Kanoplich_Bahdan.docx`) with my personal and project details.
>
> All project resources are publicly accessible at the following links:
> - **GitHub Repository:** https://github.com/Turbobodik/diploma
> - **Live Web Application (Google Cloud Run):** https://factmap-web-1005533418141.europe-west1.run.app
> - **Interactive API Documentation (Swagger UI):** https://factmap-api-1005533418141.europe-west1.run.app/docs
> - **Demo Video (90s):** `[INSERT PUBLIC DEMO VIDEO LINK]`
>
> Could you please confirm that you have received this email and can access all materials? As a gentle reminder, the completed review should be sent **no later than `<DEADLINE DATE PROVIDED BY ADMINISTRATION>`** to my email address (`20230498@student.ehu.lt`) with the EHU administration in CC.
>
> Please feel free to reach out if you have any questions or need additional context while reviewing the project. Thank you very much for your time and feedback.
>
> Best regards,  
> **Bahdan Kanoplich**  
> 4th-year student, Informatics Programme  
> European Humanities University  
> Email: 20230498@student.ehu.lt

---

## 5. Manual Action Items Before Pre-Defense (Jan 6–9, 2027)

1. **[CRITICAL — Live Deployment]** Verify `factmap-web` and `factmap-api` on GCP Cloud Run from an external network (e.g., mobile LTE) and confirm `factmap-pg` Cloud SQL instance will stay active through **Feb 6, 2027**.
2. **[CRITICAL — Demo Video]** Record the 90-second video following `docs/defense/Demo_Video_Script.md`, upload as unlisted YouTube or public Google Drive link, and replace `[INSERT PUBLIC DEMO VIDEO LINK]` in the DOCX (Appendix 1 & 4), PPTX (last slide), and cover letter.
3. **[CRITICAL — Signature]** Sign the **Declaration of Authenticity** on page 2 of `Kanoplich_Bahdan_Explanatory_Note_2027.docx` (insert scanned handwritten signature image or e-sign the PDF) before sending to supervisor and uploading to eLABa.
4. **[HIGH — OpenAPI & Git]** Re-run `python backend/scripts/export_openapi.py` to include the new `/file` endpoint in `docs/api/openapi.yaml`, merge `wip/remote-agent-context` into `main`, and confirm the repo is public and CI is green.
5. **[MEDIUM — Supervisor Check]** Send the DOCX/PDF to Assoc. Prof. Maxim Lipchansky immediately (deadline: ≥5 working days before Jan 6–9 pre-defense) and verify exact spelling of his name/degree (`Assoc. Prof., PhD Maxim Lipchansky` vs. `Maksym Lipchanskyi` — unified in the thesis as `Assoc. Prof., PhD Maxim Lipchansky` per your BA title page).
6. **[MEDIUM — Rehearsal]** Practice `docs/defense/Defense_Speech_EN.md` out loud with a stopwatch (aim for 7:30) and prepare a local `docker compose up` backup tab in case of live network issues.
