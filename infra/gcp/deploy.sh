#!/usr/bin/env bash
# FactMap Scholar — Idempotent Google Cloud Platform (GCP) deployment script.
# Designed to run in Google Cloud Shell or any local terminal with `gcloud` authenticated.
#
# Architecture:
#   - Cloud Run (`factmap-web`): React/Vite SPA served by Nginx on port 8080 (Always Free Tier)
#   - Cloud Run (`factmap-api`): FastAPI + multilingual NLI/Embedding ML pipeline (Always Free Tier)
#   - Cloud SQL (`factmap-pg`): Managed PostgreSQL 16 (30-day Free Trial), private Unix socket only
#   - Secret Manager: `factmap-database-url`, `factmap-jwt-secret` (2 of 6 Always Free versions)
#   - Artifact Registry: Docker repository with automatic keep-latest-2 cleanup policy
#
# Usage (real multilingual Transformer ML models — default):
#   PROJECT_ID="your-gcp-project-id" bash infra/gcp/deploy.sh
#
# Usage (fast lightweight smoke deploy without PyTorch):
#   PROJECT_ID="your-gcp-project-id" ML_MODE=stub bash infra/gcp/deploy.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${REGION:-europe-west1}"
SQL_INSTANCE="${SQL_INSTANCE:-factmap-pg}"
DB_NAME="${DB_NAME:-factmap}"
DB_USER="${DB_USER:-factmap}"
AR_REPO="${AR_REPO:-factmap-scholar}"
API_SERVICE="${API_SERVICE:-factmap-api}"
WEB_SERVICE="${WEB_SERVICE:-factmap-web}"
SA_NAME="${SA_NAME:-factmap-api-sa}"

# ML configuration: "transformers" (real multilingual models) or "stub" (fast lightweight test)
ML_MODE="${ML_MODE:-transformers}"
LOCAL_LLM_ENABLED="${LOCAL_LLM_ENABLED:-true}"
EMBEDDING_MODEL="${EMBEDDING_MODEL:-intfloat/multilingual-e5-small}"
NLI_MODEL="${NLI_MODEL:-MoritzLaurer/mDeBERTa-v3-base-mnli-xnli}"
LOCAL_LLM_FILENAME="${LOCAL_LLM_FILENAME:-qwen2.5-3b-instruct-q4_k_m.gguf}"
LOCAL_LLM_URL="${LOCAL_LLM_URL:-https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/${LOCAL_LLM_FILENAME}}"
NLI_CLASS_WEIGHTS="${NLI_CLASS_WEIGHTS:-1.0,0.85,1.2}"
NLI_MIN_CONFIDENCE="${NLI_MIN_CONFIDENCE:-0.70}"
MIN_RETRIEVAL_SCORE="${MIN_RETRIEVAL_SCORE:-0.78}"
MAX_CLAIMS_PER_DOC="${MAX_CLAIMS_PER_DOC:-6}"
PASSAGE_TARGET_CHARS="${PASSAGE_TARGET_CHARS:-420}"
TOP_K="${TOP_K:-2}"
ML_BATCH_SIZE="${ML_BATCH_SIZE:-3}"
# Optional external LLM override: Groq Free Tier or Gemini (overrides bundled local LLM when set)
GROQ_API_KEY="${GROQ_API_KEY:-}"
GROQ_MODEL="${GROQ_MODEL:-llama-3.3-70b-versatile}"
GEMINI_API_KEY="${GEMINI_API_KEY:-}"
GEMINI_MODEL="${GEMINI_MODEL:-gemini-2.5-flash}"

if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "ERROR: PROJECT_ID is not set. Run:" >&2
  echo "  PROJECT_ID=\"your-gcp-project-id\" bash infra/gcp/deploy.sh" >&2
  exit 1
fi

if [[ "${ML_MODE}" != "transformers" && "${ML_MODE}" != "stub" ]]; then
  echo "ERROR: ML_MODE must be 'transformers' or 'stub' (got '${ML_MODE}')." >&2
  exit 1
fi

