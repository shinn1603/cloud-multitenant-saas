#!/bin/bash
# Week 2 Core Deployment Script — Serverless Multi-Tenant SaaS (24110343)
# Deploys: SSM Parameter Store JWT_SECRET, 3 Python 3.12 Lambdas (LabRole),
# API Gateway REST API v1, Lambda Authorizer, 2 Usage Plans (FREE/PRO), and 3 API Keys.

set -Eeuo pipefail
export AWS_PAGER=""
trap 'echo "[ERROR] Script failed at line $LINENO" >&2' ERR

REGION="${1:-${AWS_REGION:-${AWS_DEFAULT_REGION:-us-east-1}}}"
STAGE_NAME="${STAGE_NAME:-prod}"
TABLE_NAME="${TABLE_NAME:-MultiTenantSaaSData}"
SSM_PARAM_NAME="${JWT_SECRET_PARAM:-/multitenant-saas/jwt-secret}"
API_NAME="MultiTenantSaaS-API"
PROJECT_TAG="MultiTenantSaaS"
OWNER_TAG="24110343"
ENV_TAG="Development"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
SRC_DIR="${REPO_ROOT}/src"
BUILD_DIR="/tmp/multitenant-saas-build"
OUTPUT_FILE="/tmp/week2_outputs.json"

echo "================================================================="
echo " Week 2 Core Deployment — Serverless Multi-Tenant SaaS"
echo " Timestamp (UTC+7): $(TZ='Asia/Ho_Chi_Minh' date '+%Y-%m-%d %H:%M:%S %z')"
echo "================================================================="

# 1. Validate allowed Learner Lab regions
if [[ "$REGION" != "us-east-1" && "$REGION" != "us-west-2" ]]; then
  echo "[ERROR] Region '$REGION' is not allowed. Learner Lab permits only us-east-1 or us-west-2." >&2
  exit 1
fi
echo "[OK] Region validated: $REGION"

# 2. Verify AWS identity & LabRole
ACCOUNT_ID=$(aws sts get-caller-identity --region "$REGION" --query 'Account' --output text)
LAB_ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/LabRole"
echo "[OK] Account ID: $ACCOUNT_ID | Role: $LAB_ROLE_ARN"

# 3. Verify DynamoDB table from Week 1 exists
if ! aws dynamodb describe-table --table-name "$TABLE_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "[ERROR] DynamoDB table '$TABLE_NAME' not found. Run ./scripts/week1_setup.sh $REGION first." >&2
  exit 1
fi
echo "[OK] DynamoDB table ready: $TABLE_NAME"

# 4. Ensure JWT_SECRET exists in SSM Parameter Store (SecureString)
if aws ssm get-parameter --name "$SSM_PARAM_NAME" --region "$REGION" >/dev/null 2>&1; then
  echo "[SKIP] SSM parameter already exists: $SSM_PARAM_NAME"
else
  GENERATED_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
  aws ssm put-parameter \
    --name "$SSM_PARAM_NAME" \
    --type SecureString \
    --value "$GENERATED_SECRET" \
    --tags Key=Project,Value="$PROJECT_TAG" Key=Owner,Value="$OWNER_TAG" Key=Environment,Value="$ENV_TAG" \
    --region "$REGION" >/dev/null
  unset GENERATED_SECRET
  echo "[CREATE] SSM SecureString created: $SSM_PARAM_NAME"
fi

# 5. Package and deploy 3 Lambda functions
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"

package_lambda() {
  local service_dir="$1"
  local zip_path="$2"
  python3 - "$SRC_DIR" "$service_dir" "$zip_path" <<'PYEOF'
import os
import sys
import zipfile

src_root, service_name, out_zip = sys.argv[1], sys.argv[2], sys.argv[3]
with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
    for pkg in ("shared", service_name):
        pkg_dir = os.path.join(src_root, pkg)
        for root, dirs, files in os.walk(pkg_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for fname in files:
                if fname.endswith(".pyc"):
                    continue
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, src_root)
                zf.write(full, rel)
PYEOF
}

