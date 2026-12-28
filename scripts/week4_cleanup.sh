#!/bin/bash
# Week 4 Full Resource Cleanup Script — Serverless Multi-Tenant SaaS (24110343)
# Deletes all project resources across Weeks 1-4:
#   1. CloudFormation Stack (MultiTenantSaaS-CFN)
#   2. Week 2 CLI resources (Usage Plans, API Keys, REST API, 3 Lambdas, Log Groups, SSM secret)
#   3. Week 1 Foundation (Versioned S3 bucket + MultiTenantSaaSData DynamoDB table)
#   4. Post-cleanup verification audit confirming zero project resources remain.

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Week 4 cleanup failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
DRY_RUN="false"
if [[ "${2:-}" == "--dry-run" || "${1:-}" == "--dry-run" ]]; then
  DRY_RUN="true"
  if [[ "${1:-}" == "--dry-run" ]]; then
    REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}"
  fi
fi
STACK_NAME="${STACK_NAME:-MultiTenantSaaS-CFN}"
SSM_PARAM_NAME="${JWT_SECRET_PARAM:-/multitenant-saas/jwt-secret}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "================================================================="
echo " Week 4 Full Resource Cleanup — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo " Mode             : $([[ "$DRY_RUN" == "true" ]] && echo 'DRY-RUN (no deletions)' || echo 'LIVE DELETE')"
echo "================================================================="

if [[ "$REGION" != "us-east-1" && "$REGION" != "us-west-2" ]]; then
  echo "[ERROR] Region '$REGION' is not allowed. Learner Lab permits only us-east-1 or us-west-2." >&2
  exit 1
fi

ACCOUNT_ID=$(aws sts get-caller-identity --region "$REGION" --query 'Account' --output text)
BUCKET_NAME="saas-artifacts-${ACCOUNT_ID}-${REGION}"
echo "[OK] Account ID: $ACCOUNT_ID | Region: $REGION | Stack: $STACK_NAME"

# 1. Delete CloudFormation Stack (CFN Lambdas, API GW, Usage Plans, Dashboard, Alarms, CFN Table)
if aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" >/dev/null 2>&1; then
  if [[ "$DRY_RUN" == "true" ]]; then
    echo "[DRY-RUN] Would delete CloudFormation stack: $STACK_NAME"
  else
    echo "[DELETE] Deleting CloudFormation stack: $STACK_NAME"
    aws cloudformation delete-stack --stack-name "$STACK_NAME" --region "$REGION"
    echo "[WAIT] Waiting for CloudFormation stack deletion..."
    aws cloudformation wait stack-delete-complete --stack-name "$STACK_NAME" --region "$REGION"
    echo "[OK] Deleted CloudFormation stack: $STACK_NAME"
  fi
else
  echo "[SKIP] CloudFormation stack not found: $STACK_NAME"
fi

# 2. Delete Week 2 CLI Usage Plans, API Keys, and REST API (exact project names only)
for plan_name in "MultiTenantSaaS-FREE" "MultiTenantSaaS-PRO"; do
  PLAN_ID=$(aws apigateway get-usage-plans --region "$REGION" \
    --query "items[?name=='${plan_name}'].id | [0]" --output text)
  if [[ -n "$PLAN_ID" && "$PLAN_ID" != "None" ]]; then
    if [[ "$DRY_RUN" == "true" ]]; then
      echo "[DRY-RUN] Would unlink keys/stages and delete Usage Plan: $plan_name ($PLAN_ID)"
      continue
    fi
    for key_id in $(aws apigateway get-usage-plan-keys --usage-plan-id "$PLAN_ID" --region "$REGION" \
      --query 'items[].id' --output text); do
      [[ -z "$key_id" || "$key_id" == "None" ]] && continue
      aws apigateway delete-usage-plan-key --usage-plan-id "$PLAN_ID" --key-id "$key_id" --region "$REGION" >/dev/null
    done
    for stage_ref in $(aws apigateway get-usage-plan --usage-plan-id "$PLAN_ID" --region "$REGION" \
      --query 'apiStages[].[apiId,stage]' --output text | awk 'NF==2 {print $1":"$2}'); do
      [[ -z "$stage_ref" || "$stage_ref" == "None:"* ]] && continue
      aws apigateway update-usage-plan --usage-plan-id "$PLAN_ID" \
        --patch-operations "op=remove,path=/apiStages,value=${stage_ref}" --region "$REGION" >/dev/null
    done
    aws apigateway delete-usage-plan --usage-plan-id "$PLAN_ID" --region "$REGION"
    echo "[OK] Deleted Week 2 Usage Plan: $plan_name ($PLAN_ID)"
  else
    echo "[SKIP] Usage Plan not found: $plan_name"
  fi
done

for key_name in "saas-key-acme-free" "saas-key-beta-pro" "saas-key-globex-free"; do
  KEY_ID=$(aws apigateway get-api-keys --name-query "$key_name" --region "$REGION" \
    --query "items[?name=='${key_name}'].id | [0]" --output text)
  if [[ -n "$KEY_ID" && "$KEY_ID" != "None" ]]; then
    if [[ "$DRY_RUN" == "true" ]]; then
      echo "[DRY-RUN] Would delete Week 2 API Key: $key_name ($KEY_ID)"
    else
      aws apigateway delete-api-key --api-key "$KEY_ID" --region "$REGION"
      echo "[OK] Deleted Week 2 API Key: $key_name ($KEY_ID)"
    fi
  else
    echo "[SKIP] API Key not found: $key_name"
  fi