echo "==> Configuring gcloud project: ${PROJECT_ID} (region: ${REGION}, ML_MODE: ${ML_MODE})"
gcloud config set project "${PROJECT_ID}" >/dev/null

echo "==> Step 1/8: Enabling required GCP APIs"
gcloud services enable \
  run.googleapis.com \
  sqladmin.googleapis.com \
  secretmanager.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  iam.googleapis.com \
  --project="${PROJECT_ID}"

echo "==> Step 2/8: Verifying Cloud SQL instance '${SQL_INSTANCE}'"
if ! gcloud sql instances describe "${SQL_INSTANCE}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  cat >&2 <<EOF

ERROR: Cloud SQL instance '${SQL_INSTANCE}' does not exist in project '${PROJECT_ID}'.

To use the \$0 30-day Cloud SQL Free Trial (avoiding accidental paid provisioning):
  1. Open Google Cloud Console -> SQL -> "Create free instance" (30-day Free Trial)
  2. Choose PostgreSQL 16, Instance ID: ${SQL_INSTANCE}, Region: ${REGION}
  3. Under Connections -> Networking, leave Authorized Networks EMPTY (blocks external TCP 5432)
  4. Wait until the instance status is RUNNABLE, then re-run this script.

EOF
  exit 1
fi

SQL_CONN_NAME="$(gcloud sql instances describe "${SQL_INSTANCE}" \
  --project="${PROJECT_ID}" \
  --format='value(connectionName)')"
AUTH_NETS="$(gcloud sql instances describe "${SQL_INSTANCE}" \
  --project="${PROJECT_ID}" \
  --format='value(settings.ipConfiguration.authorizedNetworks)')"

echo "    Cloud SQL connectionName: ${SQL_CONN_NAME}"
if [[ -n "${AUTH_NETS}" ]]; then
  echo "    WARNING: Cloud SQL has external Authorized Networks configured (${AUTH_NETS})."
  echo "             For least-privilege security, clear Authorized Networks in Cloud SQL -> Connections."
else
  echo "    Network security OK: Cloud SQL Authorized Networks is empty (external port 5432 blocked)."
fi

if ! gcloud sql databases describe "${DB_NAME}" \
  --instance="${SQL_INSTANCE}" \
  --project="${PROJECT_ID}" >/dev/null 2>&1; then
  echo "    Creating database '${DB_NAME}'"
  gcloud sql databases create "${DB_NAME}" \
    --instance="${SQL_INSTANCE}" \
    --project="${PROJECT_ID}"
fi

echo "==> Step 3/8: Ensuring least-privilege Service Account '${SA_NAME}'"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
if ! gcloud iam service-accounts describe "${SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${SA_NAME}" \
    --display-name="FactMap Scholar API Runtime SA" \
    --project="${PROJECT_ID}"
fi

gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/cloudsql.client" \
  --condition=None >/dev/null

gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="roles/secretmanager.secretAccessor" \
  --condition=None >/dev/null

# New GCP projects no longer grant roles/editor to the default Compute SA used by Cloud Build.
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
CB_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
for cb_role in \
  roles/cloudbuild.builds.builder \
  roles/storage.objectViewer \
  roles/artifactregistry.writer \
  roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${CB_SA}" \
    --role="${cb_role}" \
    --condition=None >/dev/null
done
echo "    Cloud Build SA roles configured (${CB_SA}); waiting 15s for IAM propagation..."
sleep 15

echo "==> Step 4/8: Provisioning secrets in Google Cloud Secret Manager (idempotent, 2 active versions)"
if ! gcloud secrets describe factmap-jwt-secret --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud secrets create factmap-jwt-secret \
    --replication-policy="automatic" \
    --project="${PROJECT_ID}"
  openssl rand -base64 48 | tr -d '\n' | \
    gcloud secrets versions add factmap-jwt-secret --data-file=- --project="${PROJECT_ID}" >/dev/null
  echo "    Created secret: factmap-jwt-secret"
else
  echo "    Secret 'factmap-jwt-secret' already exists (preserving existing version)."
fi