deploy_lambda() {
  local fn_name="$1"
  local service_dir="$2"
  local handler_path="$3"
  local zip_path="${BUILD_DIR}/${service_dir}.zip"

  package_lambda "$service_dir" "$zip_path"

  if aws lambda get-function --function-name "$fn_name" --region "$REGION" >/dev/null 2>&1; then
    echo "[UPDATE] Updating Lambda function: $fn_name" >&2
    aws lambda update-function-code \
      --function-name "$fn_name" \
      --zip-file "fileb://${zip_path}" \
      --region "$REGION" >/dev/null
    aws lambda wait function-updated-v2 --function-name "$fn_name" --region "$REGION"
    aws lambda update-function-configuration \
      --function-name "$fn_name" \
      --role "$LAB_ROLE_ARN" \
      --handler "$handler_path" \
      --runtime python3.12 \
      --timeout 15 \
      --memory-size 256 \
      --environment "Variables={TABLE_NAME=${TABLE_NAME},JWT_SECRET_PARAM=${SSM_PARAM_NAME}}" \
      --region "$REGION" >/dev/null
    aws lambda wait function-updated-v2 --function-name "$fn_name" --region "$REGION"
  else
    echo "[CREATE] Creating Lambda function: $fn_name" >&2
    aws lambda create-function \
      --function-name "$fn_name" \
      --runtime python3.12 \
      --role "$LAB_ROLE_ARN" \
      --handler "$handler_path" \
      --zip-file "fileb://${zip_path}" \
      --timeout 15 \
      --memory-size 256 \
      --environment "Variables={TABLE_NAME=${TABLE_NAME},JWT_SECRET_PARAM=${SSM_PARAM_NAME}}" \
      --tags "Project=${PROJECT_TAG},Owner=${OWNER_TAG},Environment=${ENV_TAG}" \
      --region "$REGION" >/dev/null
    aws lambda wait function-active-v2 --function-name "$fn_name" --region "$REGION"
  fi

  local fn_arn
  fn_arn=$(aws lambda get-function --function-name "$fn_name" --region "$REGION" --query 'Configuration.FunctionArn' --output text)
  aws lambda tag-resource \
    --resource "$fn_arn" \
    --tags "Project=${PROJECT_TAG},Owner=${OWNER_TAG},Environment=${ENV_TAG}" \
    --region "$REGION" >/dev/null
  echo "$fn_arn"
}

AUTH_FN_NAME="MultiTenantSaaS-AuthFunction"
AUTHZ_FN_NAME="MultiTenantSaaS-AuthorizerFunction"
ITEMS_FN_NAME="MultiTenantSaaS-ItemsFunction"

AUTH_FN_ARN=$(deploy_lambda "$AUTH_FN_NAME" "auth_service" "auth_service.handler.lambda_handler")
AUTHZ_FN_ARN=$(deploy_lambda "$AUTHZ_FN_NAME" "authorizer" "authorizer.handler.lambda_handler")
ITEMS_FN_ARN=$(deploy_lambda "$ITEMS_FN_NAME" "items_service" "items_service.handler.lambda_handler")

echo "[OK] Lambda ARNs:"
echo "     AuthFunction      : $AUTH_FN_ARN"
echo "     AuthorizerFunction: $AUTHZ_FN_ARN"
echo "     ItemsFunction     : $ITEMS_FN_ARN"

# 6. Create or reuse REST API v1
API_ID=$(aws apigateway get-rest-apis --region "$REGION" \
  --query "items[?name=='${API_NAME}'].id | [0]" --output text)
if [[ -z "$API_ID" || "$API_ID" == "None" ]]; then
  API_ID=$(aws apigateway create-rest-api \
    --name "$API_NAME" \
    --description "Multi-Tenant SaaS REST API v1 (Self-issued HS256 JWT + Usage Plans)" \
    --endpoint-configuration types=REGIONAL \
    --tags "Project=${PROJECT_TAG},Owner=${OWNER_TAG},Environment=${ENV_TAG}" \
    --region "$REGION" --query 'id' --output text)
  echo "[CREATE] REST API created: $API_ID ($API_NAME)"
else
  echo "[SKIP] Reusing REST API: $API_ID ($API_NAME)"
fi

ROOT_ID=$(aws apigateway get-resources --rest-api-id "$API_ID" --region "$REGION" \
  --query "items[?path=='/'].id | [0]" --output text)

