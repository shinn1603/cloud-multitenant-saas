#!/bin/bash
# Week 1 Foundation Cleanup Script (Nguyen Phuoc Tho - 24110343)
# Safely deletes all object versions + delete markers in the versioned S3 bucket,
# then deletes the S3 bucket and DynamoDB table to keep Learner Lab budget clean.

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Cleanup failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
TABLE_NAME="MultiTenantSaaSData"

echo "================================================================="
echo " Week 1 Foundation Cleanup — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo "================================================================="

if [[ "$REGION" != "us-east-1" && "$REGION" != "us-west-2" ]]; then
  echo "[ERROR] Region '$REGION' is not allowed. Learner Lab permits only us-east-1 or us-west-2." >&2
  exit 1
fi

ACCOUNT_ID=$(aws sts get-caller-identity --region "$REGION" --query 'Account' --output text)
BUCKET_NAME="saas-artifacts-${ACCOUNT_ID}-${REGION}"
echo "[OK] AWS Account ID: $ACCOUNT_ID | Region: $REGION"

# 1. Clean up versioned S3 Bucket (all Versions and DeleteMarkers in batches of 1000)
if aws s3api head-bucket --bucket "$BUCKET_NAME" 2>/dev/null; then
  echo "[CLEAN] Emptying all object versions and delete markers in s3://${BUCKET_NAME}..."
  while true; do
    PAYLOAD=$(aws s3api list-object-versions \
      --bucket "$BUCKET_NAME" \
      --region "$REGION" \
      --max-items 1000 \
      --output json | python3 -c "
import sys, json
data = json.load(sys.stdin)
objs = []
for v in data.get('Versions', []):
    objs.append({'Key': v['Key'], 'VersionId': v['VersionId']})
for dm in data.get('DeleteMarkers', []):
    objs.append({'Key': dm['Key'], 'VersionId': dm['VersionId']})
print(json.dumps({'Objects': objs[:1000], 'Quiet': True}) if objs else '')
")
    if [[ -z "$PAYLOAD" ]]; then
      break
    fi
    DEL_RES=$(aws s3api delete-objects \
      --bucket "$BUCKET_NAME" \
      --region "$REGION" \
      --delete "$PAYLOAD" \
      --output json)
    ERR_COUNT=$(echo "$DEL_RES" | python3 -c "import sys, json; print(len(json.load(sys.stdin).get('Errors', [])))")
    if [[ "$ERR_COUNT" != "0" ]]; then
      echo "[ERROR] Failed deleting some S3 object versions: $DEL_RES" >&2
      exit 1
    fi
  done

  echo "[DELETE] Deleting S3 bucket: s3://${BUCKET_NAME}"
  aws s3api delete-bucket --bucket "$BUCKET_NAME" --region "$REGION"
  echo "[OK] Deleted S3 bucket: s3://${BUCKET_NAME}"
else
  echo "[SKIP] S3 bucket does not exist: s3://${BUCKET_NAME}"
fi

# 2. Delete DynamoDB Table if it exists
if aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "[DELETE] Deleting DynamoDB table: $TABLE_NAME"
  aws dynamodb delete-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null
  echo "[WAIT] Waiting for DynamoDB table deletion..."
  aws dynamodb wait table-not-exists --table-name "$TABLE_NAME" --region "$REGION"
  echo "[OK] Deleted DynamoDB table: $TABLE_NAME"
else
  echo "[SKIP] DynamoDB table does not exist: $TABLE_NAME"
fi

echo "================================================================="
echo " Cleanup Completed Successfully (Account: $ACCOUNT_ID | $REGION)"
echo "================================================================="