if ! gcloud secrets describe factmap-database-url --project="${PROJECT_ID}" >/dev/null 2>&1; then
  DB_PASS="$(openssl rand -hex 20)"
  if gcloud sql users list --instance="${SQL_INSTANCE}" --project="${PROJECT_ID}" --format='value(name)' | grep -qx "${DB_USER}"; then
    gcloud sql users set-password "${DB_USER}" \
      --instance="${SQL_INSTANCE}" \
      --password="${DB_PASS}" \
      --project="${PROJECT_ID}" >/dev/null
  else
    gcloud sql users create "${DB_USER}" \
      --instance="${SQL_INSTANCE}" \
      --password="${DB_PASS}" \
      --project="${PROJECT_ID}" >/dev/null
  fi
  gcloud secrets create factmap-database-url \
    --replication-policy="automatic" \
    --project="${PROJECT_ID}"
  printf '%s' "postgresql+psycopg://${DB_USER}:${DB_PASS}@/${DB_NAME}?host=/cloudsql/${SQL_CONN_NAME}" | \
    gcloud secrets versions add factmap-database-url --data-file=- --project="${PROJECT_ID}" >/dev/null
  unset DB_PASS
  echo "    Created secret: factmap-database-url (Cloud SQL Unix socket)"
else
  echo "    Secret 'factmap-database-url' already exists (preserving existing version)."
fi

API_SECRETS="DATABASE_URL=factmap-database-url:latest,JWT_SECRET=factmap-jwt-secret:latest"
if [[ -n "${GROQ_API_KEY}" ]]; then
  if ! gcloud secrets describe factmap-groq-api-key --project="${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud secrets create factmap-groq-api-key \
      --replication-policy="automatic" \
      --project="${PROJECT_ID}"
  fi
  printf '%s' "${GROQ_API_KEY}" | \
    gcloud secrets versions add factmap-groq-api-key --data-file=- --project="${PROJECT_ID}" >/dev/null
  API_SECRETS="${API_SECRETS},GROQ_API_KEY=factmap-groq-api-key:latest"
  echo "    Stored secret: factmap-groq-api-key (Groq Free Tier)"
elif gcloud secrets describe factmap-groq-api-key --project="${PROJECT_ID}" >/dev/null 2>&1; then
  API_SECRETS="${API_SECRETS},GROQ_API_KEY=factmap-groq-api-key:latest"
  echo "    Secret 'factmap-groq-api-key' already exists (attaching to Cloud Run)."
fi

if [[ -n "${GEMINI_API_KEY}" ]]; then
  if ! gcloud secrets describe factmap-gemini-api-key --project="${PROJECT_ID}" >/dev/null 2>&1; then
    gcloud secrets create factmap-gemini-api-key \
      --replication-policy="automatic" \
      --project="${PROJECT_ID}"
  fi
  printf '%s' "${GEMINI_API_KEY}" | \
    gcloud secrets versions add factmap-gemini-api-key --data-file=- --project="${PROJECT_ID}" >/dev/null
  API_SECRETS="${API_SECRETS},GEMINI_API_KEY=factmap-gemini-api-key:latest"
  echo "    Stored secret: factmap-gemini-api-key (Google AI Studio)"
elif gcloud secrets describe factmap-gemini-api-key --project="${PROJECT_ID}" >/dev/null 2>&1; then
  API_SECRETS="${API_SECRETS},GEMINI_API_KEY=factmap-gemini-api-key:latest"
  echo "    Secret 'factmap-gemini-api-key' already exists (attaching to Cloud Run)."
fi

echo "==> Step 5/8: Ensuring Artifact Registry repo '${AR_REPO}' + keep-latest-2 cleanup policy"
if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --location="${REGION}" \
  --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --repository-format="docker" \
    --location="${REGION}" \
    --description="FactMap Scholar container images" \
    --project="${PROJECT_ID}"
fi

gcloud artifacts repositories set-cleanup-policies "${AR_REPO}" \
  --location="${REGION}" \
  --policy="${REPO_ROOT}/infra/gcp/artifact-cleanup-policy.json" \
  --no-dry-run \
  --project="${PROJECT_ID}" >/dev/null