ensure_resource() {
  local parent_id="$1"
  local path_part="$2"
  local full_path="$3"
  local existing
  existing=$(aws apigateway get-resources --rest-api-id "$API_ID" --region "$REGION" \
    --query "items[?path=='${full_path}'].id | [0]" --output text)
  if [[ -n "$existing" && "$existing" != "None" ]]; then
    echo "$existing"
  else
    aws apigateway create-resource \
      --rest-api-id "$API_ID" \
      --parent-id "$parent_id" \
      --path-part "$path_part" \
      --region "$REGION" --query 'id' --output text
  fi
}

RES_HEALTH=$(ensure_resource "$ROOT_ID" "health" "/health")
RES_AUTH=$(ensure_resource "$ROOT_ID" "auth" "/auth")
RES_LOGIN=$(ensure_resource "$RES_AUTH" "login" "/auth/login")
RES_ITEMS=$(ensure_resource "$ROOT_ID" "items" "/items")
RES_ITEM_ID=$(ensure_resource "$RES_ITEMS" "{itemId}" "/items/{itemId}")
RES_TENANT=$(ensure_resource "$ROOT_ID" "tenant" "/tenant")
RES_USAGE=$(ensure_resource "$RES_TENANT" "usage" "/tenant/usage")

# 7. Create or reuse Lambda Authorizer (TOKEN)
AUTHZ_ID=$(aws apigateway get-authorizers --rest-api-id "$API_ID" --region "$REGION" \
  --query "items[?name=='TenantJwtAuthorizer'].id | [0]" --output text)
AUTHZ_URI="arn:aws:apigateway:${REGION}:lambda:path/2015-03-31/functions/${AUTHZ_FN_ARN}/invocations"
if [[ -z "$AUTHZ_ID" || "$AUTHZ_ID" == "None" ]]; then
  AUTHZ_ID=$(aws apigateway create-authorizer \
    --rest-api-id "$API_ID" \
    --name "TenantJwtAuthorizer" \
    --type TOKEN \
    --authorizer-uri "$AUTHZ_URI" \
    --identity-source "method.request.header.Authorization" \
    --authorizer-result-ttl-in-seconds 60 \
    --region "$REGION" --query 'id' --output text)
  echo "[CREATE] Lambda Authorizer created: $AUTHZ_ID"
else
  aws apigateway update-authorizer \
    --rest-api-id "$API_ID" \
    --authorizer-id "$AUTHZ_ID" \
    --patch-operations "op=replace,path=/authorizerUri,value=${AUTHZ_URI}" \
    --region "$REGION" >/dev/null
  echo "[SKIP] Updated Lambda Authorizer: $AUTHZ_ID"
fi

# 8. Wire methods & Lambda Proxy Integrations
wire_lambda_method() {
  local resource_id="$1"
  local http_method="$2"
  local fn_arn="$3"
  local auth_type="$4"
  local authorizer_id="$5"
  local api_key_req="$6"

  local fn_uri="arn:aws:apigateway:${REGION}:lambda:path/2015-03-31/functions/${fn_arn}/invocations"

  if [[ "$auth_type" == "CUSTOM" ]]; then
    aws apigateway put-method \
      --rest-api-id "$API_ID" \
      --resource-id "$resource_id" \
      --http-method "$http_method" \
      --authorization-type CUSTOM \
      --authorizer-id "$authorizer_id" \
      --api-key-required \
      --region "$REGION" >/dev/null
  else
    local key_flag="--no-api-key-required"
    if [[ "$api_key_req" == "true" ]]; then
      key_flag="--api-key-required"
    fi
    aws apigateway put-method \
      --rest-api-id "$API_ID" \
      --resource-id "$resource_id" \
      --http-method "$http_method" \
      --authorization-type NONE \
      "$key_flag" \
      --region "$REGION" >/dev/null
  fi

  aws apigateway put-integration \
    --rest-api-id "$API_ID" \
    --resource-id "$resource_id" \
    --http-method "$http_method" \
    --type AWS_PROXY \
    --integration-http-method POST \
    --uri "$fn_uri" \
    --region "$REGION" >/dev/null
}