done

W2_API_ID=$(aws apigateway get-rest-apis --region "$REGION" \
  --query "items[?name=='MultiTenantSaaS-API'].id | [0]" --output text)
if [[ -n "$W2_API_ID" && "$W2_API_ID" != "None" ]]; then
  if [[ "$DRY_RUN" == "true" ]]; then
    echo "[DRY-RUN] Would delete Week 2 REST API: MultiTenantSaaS-API ($W2_API_ID)"
  else
    aws apigateway delete-rest-api --rest-api-id "$W2_API_ID" --region "$REGION"
    echo "[OK] Deleted Week 2 REST API: MultiTenantSaaS-API ($W2_API_ID)"
  fi
else
  echo "[SKIP] REST API not found: MultiTenantSaaS-API"
fi

# 3. Delete Week 2 CLI Lambda functions & their Log Groups (never touch unrelated Lambdas)
for fn_name in "MultiTenantSaaS-AuthFunction" "MultiTenantSaaS-AuthorizerFunction" "MultiTenantSaaS-ItemsFunction"; do
  if aws lambda get-function --function-name "$fn_name" --region "$REGION" >/dev/null 2>&1; then
    if [[ "$DRY_RUN" == "true" ]]; then
      echo "[DRY-RUN] Would delete Week 2 Lambda: $fn_name"
    else
      aws lambda delete-function --function-name "$fn_name" --region "$REGION"
      echo "[OK] Deleted Week 2 Lambda: $fn_name"
    fi
  else
    echo "[SKIP] Lambda not found: $fn_name"
  fi
  LOG_GROUP="/aws/lambda/${fn_name}"
  if aws logs describe-log-groups --log-group-name-prefix "$LOG_GROUP" --region "$REGION" \
    --query "logGroups[?logGroupName=='${LOG_GROUP}'].logGroupName | [0]" --output text | grep -q "^${LOG_GROUP}$"; then
    if [[ "$DRY_RUN" == "true" ]]; then
      echo "[DRY-RUN] Would delete Log Group: $LOG_GROUP"
    else
      aws logs delete-log-group --log-group-name "$LOG_GROUP" --region "$REGION"
      echo "[OK] Deleted Log Group: $LOG_GROUP"
    fi
  fi
done

# 4. Delete SSM Parameter Store JWT_SECRET
if aws ssm get-parameter --name "$SSM_PARAM_NAME" --region "$REGION" >/dev/null 2>&1; then
  if [[ "$DRY_RUN" == "true" ]]; then
    echo "[DRY-RUN] Would delete SSM parameter: $SSM_PARAM_NAME"
  else
    aws ssm delete-parameter --name "$SSM_PARAM_NAME" --region "$REGION"
    echo "[OK] Deleted SSM parameter: $SSM_PARAM_NAME"
  fi
else
  echo "[SKIP] SSM parameter not found: $SSM_PARAM_NAME"
fi

# 5. Delete Week 1 Foundation (Versioned S3 bucket + MultiTenantSaaSData DynamoDB table)
if [[ "$DRY_RUN" == "true" ]]; then
  echo "[DRY-RUN] Would run week1_cleanup.sh to empty/delete s3://${BUCKET_NAME} and MultiTenantSaaSData"
else
  bash "${SCRIPT_DIR}/week1_cleanup.sh" "$REGION"
fi

# 6. Post-cleanup verification
echo "-----------------------------------------------------------------"
echo " Post-Cleanup Verification Audit (Project: MultiTenantSaaS)"
echo "-----------------------------------------------------------------"
REM_STACK=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" >/dev/null 2>&1 && echo 1 || echo 0)
REM_LAMBDA=$(aws lambda list-functions --region "$REGION" \
  --query "length(Functions[?starts_with(FunctionName, 'MultiTenantSaaS')])" --output text)
REM_API=$(aws apigateway get-rest-apis --region "$REGION" \
  --query "length(items[?starts_with(name, 'MultiTenantSaaS')])" --output text)
REM_DDB=$(aws dynamodb list-tables --region "$REGION" \
  --query "length(TableNames[?starts_with(@, 'MultiTenantSaaS')])" --output text)
REM_ALARMS=$(aws cloudwatch describe-alarms --alarm-name-prefix "MultiTenantSaaS" --region "$REGION" \
  --query "length(MetricAlarms)" --output text)
REM_SSM=$(aws ssm get-parameter --name "$SSM_PARAM_NAME" --region "$REGION" >/dev/null 2>&1 && echo 1 || echo 0)
REM_S3=$(aws s3api head-bucket --bucket "$BUCKET_NAME" >/dev/null 2>&1 && echo 1 || echo 0)

echo "[CHECK] Remaining CFN Stack ($STACK_NAME) : $REM_STACK"
echo "[CHECK] Remaining MultiTenantSaaS Lambdas : $REM_LAMBDA"
echo "[CHECK] Remaining MultiTenantSaaS APIs    : $REM_API"
echo "[CHECK] Remaining MultiTenantSaaS Tables  : $REM_DDB"
echo "[CHECK] Remaining MultiTenantSaaS Alarms  : $REM_ALARMS"
echo "[CHECK] Remaining SSM JWT Parameter       : $REM_SSM"
echo "[CHECK] Remaining S3 Artifact Bucket      : $REM_S3"
echo "================================================================="
echo " Week 4 Cleanup Completed (Account: $ACCOUNT_ID | $REGION)"
echo "================================================================="