TAG="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || date +%Y%m%d%H%M%S)"
IMAGE_BASE="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}"
API_IMAGE="${IMAGE_BASE}/${API_SERVICE}:${TAG}"
WEB_IMAGE="${IMAGE_BASE}/${WEB_SERVICE}:${TAG}"

echo "==> Step 6/8: Building & deploying Backend API (${API_IMAGE})"
if [[ "${ML_MODE}" == "transformers" ]]; then
  INSTALL_ML="true"
  PRELOAD_ML_MODELS="true"
  if [[ "${LOCAL_LLM_ENABLED}" == "true" ]]; then
    INSTALL_LOCAL_LLM="true"
    API_CPU="4"
    API_MEMORY="6Gi"
    API_TIMEOUT="600"
    LOCAL_LLM_VARS="@LOCAL_LLM_MODEL_PATH=/app/.cache/gguf/${LOCAL_LLM_FILENAME}@LOCAL_LLM_N_CTX=1024@LOCAL_LLM_THREADS=${API_CPU}"
  else
    INSTALL_LOCAL_LLM="false"
    API_CPU="2"
    API_MEMORY="4Gi"
    API_TIMEOUT="300"
    LOCAL_LLM_VARS=""
  fi
  CPU_THROTTLE_FLAG="--no-cpu-throttling"
else
  INSTALL_ML="false"
  PRELOAD_ML_MODELS="false"
  INSTALL_LOCAL_LLM="false"
  API_CPU="1"
  API_MEMORY="512Mi"
  API_TIMEOUT="120"
  LOCAL_LLM_VARS=""
  CPU_THROTTLE_FLAG="--cpu-throttling"
fi

gcloud builds submit "${REPO_ROOT}/backend" \
  --project="${PROJECT_ID}" \
  --config="${REPO_ROOT}/infra/gcp/cloudbuild.backend.yaml" \
  --substitutions="_IMAGE=${API_IMAGE},_INSTALL_ML=${INSTALL_ML},_PRELOAD_ML_MODELS=${PRELOAD_ML_MODELS},_INSTALL_LOCAL_LLM=${INSTALL_LOCAL_LLM},_EMBEDDING_MODEL=${EMBEDDING_MODEL},_NLI_MODEL=${NLI_MODEL},_LOCAL_LLM_URL=${LOCAL_LLM_URL},_LOCAL_LLM_FILENAME=${LOCAL_LLM_FILENAME}"

WEB_URL_REGIONAL="https://${WEB_SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app"
API_URL_REGIONAL="https://${API_SERVICE}-${PROJECT_NUMBER}.${REGION}.run.app"

EXISTING_WEB_URL="$(gcloud run services describe "${WEB_SERVICE}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --format='value(status.url)' 2>/dev/null || true)"
if [[ -n "${EXISTING_WEB_URL}" && "${EXISTING_WEB_URL}" != "${WEB_URL_REGIONAL}" ]]; then
  INITIAL_CORS="${WEB_URL_REGIONAL},${EXISTING_WEB_URL}"
else
  INITIAL_CORS="${WEB_URL_REGIONAL}"
fi

if [[ "${PRELOAD_ML_MODELS}" == "true" ]]; then
  HF_OFFLINE_VARS="@HF_HUB_OFFLINE=1@TRANSFORMERS_OFFLINE=1"
else
  HF_OFFLINE_VARS=""
fi