wire_cors_options() {
  local resource_id="$1"
  aws apigateway put-method \
    --rest-api-id "$API_ID" \
    --resource-id "$resource_id" \
    --http-method OPTIONS \
    --authorization-type NONE \
    --no-api-key-required \
    --region "$REGION" >/dev/null

  aws apigateway put-method-response \
    --rest-api-id "$API_ID" \
    --resource-id "$resource_id" \
    --http-method OPTIONS \
    --status-code 200 \
    --response-parameters '{"method.response.header.Access-Control-Allow-Headers":true,"method.response.header.Access-Control-Allow-Methods":true,"method.response.header.Access-Control-Allow-Origin":true}' \
    --region "$REGION" >/dev/null

  aws apigateway put-integration \
    --rest-api-id "$API_ID" \
    --resource-id "$resource_id" \
    --http-method OPTIONS \
    --type MOCK \
    --request-templates '{"application/json":"{\"statusCode\": 200}"}' \
    --region "$REGION" >/dev/null

  aws apigateway put-integration-response \
    --rest-api-id "$API_ID" \
    --resource-id "$resource_id" \
    --http-method OPTIONS \
    --status-code 200 \
    --response-parameters '{"method.response.header.Access-Control-Allow-Headers":"'\''Content-Type,Authorization,x-api-key'\''","method.response.header.Access-Control-Allow-Methods":"'\''GET,POST,PUT,DELETE,OPTIONS'\''","method.response.header.Access-Control-Allow-Origin":"'\''*'\''"}' \
    --region "$REGION" >/dev/null
}

wire_lambda_method "$RES_HEALTH" "GET" "$AUTH_FN_ARN" "NONE" "" "false"
wire_lambda_method "$RES_LOGIN" "POST" "$AUTH_FN_ARN" "NONE" "" "false"
wire_lambda_method "$RES_ITEMS" "GET" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"
wire_lambda_method "$RES_ITEMS" "POST" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"
wire_lambda_method "$RES_ITEM_ID" "GET" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"
wire_lambda_method "$RES_ITEM_ID" "PUT" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"
wire_lambda_method "$RES_ITEM_ID" "DELETE" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"
wire_lambda_method "$RES_USAGE" "GET" "$ITEMS_FN_ARN" "CUSTOM" "$AUTHZ_ID" "true"

wire_cors_options "$RES_HEALTH"
wire_cors_options "$RES_LOGIN"
wire_cors_options "$RES_ITEMS"
wire_cors_options "$RES_ITEM_ID"
wire_cors_options "$RES_USAGE"

for gw_resp in DEFAULT_4XX DEFAULT_5XX; do
  aws apigateway put-gateway-response \
    --rest-api-id "$API_ID" \
    --response-type "$gw_resp" \
    --response-parameters '{"gatewayresponse.header.Access-Control-Allow-Origin":"'\''*'\''","gatewayresponse.header.Access-Control-Allow-Headers":"'\''Content-Type,Authorization,x-api-key'\''"}' \
    --region "$REGION" >/dev/null
done

# 9. Grant API Gateway permission to invoke all 3 Lambdas
grant_apigw_invoke() {
  local fn_name="$1"
  local stmt_id="apigw-invoke-${API_ID}"
  aws lambda remove-permission --function-name "$fn_name" --statement-id "$stmt_id" --region "$REGION" >/dev/null 2>&1 || true
  aws lambda add-permission \
    --function-name "$fn_name" \
    --statement-id "$stmt_id" \
    --action "lambda:InvokeFunction" \
    --principal "apigateway.amazonaws.com" \
    --source-arn "arn:aws:execute-api:${REGION}:${ACCOUNT_ID}:${API_ID}/*" \
    --region "$REGION" >/dev/null
}

grant_apigw_invoke "$AUTH_FN_NAME"
grant_apigw_invoke "$AUTHZ_FN_NAME"
grant_apigw_invoke "$ITEMS_FN_NAME"

# 10. Deploy API Stage
aws apigateway create-deployment \
  --rest-api-id "$API_ID" \
  --stage-name "$STAGE_NAME" \
  --description "Week 2 core backend deployment" \
  --region "$REGION" >/dev/null

