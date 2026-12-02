#!/usr/bin/env bash
# FactMap Scholar — Teardown / Cleanup script for Google Cloud Platform (GCP).
# Run after the review window (after December 23) so zero paid/temporary resources remain.
#
# Usage:
#   PROJECT_ID="your-gcp-project-id" bash infra/gcp/teardown.sh

set -euo pipefail

PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${REGION:-europe-west1}"
SQL_INSTANCE="${SQL_INSTANCE:-factmap-pg}"
AR_REPO="${AR_REPO:-factmap-scholar}"
API_SERVICE="${API_SERVICE:-factmap-api}"
WEB_SERVICE="${WEB_SERVICE:-factmap-web}"
SA_NAME="${SA_NAME:-factmap-api-sa}"

if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "ERROR: PROJECT_ID is not set." >&2
  exit 1
fi

echo "==> Deleting Cloud Run services in ${PROJECT_ID} (${REGION})"
gcloud run services delete "${WEB_SERVICE}" --region="${REGION}" --project="${PROJECT_ID}" --quiet || true
gcloud run services delete "${API_SERVICE}" --region="${REGION}" --project="${PROJECT_ID}" --quiet || true

echo "==> Deleting Cloud SQL instance '${SQL_INSTANCE}'"
gcloud sql instances delete "${SQL_INSTANCE}" --project="${PROJECT_ID}" --quiet || true

echo "==> Deleting Secret Manager secrets"
gcloud secrets delete factmap-database-url --project="${PROJECT_ID}" --quiet || true
gcloud secrets delete factmap-jwt-secret --project="${PROJECT_ID}" --quiet || true

echo "==> Deleting Artifact Registry repository '${AR_REPO}'"
gcloud artifacts repositories delete "${AR_REPO}" --location="${REGION}" --project="${PROJECT_ID}" --quiet || true

echo "==> Deleting Service Account '${SA_NAME}'"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud iam service-accounts delete "${SA_EMAIL}" --project="${PROJECT_ID}" --quiet || true

echo ""
echo "==> Cleanup complete. Verify remaining billable resources:"
echo "    gcloud run services list --project=${PROJECT_ID}"
echo "    gcloud sql instances list --project=${PROJECT_ID}"
echo "    gcloud artifacts repositories list --project=${PROJECT_ID}"
echo "    gcloud secrets list --project=${PROJECT_ID}"
