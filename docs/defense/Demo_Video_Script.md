# Demo Video Production Script — FactMap Scholar

**Requirement (EHU Final Deliverables Checklist):** Duration **30 seconds – 2 minutes** (hard blocker for pre-defense & final defense).  
**Target Length:** **90 seconds** (1:30) — crisp, zero dead air, covers the full value proposition and deployed app.  
**Recording Resolution:** `1920×1080` (Full HD), 30 fps, MP4 (H.264 + AAC), dark or light theme consistent throughout (Light theme recommended for crisp projector/compression readability).

---

## Pre-Recording Preparation Checklist

1. **Warm up live Cloud Run URL 2 minutes before recording:**
   - Open `https://factmap-api-1005533418141.europe-west1.run.app/health` and verify `"status": "ok"`.
   - Open `https://factmap-web-1005533418141.europe-west1.run.app` in an incognito Chrome window at `1920×1080` (100% browser zoom, bookmarks bar hidden).
2. **Prepare 2 clean scientific PDFs** on your Desktop (or use the built-in 1-click CyberLeninka demo + 1 English PDF) with realistic names (no `test.pdf` or `123.txt`).
3. **Prepare secondary tabs (already loaded):**
   - Tab 1: Live Web App (`factmap-web-...run.app`)
   - Tab 2: Live Swagger UI (`factmap-api-...run.app/docs`)
   - Tab 3: Responsive mobile preview (`DevTools Device Toolbar → iPhone 14 / 375×812`)
4. **Audio:** Record clean English voiceover (or record screen cleanly first, then narrate in sync using OBS / Audacity).

---

## Shot-by-Shot Storyboard & Voiceover (90 Seconds)

| Time | Duration | Screen Action | Voiceover (English) |
|---|---:|---|---|
| **0:00 – 0:10** | 10s | Show Login / Projects page on the live HTTPS Cloud Run URL (`factmap-web-...run.app`). Click **"Try Demo"** or log into a realistic project (`Remote Work Productivity Study`). | *"FactMap Scholar is a cloud-hosted web service that extracts scientific claims from uploaded papers and verifies them using Natural Language Inference — turning hours of manual literature review into an auditable evidence map."* |
| **0:10 – 0:25** | 15s | Open the project workspace. Show uploaded scientific PDFs with `ready` status, click **Upload** briefly (or show the batch uploader + live pipeline stages `extract_claims → retrieve → nli` completing). | *"Researchers create a project, upload PDF or plain-text papers, and launch the three-stage asynchronous pipeline: verbatim claim extraction, dense semantic retrieval, and calibrated three-way NLI classification — entailment, contradiction, or neutral."* |
| **0:25 – 0:45** | 20s | Pan and zoom the **Evidence Map** (highlight green Entailment and red Contradiction edges). Scroll the **Big Picture** synthesis card. Toggle the **Contradiction** filter to isolate conflicting findings. | *"Once analysis finishes, the Big Picture summarizes core consensus and conflicts, while the interactive Evidence Map connects every claim to supporting and contradicting passages across documents. Filtering instantly isolates disagreements or claims with explicit no-evidence states."* |
| **0:45 – 1:05** | 20s | Click a contradicting claim node to open the fullscreen **Claim Inspector**. Show the highlighted source quote, confidence score, and click **"Open in PDF"** to reveal the native Chrome PDF viewer with quote search. Override an NLI label (`user_label`) showing the original `model_label` stays preserved. | *"Clicking any claim opens the Claim Inspector with verbatim excerpts, confidence scores, and a native PDF viewer anchored to the source page. Researchers can override any model verdict while preserving the original NLI prediction for full auditability, or export results to JSON and CSV."* |
| **1:05 – 1:18** | 13s | Run **Quick Claim Verification** (type a short custom claim and click Verify to show real-time cross-document NLI verdicts). Quickly switch to mobile viewport (`375×812`) showing bottom tab bar, card layout, and dark/light theme toggle. | *"Users can also verify arbitrary hypotheses against their corpus in real time, and switch seamlessly to mobile devices with an adaptive WCAG AA layout."* |
| **1:18 – 1:30** | 12s | Switch to Tab 2: Live **Swagger UI** (`/docs`) showing `/api/v1` endpoints, then show `/health` JSON with active ML models on GCP Cloud Run. End on a clean title card with GitHub URL & live URL. | *"All capabilities are exposed through a validated OpenAPI 3.1 REST API deployed on Google Cloud Run and Cloud SQL with self-hosted multilingual ML models. Thank you for watching."* |

---

## Export & Upload Guidelines (EHU §7.9 & Final Checklist)

1. Export as `FactMap_Scholar_Demo_Kanoplich_Bahdan.mp4` (`< 50 MB`, 1080p).
2. Upload as **Unlisted YouTube video** OR **Public (anyone with link) Google Drive video**.
3. Verify the video link opens in an Incognito browser without login!
4. Paste the verified link into:
   - `APPENDIX 1` / Electronic Appendix `1e` of the Explanatory Note (currently marked with placeholder `[INSERT PUBLIC DEMO VIDEO LINK]`).
   - The final slide of the Defense Presentation.
   - The **Additional Resources** field when uploading to `https://talpykla.elaba.lt`.