# 11. Create or reuse Usage Plans (FREE & PRO) and API Keys
ensure_usage_plan() {
  local plan_name="$1"
  local rate_limit="$2"
  local burst_limit="$3"
  local daily_quota="$4"

  local plan_id
  plan_id=$(aws apigateway get-usage-plans --region "$REGION" \
    --query "items[?name=='${plan_name}'].id | [0]" --output text)
  if [[ -z "$plan_id" || "$plan_id" == "None" ]]; then
    plan_id=$(aws apigateway create-usage-plan \
      --name "$plan_name" \
      --api-stages "apiId=${API_ID},stage=${STAGE_NAME}" \
      --throttle "rateLimit=${rate_limit},burstLimit=${burst_limit}" \
      --quota "limit=${daily_quota},period=DAY" \
      --tags "Project=${PROJECT_TAG},Owner=${OWNER_TAG},Environment=${ENV_TAG}" \
      --region "$REGION" --query 'id' --output text)
  else
    local stage_attached
    stage_attached=$(aws apigateway get-usage-plan --usage-plan-id "$plan_id" --region "$REGION" \
      --query "apiStages[?apiId=='${API_ID}' && stage=='${STAGE_NAME}'] | length(@)" --output text)
    if [[ "$stage_attached" == "0" ]]; then
      aws apigateway update-usage-plan \
        --usage-plan-id "$plan_id" \
        --patch-operations "op=add,path=/apiStages,value=${API_ID}:${STAGE_NAME}" \
        --region "$REGION" >/dev/null
    fi
  fi
  echo "$plan_id"
}

FREE_PLAN_ID=$(ensure_usage_plan "MultiTenantSaaS-FREE" 2 5 100)
PRO_PLAN_ID=$(ensure_usage_plan "MultiTenantSaaS-PRO" 50 100 10000)

ensure_api_key() {
  local key_name="$1"
  local plan_id="$2"
  local key_id
  key_id=$(aws apigateway get-api-keys --name-query "$key_name" --region "$REGION" \
    --query "items[?name=='${key_name}'].id | [0]" --output text)
  if [[ -z "$key_id" || "$key_id" == "None" ]]; then
    key_id=$(aws apigateway create-api-key \
      --name "$key_name" \
      --enabled \
      --tags "Project=${PROJECT_TAG},Owner=${OWNER_TAG},Environment=${ENV_TAG}" \
      --region "$REGION" --query 'id' --output text)
  fi
  aws apigateway create-usage-plan-key \
    --usage-plan-id "$plan_id" \
    --key-id "$key_id" \
    --key-type API_KEY \
    --region "$REGION" >/dev/null 2>&1 || true
  echo "$key_id"
}

ACME_KEY_ID=$(ensure_api_key "saas-key-acme-free" "$FREE_PLAN_ID")
BETA_KEY_ID=$(ensure_api_key "saas-key-beta-pro" "$PRO_PLAN_ID")
GLOBEX_KEY_ID=$(ensure_api_key "saas-key-globex-free" "$FREE_PLAN_ID")

API_URL="https://${API_ID}.execute-api.${REGION}.amazonaws.com/${STAGE_NAME}"

cat > "$OUTPUT_FILE" <<EOF
{
  "account_id": "${ACCOUNT_ID}",
  "region": "${REGION}",
  "api_id": "${API_ID}",
  "stage": "${STAGE_NAME}",
  "api_url": "${API_URL}",
  "free_plan_id": "${FREE_PLAN_ID}",
  "pro_plan_id": "${PRO_PLAN_ID}",
  "api_key_ids": {
    "acme": "${ACME_KEY_ID}",
    "beta": "${BETA_KEY_ID}",
    "globex": "${GLOBEX_KEY_ID}"
  }
}
EOF

echo "================================================================="
echo " Week 2 Deployment Completed"
echo " API URL       : $API_URL"
echo " FREE Plan ID  : $FREE_PLAN_ID (acme=$ACME_KEY_ID, globex=$GLOBEX_KEY_ID)"
echo " PRO Plan ID   : $PRO_PLAN_ID (beta=$BETA_KEY_ID)"
echo " Outputs saved : $OUTPUT_FILE"
echo "================================================================="