gcloud run deploy "${API_SERVICE}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --image="${API_IMAGE}" \
  --platform="managed" \
  --service-account="${SA_EMAIL}" \
  --add-cloudsql-instances="${SQL_CONN_NAME}" \
  --set-secrets="${API_SECRETS}" \
  --set-env-vars="^@^ML_BACKEND=${ML_MODE}@EMBEDDING_MODEL=${EMBEDDING_MODEL}@NLI_MODEL=${NLI_MODEL}@NLI_CLASS_WEIGHTS=${NLI_CLASS_WEIGHTS}@NLI_MIN_CONFIDENCE=${NLI_MIN_CONFIDENCE}@MIN_RETRIEVAL_SCORE=${MIN_RETRIEVAL_SCORE}@MAX_CLAIMS_PER_DOC=${MAX_CLAIMS_PER_DOC}@PASSAGE_TARGET_CHARS=${PASSAGE_TARGET_CHARS}@TOP_K=${TOP_K}@GROQ_MODEL=${GROQ_MODEL}@GEMINI_MODEL=${GEMINI_MODEL}@ML_BATCH_SIZE=${ML_BATCH_SIZE}@OMP_NUM_THREADS=${API_CPU}@MKL_NUM_THREADS=${API_CPU}@OPENBLAS_NUM_THREADS=${API_CPU}@TOKENIZERS_PARALLELISM=false@ML_PREWARM=true${HF_OFFLINE_VARS}${LOCAL_LLM_VARS}@CORS_ORIGINS=${INITIAL_CORS}@LOG_LEVEL=INFO" \
  --port="8000" \
  --cpu="${API_CPU}" \
  --memory="${API_MEMORY}" \
  --timeout="${API_TIMEOUT}" \
  --concurrency="20" \
  ${CPU_THROTTLE_FLAG} \
  --min-instances="0" \
  --max-instances="2" \
  --ingress="all" \
  --allow-unauthenticated

echo "==> Step 7/8: Building & deploying Frontend SPA (${WEB_IMAGE})"
gcloud builds submit "${REPO_ROOT}/frontend" \
  --project="${PROJECT_ID}" \
  --config="${REPO_ROOT}/infra/gcp/cloudbuild.frontend.yaml" \
  --substitutions="_IMAGE=${WEB_IMAGE},_VITE_API_BASE_URL=${API_URL_REGIONAL},_NGINX_CONF=nginx.cloudrun.conf"

gcloud run deploy "${WEB_SERVICE}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --image="${WEB_IMAGE}" \
  --platform="managed" \
  --port="8080" \
  --cpu="1" \
  --memory="256Mi" \
  --min-instances="0" \
  --max-instances="2" \
  --ingress="all" \
  --allow-unauthenticated

WEB_URL_LEGACY="$(gcloud run services describe "${WEB_SERVICE}" \
  --region="${REGION}" \
  --project="${PROJECT_ID}" \
  --format='value(status.url)')"
if [[ -n "${WEB_URL_LEGACY}" && "${WEB_URL_LEGACY}" != "${WEB_URL_REGIONAL}" ]]; then
  CORS_ORIGINS_VALUE="${WEB_URL_REGIONAL},${WEB_URL_LEGACY}"
else
  CORS_ORIGINS_VALUE="${WEB_URL_REGIONAL}"
fi

if [[ "${CORS_ORIGINS_VALUE}" != "${INITIAL_CORS}" ]]; then
  echo "==> Step 8/8: Tightening API CORS_ORIGINS to Cloud Run web origins"
  gcloud run services update "${API_SERVICE}" \
    --project="${PROJECT_ID}" \
    --region="${REGION}" \
    --update-env-vars="^@^CORS_ORIGINS=${CORS_ORIGINS_VALUE}" >/dev/null
else
  echo "==> Step 8/8: API CORS_ORIGINS already matches Cloud Run web origins"
fi

echo ""
echo "==> Running live health checks"
curl -fsS "${API_URL_REGIONAL}/health"
echo ""
WEB_HTTP_CODE="$(curl -fsS -o /dev/null -w '%{http_code}' "${WEB_URL_REGIONAL}/")"
echo "Frontend HTTP ${WEB_HTTP_CODE} (${WEB_URL_REGIONAL}/)"

cat <<EOF

====================================================================
FactMap Scholar is LIVE on Google Cloud Platform!
  Web app (Frontend):  ${WEB_URL_REGIONAL}
  API (Backend):       ${API_URL_REGIONAL}
  Swagger UI:          ${API_URL_REGIONAL}/docs
  ReDoc:               ${API_URL_REGIONAL}/redoc
  Health check:        ${API_URL_REGIONAL}/health
  Prometheus metrics:  ${API_URL_REGIONAL}/metrics
  Cloud SQL instance:  ${SQL_CONN_NAME} (private Unix socket only)
  ML mode:             ${ML_MODE}
====================================================================
EOF
