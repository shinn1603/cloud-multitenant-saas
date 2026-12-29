# BÁO CÁO TỔNG KẾT ĐỒ ÁN HỌC PHẦN ĐIỆN TOÁN ĐÁM MÂY

## Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation

| Thông tin | Chi tiết |
|---|---|
| **Trường / Khoa** | Trường Đại học Sư phạm Kỹ thuật TP. Hồ Chí Minh (HCMUTE) |
| **Học phần** | Điện toán đám mây (Cloud Computing) — Đợt 2, HK1 2026–2027 |
| **Nhóm đề tài** | Serverless (Phase 1 — Phiên bản chạy thực tế trên AWS Learner Lab) |
| **Giảng viên hướng dẫn** | TS. Huỳnh Xuân Phụng |
| **Sinh viên thực hiện** | Nguyễn Phước Thọ — MSSV: `24110343` (Nhóm 1 thành viên) |
| **Thời gian thực hiện** | `01/12/2026 – 29/12/2026` (4 tuần, `36.0 giờ`) |
| **Môi trường AWS** | AWS Academy Learner Lab (`Account ID: 010516407829`, Region `us-east-1`, IAM `LabRole`) |
| **Kho mã nguồn GitHub** | https://github.com/shinn1603/cloud-multitenant-saas |
| **Video Demo (`09:27`, `<= 10 phút`)** | https://drive.google.com/file/d/1D3JlJlMPqvmwXw3iC7SW4wsPlZEj15zl/view?usp=drive_link |

---

## 1. Giới thiệu bài toán, mục tiêu và phạm vi

### 1.1 Đặt vấn đề
Trong mô hình phần mềm dạng dịch vụ (SaaS), nhiều khách hàng (tenants) dùng chung hạ tầng tính toán và cơ sở dữ liệu nhằm tối ưu chi phí vận hành. Thách thức cốt lõi của kiến trúc đa khách hàng (Multi-Tenant) gồm 3 bài toán song hành:
1. **Cách ly dữ liệu theo tenant (Per-Tenant Data Isolation):** Đảm bảo người dùng thuộc tenant này tuyệt đối không thể đọc, sửa, xóa hoặc giả mạo dữ liệu của tenant khác ngay cả khi dùng chung bảng cơ sở dữ liệu.
2. **Giới hạn sử dụng theo gói dịch vụ (Plan-Based Usage Limits):** Tách biệt tài nguyên và hạn mức gọi API giữa các gói (ví dụ `FREE` và `PRO`), tránh hiện tượng một khách hàng gây nghẽn toàn hệ thống (*noisy neighbor*).
3. **Đo lường & phân bổ chi phí theo từng tenant (Per-Tenant Cost Attribution):** Trong mô hình dùng chung tài nguyên (Pool), hóa đơn AWS tổng hợp theo dịch vụ chứ không tự tách theo khách hàng; hệ thống cần ghi nhận mức tiêu thụ (request, thời lượng Lambda, RCU/WCU DynamoDB) để lập báo cáo chi phí riêng cho từng tenant.

### 1.2 Các sản phẩm dự kiến và mức độ hoàn thành

| STT | Sản phẩm yêu cầu theo đề tài | Triển khai thực tế trên AWS (`us-east-1`) | Minh chứng chính |
|---:|---|---|---|
| 1 | Per-tenant DynamoDB data model | Bảng Single-Table Pool (`MultiTenantSaaS-CFN-Data`, `PAY_PER_REQUEST`, SSE, `PK = TENANT#<id>`) với 4 thực thể (`METADATA`, `USER#`, `ITEM#`, `USAGE#`) | `infra/template.yaml`, `evidence/week2/09`, `evidence/week2/11` |
| 2 | API Keys + Usage Plans per tier | REST API v1 (`MultiTenantSaaS-CFN-API`) với 2 Usage Plans (`FREE`: 2 req/s, burst 5, 100/ngày; `PRO`: 50 req/s, burst 100, 10k/ngày) và 3 API Keys (`acme`, `beta`, `globex`) | `evidence/week2/08`, `evidence/week3/03`, `evidence/week3/05` |
| 3 | Lambda Authorizer attaching tenant context (không Cognito, self-issued JWT) | `AuthFunction` tự ký HS256 JWT (stdlib Python, khóa ký lưu trong SSM `SecureString`); `AuthorizerFunction` verify JWT, kiểm tra `ACTIVE` từ DynamoDB và gắn `tenantId`, `plan`, `maxItems`, `expectedApiKeyId` vào context | `src/shared/jwt_utils.py`, `src/authorizer/handler.py`, `evidence/week2/07` |
| 4 | Cross-tenant access tests (blocked) | Bộ test cục bộ (`test_security_cross_tenant.py`) và live AWS (`week3_security_test.py` `PASS=20, FAIL=0`; `demo_e2e.py` `PASS=19, FAIL=0`) kiểm chứng chặn `401`/`403`/`404` và `429` | `evidence/week3/04..05`, `evidence/week4/01` |
| 5 | Per-tenant cost report | `scripts/cost_report.py` truy vấn CloudWatch Logs Insights (`TENANT_USAGE`), xuất bảng chi phí theo từng tenant khớp đối soát; kèm `scripts/cost_summary.py` đọc Cost Explorer API | `evidence/week3/07`, `evidence/week3/per-tenant-cost-report.md`, `evidence/week4/03` |
| 6 | Hạ tầng IaC, Monitoring & Demo UI *(mở rộng)* | CloudFormation `infra/template.yaml` (`48` tài nguyên: `44` tài nguyên lõi + `4` CloudWatch Dashboard/Alarms, `Stack Drift = IN_SYNC`), CloudWatch Dashboard `6` widget + `3` Alarms `OK`, giao diện tĩnh `web/index.html` | `evidence/week3/01..03`, `evidence/week3/08..10`, `web/index.html` |

---

## 2. Kiến trúc hệ thống và lựa chọn dịch vụ AWS

![Kiến trúc hệ thống Serverless Multi-Tenant SaaS](architecture-diagram.png)

### 2.1 Lựa chọn dịch vụ và lý do thiết kế

| Dịch vụ AWS | Vai trò cụ thể | Lý do lựa chọn & Ràng buộc Learner Lab |
|---|---|---|
| **Amazon API Gateway (REST API v1)** | Cổng HTTPS duy nhất (`/health`, `/auth/login`, `/items`, `/items/{itemId}`, `/tenant/usage`), kiểm tra `x-api-key`, ép Usage Plans (`429`), xử lý CORS `OPTIONS` và gọi Authorizer. | Bắt buộc dùng **REST API v1** vì HTTP API v2 không hỗ trợ API Keys & Usage Plans. Triển khai đa vùng khả dụng (Multi-AZ) tự động do AWS quản lý. |
| **AWS Lambda (Python 3.12)** | 3 hàm tách nhiệm vụ: `AuthFunction`, `AuthorizerFunction`, `ItemsFunction`. Chạy dưới quyền `LabRole`, 256 MB RAM, timeout 15 giây. | Chi phí nhàn rỗi bằng `$0.00`, không cần quản lý EC2. Không đặt `ReservedConcurrentExecutions` trong Learner Lab (tài khoản Lab chỉ có tổng `10` concurrent executions; thay bằng kiểm soát biên tại Usage Plan và Alarm `>= 8`). |
| **AWS SSM Parameter Store (`SecureString`)** | Lưu trữ khóa bí mật ký HS256 JWT (`/multitenant-saas/jwt-secret`, mã hóa KMS). | Không hardcode secret trong mã nguồn hay CloudFormation template; `ssm_utils.py` cache theo tên tham số trong 300 giây giúp giảm đáng kể chi phí KMS/SSM và độ trễ. |
| **Amazon DynamoDB (On-Demand)** | Lưu dữ liệu đa khách hàng theo mô hình **Pool (Single-Table)** với khóa `PK`/`SK`, bật mã hóa tĩnh (`SSESpecification`). | Chế độ `PAY_PER_REQUEST` tránh chi phí cố định khi lưu lượng thấp, trả trực tiếp `ConsumedCapacity` (RCU/WCU) từng thao tác để ghi metering. |
| **Amazon CloudWatch** | 3 Log Groups (`RetentionInDays: 14`), Dashboard `MultiTenantSaaS-CFN-Observability` (`6` widget), `3` Alarms và Logs Insights. | Phục vụ quan sát độ trễ, lỗi `4XX`/`5XX`, concurrency và là nguồn dữ liệu cho `scripts/cost_report.py`. |
| **Amazon S3** | Bucket `saas-artifacts-010516407829-us-east-1` lưu các gói `.zip` Lambda gắn hậu tố SHA256. | Bật đầy đủ Block Public Access (4/4 cờ), SSE-S3 `AES256`, Versioning và 3 thẻ Tag chuẩn. |

### 2.2 Mô hình dữ liệu DynamoDB (Single-Table Pool)

| Thực thể | `PK` (Partition Key) | `SK` (Sort Key) | Thuộc tính chính |
|---|---|---|---|
| **Tenant Metadata** | `TENANT#<tenant_id>` | `METADATA` | `tenant_id`, `name`, `plan` (`FREE`/`PRO`), `api_key_id`, `max_items`, `status` (`ACTIVE`/`SUSPENDED`), `created_at` |
| **Người dùng** | `TENANT#<tenant_id>` | `USER#<username>` | `username`, `password_hash` (`PBKDF2-HMAC-SHA256`), `salt` (`16-byte hex`), `role` (`ADMIN`/`MEMBER`) |
| **Dữ liệu nghiệp vụ** | `TENANT#<tenant_id>` | `ITEM#<item_id>` | `item_id`, `title`, `content`, `status` (`OPEN`/`IN_PROGRESS`/`DONE`), `created_by`, `created_at`, `updated_at` |
| **Thống kê ngày** | `TENANT#<tenant_id>` | `USAGE#<YYYY-MM-DD>` | `request_count`, `rcu_total`, `wcu_total`, `duration_ms_total` (kiểu `Decimal`) |

### 2.3 Giải trình lựa chọn Cách ly Logic (Pool) thay vì Cách ly IAM theo Tenant
Trong AWS Academy Learner Lab, tài khoản sinh viên **không có quyền tạo mới IAM User, IAM Role hoặc gắn IAM Session Policy động** (bắt buộc sử dụng `arn:aws:iam::010516407829:role/LabRole`). Do đó, mẫu *Token Vending Machine* sử dụng điều kiện IAM `dynamodb:LeadingKeys` không khả thi trong môi trường Lab. Hệ thống thay thế bằng **cách ly logic 2 lớp chặt chẽ ở tầng ứng dụng**:
1. **Tầng xác thực (`AuthorizerFunction`):** Xác thực chữ ký HS256 JWT, đọc lại trạng thái `ACTIVE`, `plan`, `max_items`, `api_key_id` trực tiếp từ DynamoDB (bỏ qua mọi claim gói cước bị sửa trên client) và truyền xuống `requestContext.authorizer`.
2. **Tầng nghiệp vụ (`ItemsFunction`):** Khóa cứng mọi lệnh `Query`/`GetItem`/`PutItem`/`UpdateItem`/`DeleteItem` theo `PK = TENANT#<authorizer.tenantId>`, đồng thời đối chiếu `requestContext.identity.apiKeyId == expectedApiKeyId` (**fail closed** -> `403`) và chặn mọi nỗ lực truyền giả mạo `tenant_id`, `tenantId`, hoặc `PK` trong body/query string (`403` + log `CROSS_TENANT_SPOOF_ATTEMPT`).

---

## 3. Triển khai và tự động hóa (IaC)

Hệ thống được phát triển tăng dần và kiểm chứng qua 4 tuần:
- **Tuần 1 (Nền tảng):** Khởi tạo repo Git, thiết kế kiến trúc, triển khai `scripts/week1_setup.sh` (tạo S3 + DynamoDB idempotent), `scripts/week1_verify.sh` (`PASS=9, FAIL=0`) và `scripts/week1_cleanup.sh`.
- **Tuần 2 (Lõi Backend):** Xây dựng thư viện dùng chung `src/shared/` (`jwt_utils.py`, `http_utils.py`, `ssm_utils.py`), 3 hàm Lambda (`auth_service`, `authorizer`, `items_service`), triển khai CLI qua `scripts/week2_deploy.sh` + `scripts/week2_seed.py` và chạy `scripts/week2_smoke_test.py` (`PASS=17, FAIL=0`).
- **Tuần 3 (CloudFormation IaC, Bảo mật & Giám sát):** Chuyển toàn bộ tài nguyên sang `infra/template.yaml` (`48` tài nguyên trong stack `MultiTenantSaaS-CFN` gồm `44` tài nguyên lõi và `4` tài nguyên CloudWatch Dashboard/Alarms, hỗ trợ `CreateDynamoDBTable=true` tạo bảng độc lập `MultiTenantSaaS-CFN-Data`), triển khai tự động qua `scripts/deploy_stack.sh` (đóng gói zip theo mã băm SHA256 lên S3, tự đảm bảo SSM `SecureString` trước khi gọi `cloudformation deploy`), chạy bộ kiểm thử tấn công chéo & `429` (`scripts/week3_security_test.py`, `PASS=20, FAIL=0`), thêm Dashboard/3 Alarms và `scripts/cost_report.py`.
- **Tuần 4 (Hồi quy tổng thể, Chi phí, Demo UI, Video & Dọn dẹp):** Xây dựng `scripts/demo_e2e.py` (tích hợp `detect-stack-drift`, kiểm tra Tag, luồng API E2E và Cost Report — đạt `PASS=19, FAIL=0`), hoàn thiện giao diện tĩnh màu sáng `web/index.html` (pool 5 luồng burst liên tục, mở trực tiếp trên trình duyệt gọi HTTPS vào API Gateway), `scripts/cost_summary.py` đối soát Cost Explorer, quay Video Demo `09:27` và chạy thật `scripts/week4_cleanup.sh` xác nhận còn `0` tài nguyên dự án.

---

## 4. Bảo mật và tuân thủ AWS Academy Learner Lab

| Hạng mục bảo mật / Quy định Lab | Biện pháp đã áp dụng & kiểm chứng |
|---|---|
| **Region & IAM** | Chỉ chạy ở `us-east-1` (tất cả script đều chặn ngoài `us-east-1`/`us-west-2`); 100% Lambda dùng `LabRole`, không tạo IAM User/Role mới. |
| **Không dùng Cognito & An toàn JWT** | Tự triển khai HS256 bằng `hmac`/`hashlib` chuẩn Python; `decode_jwt` ép `validate=True` trên base64url ASCII, chặn `alg: none`, chặn `exp` kiểu `bool` hoặc không hữu hạn (`Infinity`/`NaN`), so sánh chữ ký bằng `hmac.compare_digest`. |
| **Bảo vệ mật khẩu & Secret** | Mật khẩu băm `PBKDF2-HMAC-SHA256` (`100.000` vòng, salt ngẫu nhiên 16 byte); trả `401 Invalid credentials` đồng nhất tránh dò username. `JWT_SECRET` lưu trong SSM `SecureString`; mọi script seed/test đều nhận mật khẩu qua `DEMO_TENANT_PASSWORD` / `getpass`, không hardcode trong Git. |
| **Mã hóa & S3 Security** | S3 bật 4/4 cờ Block Public Access, `AES256`, Versioning; DynamoDB bật `SSESpecification`; API Gateway toàn bộ qua HTTPS. |
| **An toàn giao diện Demo (`web/index.html`)** | Chạy local không mở public S3; không dùng `innerHTML` (chống XSS), không lưu token/key vào `localStorage`, giới hạn burst `MAX_BURST_CONCURRENCY = 5`. |
| **Gắn thẻ tài nguyên (Tagging)** | Mọi tài nguyên hỗ trợ Tag đều gắn `Project=MultiTenantSaaS`, `Owner=24110343`, `Environment=Development` (đã xác minh `5/5` nhóm tài nguyên chính trong `demo_e2e.py`). |
| **Giới hạn Lambda Concurrency (`<= 10`)** | Burst test trong `week3_security_test.py` và `demo_e2e.py` giới hạn tối đa `6` luồng song song; Alarm `Lambda-Concurrency-High` đặt ngưỡng cảnh báo ở `8`. |

---

## 5. Kiểm thử, giám sát và phân tích kết quả

### 5.1 Kiểm thử đơn vị cục bộ (`37/37` tests PASS)

| Tệp kiểm thử (`tests/`) | Số hàm test | Phạm vi xác minh |
|---|---:|---|
| `test_unit_jwt.py` | 10 | Encode/decode HS256, chống sửa payload/chữ ký, chặn `alg:none`, `exp` `bool`/`Infinity`, PBKDF2 salt riêng, JSON `Decimal`, `isBase64Encoded`, SSM cache theo `param_name`. |
| `test_unit_isolation.py` | 4 | Luồng `/health` & `/auth/login`, Authorizer Stage Wildcard ARN, chặn tenant `SUSPENDED`, mô phỏng bảng DynamoDB trong RAM (chặn `float`) kiểm tra CRUD, quota và cách ly. |
| `test_cfn_template.py` | 6 | Kiểm tra cấu trúc `infra/template.yaml`, tuân thủ Learner Lab (không `SecureString`/`ReservedConcurrentExecutions`/IAM Role/Cognito), SSE DynamoDB, `DependsOn` 13 method + 2 gateway response, parse JSON `DashboardBody` (6 widget) và 3 Alarms. |
| `test_security_cross_tenant.py` | 6 | Chặn token bất thường, Authorizer bỏ qua claim gói giả mạo, chặn `globex`, chặn `GET/PUT/DELETE` chéo (`404`, giữ nguyên dữ liệu), chặn `tenant_id`/`tenantId`/`PK` spoof (`403`), fail-closed API key mismatch (`403`), quota `FREE` không ảnh hưởng `PRO`. |
| `test_cost_report.py` | 3 | Kiểm tra công thức tính `GB-s`, chi phí API GW/Lambda/DDB, thứ tự sắp xếp và cấu trúc 14 cột ngăn bảng Markdown. |
| `test_demo_e2e.py` | 5 | Kiểm tra `check_required_tags`, `detect_stack_drift` (`IN_SYNC` & `DRIFTED`), không lộ secret trong `demo_e2e.py`, và an toàn `web/index.html`. |
| `test_cleanup_script.py` | 3 | Kiểm tra cờ bảo vệ `week4_cleanup.sh`, thứ tự gỡ `UsagePlanKey` -> `apiStages` -> `UsagePlan` -> `RestApi`, và tổng hợp Cost Explorer / fallback `AccessDenied`. |
| **Tổng cộng** | **37** | **`Ran 37 tests — OK` (không có test lỗi hoặc bỏ qua)** |

### 5.2 Kiểm thử thực tế trên AWS Learner Lab (`Account ID: 010516407829`, `us-east-1`)

| Đợt kiểm thử | Công cụ thực thi | Kết quả thực tế | Nhận xét & Minh chứng |
|---|---|---|---|
| **Tuần 1 — Nền tảng** (`10/12`) | `scripts/week1_verify.sh` | **`PASS=9, FAIL=0`** | Xác nhận Region, `LabRole`, S3 (Block Public Access, AES256, Versioning, Tags) và DynamoDB (`evidence/week1/04-verify-cloudshell.png`). |
| **Tuần 2 — Smoke Test API** (`17/12`) | `scripts/week2_smoke_test.py` | **`PASS=17, FAIL=0`** | Xác nhận login `acme`/`beta`/`globex`, CRUD `/items`, chặn `401`/`403`/`404` và ghi nhận `ITEM#` + `USAGE#` trên DynamoDB (`evidence/week2/10..11`). |
| **Tuần 3 — Security & `429`** (`21/12`) | `scripts/week3_security_test.py` | **`PASS=20, FAIL=0`** | Chặn 100% truy cập chéo & spoof (`401`/`403`/`404`), quota `FREE` (`403`); burst `6` luồng: `FREE` trả **`{200: 2, 429: 18}`**, `PRO` trả **`{200: 12}`** (`evidence/week3/04..05`). |
| **Tuần 4 — E2E & Stack Drift** (`25/12`) | `scripts/demo_e2e.py` | **`PASS=19, FAIL=0`** | CloudFormation `UPDATE_COMPLETE`, **`drift=IN_SYNC` (`drifted_resources=0`)**, `5/5` nhóm tài nguyên đủ 3 Tag, `3/3` Alarms `OK`, Logs Insights trả về `2` tenant (`evidence/week4/01`). |

### 5.3 Giám sát vận hành với Amazon CloudWatch
- **Dashboard `MultiTenantSaaS-CFN-Observability` (`evidence/week3/08`):** Trong khung 7 ngày ghi nhận **`68` requests** tới API Gateway, **`0` lỗi `5XX`**, độ trễ trung bình **`291.3 ms`** và `p95` **`1.8 giây`** (do cold start của Python Lambda ở lượt gọi đầu tiên). Các mã `4XX` trên biểu đồ khớp hoàn toàn với kịch bản test bảo mật (`401`/`403`/`404`) và `18` phản hồi `429` có chủ đích ở gói `FREE`.
- **CloudWatch Alarms (`evidence/week3/09`):** Cả `3/3` cảnh báo (`MultiTenantSaaS-CFN-API-5XX-Errors`, `MultiTenantSaaS-CFN-ItemsLambda-Errors`, `MultiTenantSaaS-CFN-Lambda-Concurrency-High`) đều ở trạng thái **`OK`**.
- **CloudWatch Logs Insights (`evidence/week3/10`):** Truy vấn trực tiếp trên `/aws/lambda/MultiTenantSaaS-CFN-ItemsFunction` quét `23.7 KB` trong `1.6 giây`, khớp `158/158` dòng log sự kiện.

---

## 6. Quản lý chi phí, tối ưu và dọn dẹp tài nguyên

### 6.1 Báo cáo chi phí theo từng Tenant (Per-Tenant Cost Report — CloudWatch Logs Insights)
Trích xuất thực tế ngày `22/12/2026 11:42:49 +0700` từ `/aws/lambda/MultiTenantSaaS-CFN-ItemsFunction` (`evidence/week3/per-tenant-cost-report.md`, áp dụng đơn giá `us-east-1`: API GW `$3.50/1M`, Lambda `$0.20/1M + $0.0000166667/GB-s`, DynamoDB `$0.25/1M RCU + $1.25/1M WCU`):

| Tenant | Plan | Requests | 4XX | Security Events | Duration (ms) | Lambda GB-s | RCU | WCU | API GW ($) | Lambda ($) | DDB ($) | Total ($) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `beta` | `PRO` | 16 | 1 | 1 | 8216.28 | 2.054070 | 7.50 | 2.00 | 0.000056 | 0.000037 | 0.000004 | 0.000098 |
| `acme` | `FREE` | 22 | 9 | 5 | 132.92 | 0.033230 | 8.00 | 10.00 | 0.000077 | 0.000005 | 0.000015 | 0.000096 |
| **Total** | **—** | **38** | **10** | **6** | **8349.20** | **2.087300** | **15.50** | **12.00** | **0.000133** | **0.000042** | **0.000019** | **0.000194** |

- **Phân tích:** `beta` có tổng thời gian chạy `8216.28 ms` cao hơn `acme` (`132.92 ms`) chủ yếu do **cold start** và khởi tạo kết nối `boto3` ở lượt gọi đầu tiên trong bài test; các lượt warm invocation của `acme` chỉ trung bình **`~6.04 ms/request`**. Chi phí thực thi tính toán và lưu lượng của mô hình Serverless Pool gần như tuyến tính theo số request thực dùng.

### 6.2 Đối soát chi phí thực tế AWS Cost Explorer (`01/12/2026 – 29/12/2026`)
Trích xuất trực tiếp qua `scripts/cost_summary.py` (`ce:GetCostAndUsage`) và đối chiếu AWS Billing Home (`evidence/week4/02..03`, `evidence/week4/aws-cost-summary.md`):

| Dịch vụ AWS | Chi phí thực tế (USD) | Tỷ trọng | Ghi chú phân tích |
|---|---:|---:|---|
| **AmazonCloudWatch** | `$0.639558` | 99.89% | Chi phí Dashboard/Alarms và Logs Insights tích lũy trong tháng. |
| **Amazon API Gateway** | `$0.000340` | 0.05% | Tổng các đợt gọi test REST API v1 ở Tuần 2–4. |
| **Amazon Simple Storage Service** | `$0.000179` | 0.03% | Lưu các gói Lambda `.zip` (SHA256) với Versioning. |
| **AWS Key Management Service** | `$0.000093` | 0.01% | Lượt giải mã SSM `SecureString` (giảm mạnh nhờ cache 300s). |
| **Amazon DynamoDB** | `$0.000077` | 0.01% | Chế độ `PAY_PER_REQUEST` cho 2 bảng Pool. |
| **AWS CloudShell** | `$0.000000` | 0.00% | Miễn phí trong phạm vi sử dụng. |
| **Tổng cộng** | **`$0.640247`** | **100%** | **Khớp chính xác `$0.64` trên AWS Billing Home (ngân sách Lab an toàn tuyệt đối).** |

### 6.3 Tối ưu chi phí & Kế hoạch dọn dẹp tài nguyên
- **Các tối ưu đã áp dụng:** Dùng DynamoDB On-Demand (`$0.000077`), cache `JWT_SECRET` trong RAM 300 giây giảm truy vấn SSM/KMS (`$0.000093`), đặt `RetentionInDays: 14` cho CloudWatch Log Groups, và không chạy bất kỳ EC2/NAT Gateway/RDS nào.
- **Nhận xét quan trọng từ dữ liệu thực tế:** `99.89%` chi phí toàn đợt đến từ thành phần cố định của **CloudWatch** chứ không phải Lambda hay DynamoDB. Thực tế đến cuối ngày `29/12/2026` (thời điểm quay xong Video Demo trước khi dọn dẹp), `scripts/cost_summary.py` ghi nhận tổng chi phí tăng nhẹ lên `$0.742904` (riêng `AmazonCloudWatch` là `$0.742214`, chiếm `99.91%`, tăng `~$0.10` cho thêm 1 ngày giữ Dashboard/Alarms chạy chờ quay) — khẳng định việc xóa sạch hạ tầng ngay sau nghiệm thu là cần thiết để dừng hoàn toàn chi phí duy trì.
- **Kết quả dọn dẹp tài nguyên thực tế (`29/12/2026 17:42`):** Sau khi hoàn tất chế độ kiểm kê `--dry-run` (`evidence/week4/04-cleanup-dry-run.png`) và quay xong Video Demo, em đã thực thi `bash scripts/week4_cleanup.sh us-east-1` trên CloudShell. Kết quả kiểm tra hậu dọn dẹp đạt **`7/7` nhóm tài nguyên dự án về `0`** (`CFN Stack = 0`, `Lambdas = 0`, `APIs = 0`, `Tables = 0`, `Alarms = 0`, `SSM JWT Parameter = 0`, `S3 Artifact Bucket = 0`, minh chứng tại `evidence/week4/05-cleanup-cloudshell.png`), đồng thời xác minh trên AWS Console: CloudFormation chỉ còn duy nhất stack hệ thống của AWS Academy (`evidence/week4/06-post-cleanup-cfn.png`) và DynamoDB Dashboard hiển thị `Table count = 0`, `Total table size = 0 B`, `Alarms = 0` (`evidence/week4/07-post-cleanup-dynamodb.png`).

---

## 7. Khó khăn thực tế đã gặp và bài học kinh nghiệm

1. **Lỗi xuống dòng CRLF khi chạy script `.sh` viết trên Windows lên AWS CloudShell:** Khắc phục dứt điểm bằng file `.gitattributes` ép `eol=lf` cho toàn bộ tệp shell.
2. **Lỗi `boto3` DynamoDB từ chối kiểu `float` của Python:** Khi cộng dồn `rcu_total`/`wcu_total`/`duration_ms_total`, phải chuyển sang `Decimal(str(...))` và thiết lập bộ kiểm thử `InMemoryDynamoTable` bắt lỗi `float` sớm ngay ở máy local.
3. **Lỗi `ResourceConflictException` khi cập nhật Lambda liên tiếp bằng AWS CLI:** Phải thêm `aws lambda wait function-updated-v2` giữa `update-function-code` và `update-function-configuration`, đồng thời đưa log hàm phụ sang `stderr` để không làm bẩn biến `ARN`.
4. **Ràng buộc thực tế của CloudFormation và Learner Lab:** CloudFormation không hỗ trợ tạo trực tiếp `AWS::SSM::Parameter` kiểu `SecureString`, và Learner Lab (`10` concurrent executions) báo lỗi khi đặt `ReservedConcurrentExecutions`. Giải pháp là khởi tạo `SecureString` idempotent trong `deploy_stack.sh`, truyền tên tham số vào template và kiểm soát lưu lượng bằng Usage Plans + Alarm `>= 8`.
5. **Xung đột `git pull` trên CloudShell sau khi chạy `chmod +x`:** Đổi quyền file làm Git đánh dấu modified; khắc phục bằng `git checkout -- scripts/` và chạy trực tiếp bằng `bash scripts/...`.
6. **Vệ sinh mật khẩu và quy trình nộp bài:** Gỡ bỏ hoàn toàn chuỗi mật khẩu demo mặc định khỏi `week2_seed.py`/`week2_smoke_test.py`, dùng `read -s` khi nhập trên CloudShell, tránh ký tự `|` bên trong ô bảng Markdown và luôn `git push` hoàn chỉnh trước khi nộp.

---

## 8. Định hướng phát triển Phase 2–3 và hướng nghiên cứu chuyên đề

Dựa trên nền tảng Phase 1 (`infra/template.yaml` và `src/` tái sử dụng trực tiếp), đề tài mở rộng sang chuyên đề **Multi-tenant SaaS architecture on AWS** theo lộ trình:

### 8.1 So sánh các mô hình cách ly (Pool vs Silo vs Bridge)

| Tiêu chí | Pool Model *(Phase 1 — Đã triển khai)* | Bridge Model *(Phase 2)* | Silo Model *(Phase 2)* |
|---|---|---|---|
| **Mức độ cô lập dữ liệu** | Cách ly logic tầng ứng dụng (`PK=TENANT#<id>`, `apiKeyId`) | Tách bảng DynamoDB hoặc tài nguyên theo nhóm tier (`PRO` riêng, `FREE` dùng chung) | Tách hoàn toàn hạ tầng (bảng DynamoDB, thậm chí stack riêng cho từng tenant) |
| **Chi phí cố định / tenant** | Thấp nhất (`~$0` khi nhàn rỗi) | Trung bình (chỉ tăng cho nhóm tenant trả phí cao) | Cao nhất (tăng tuyến tính theo số tenant và CloudWatch/API resources) |
| **Độ phức tạp vận hành & Onboarding** | Đơn giản — thêm 1 dòng `METADATA` trong DynamoDB | Trung bình — cần bộ định tuyến (routing table) theo tier | Cao — cần pipeline tự động tạo/cập nhật stack riêng mỗi tenant |
| **Rủi ro Noisy Neighbor** | Cần Usage Plans & throttling chặt ở API Gateway | Giảm mạnh cho khách hàng gói cao | Gần như triệt tiêu |

### 8.2 Lộ trình Phase 2–3 & Câu hỏi nghiên cứu
- **Phase 2 (Silo/Pool/Bridge & Automatic Tenant Onboarding):** Xây dựng luồng đăng ký tenant tự động (Step Functions / Lambda Control Plane) tự cấp API Key, gán Usage Plan theo gói và tự định tuyến khách hàng `ENTERPRISE` sang bảng DynamoDB riêng (Bridge/Silo) trong khi vẫn giữ ràng buộc `LabRole` của Learner Lab.
- **Phase 3 (Metering & Usage-Based Billing):** Chuyển pipeline đo lường từ truy vấn batch Logs Insights sang luồng sự kiện thời gian thực (DynamoDB Streams / CloudWatch Subscription Filter) để tính hóa đơn theo bậc thang tiêu thụ và cảnh báo vượt hạn mức tự động.
- **Đề xuất nghiên cứu (*Isolation–Cost Trade-offs across Models*):**
  - *Câu hỏi nghiên cứu:* Ở ngưỡng tải (`requests/s`) và số lượng tenant (`N`) nào thì chi phí vận hành và độ trễ `p95` của mô hình **Bridge** tối ưu hơn **Pool** và **Silo** trên hạ tầng Serverless AWS?
  - *Phương pháp thực nghiệm:* Triển khai 3 biến thể Pool / Bridge / Silo bằng cùng mã nguồn `src/` và CloudFormation trên `us-east-1`, chạy cùng kịch bản tải hỗn hợp (`FREE` + `PRO` trong ngưỡng `<= 8` luồng song song), đo đồng thời độ trễ `p50`/`p95`, số lỗi `429`, RCU/WCU tiêu thụ và chi phí quy đổi USD/1.000 requests để so sánh định lượng.

---

## 9. Tổng hợp Worklog 4 tuần, Khai báo AI & Tài liệu tham khảo

### 9.1 Tổng hợp thời gian thực hiện (4 tuần — `36.0 giờ`)

| Tuần | Thời gian | Nội dung trọng tâm | Số giờ | Nhật ký chi tiết |
|---|---|---|---:|---|
| **Tuần 1** | `01/12 – 11/12` | Nghiên cứu dịch vụ, thiết kế kiến trúc, dựng S3/DynamoDB nền tảng, script kiểm tra `PASS=9` và chuẩn hóa Markdown. | 9.0 | [worklog-week1.md](worklog-week1.md) |
| **Tuần 2** | `11/12 – 17/12` | Xây dựng `src/shared/`, 3 Lambda handlers, triển khai API Gateway REST v1 + Usage Plans + SSM `SecureString`, live smoke test `PASS=17`. | 9.0 | [worklog-week2.md](worklog-week2.md) |
| **Tuần 3** | `18/12 – 24/12` | Chuyển toàn bộ hạ tầng sang CloudFormation IaC (`48` tài nguyên gồm `44` lõi + `4` CloudWatch), test cross-tenant & `429` (`PASS=20`), CloudWatch Dashboard/3 Alarms và Per-Tenant Cost Report. | 9.0 | [worklog-week3.md](worklog-week3.md) |
| **Tuần 4** | `25/12 – 29/12` | E2E regression & drift (`PASS=19`), giao diện `web/index.html` màu sáng, đối soát Cost Explorer (`$0.64–$0.74`), Video Demo (`09:27`), chạy thật `week4_cleanup.sh` (`0` tài nguyên còn lại) & báo cáo tổng kết. | 9.0 | [worklog-week4.md](worklog-week4.md) |
| **Tổng** | **4 tuần** | **Hoàn thành đầy đủ Phase 1 theo yêu cầu đề tài & Rubric** | **36.0** | **Đạt >= 32.0 giờ cá nhân** |

### 9.2 Tổng hợp khai báo sử dụng công cụ AI (Appendix B)
Trong suốt 4 tuần, em sử dụng **Antigravity (Google Gemini)** để tra cứu tài liệu AWS, gợi ý khung mã nguồn/template và hỗ trợ gỡ lỗi; toàn bộ tài nguyên đều được em tự triển khai, kiểm thử và xác minh trực tiếp trên tài khoản AWS Academy Learner Lab cá nhân (`010516407829`). Các phần AI tạo ban đầu và phần em rà soát/sửa lỗi được tách commit minh bạch trong từng worklog tuần:
- **Tuần 1:** Khung `week1_setup.sh` (`416c0c9`) -> tự kiểm tra, bổ sung Region/`LabRole`/idempotency/S3 hardening (`49f9167`, `51d4f7f`) và viết `week1_cleanup.sh` (`fece443`).
- **Tuần 2:** Khung `src/shared/`, 3 Lambda handlers, `week2_deploy.sh`, `week2_smoke_test.py` (`3585d60`, `8e7ea98`, `84567d7`, `d8d116c`) -> tự sửa edge-case JWT/SSM (`7553306`), `Decimal`/Stage ARN/spoof check (`0c2ae37`), `lambda wait`/CORS (`24c9681`), auto-discovery (`09bc2b4`) và gỡ default password (`be74b8a`).
- **Tuần 3:** Khung `infra/template.yaml`, bộ test bảo mật, CloudWatch & `cost_report.py` (`27f745f`, `f2f71f0`, `246dff2`) -> tự bổ sung CORS/SSE/preflight (`f85d26d`), chặn `tenantId`/`PK` spoof & fail-closed (`eaa8cab`), tách chi phí `4XX`/cost breakdown (`b75567f`) và chạy thực tế đạt `PASS=20`, `29/29` unit test.
- **Tuần 4:** Khung `demo_e2e.py`, `web/index.html`, `week4_cleanup.sh`, `cost_summary.py` và dàn ý báo cáo (`85b9bef`, `feaa538`, `efa81ff`, `36f68d0`) -> tự bổ sung chẩn đoán drift chi tiết (`a137a4c`), chế độ `--dry-run`/kiểm tra hậu dọn dẹp (`7b48cef`), `37/37` unit test (`7333621`, `4fd9c0a`), đối chiếu Cost Explorer (`2e4133a`), tự quay Video Demo `09:27` trên hệ thống live và tự chạy `week4_cleanup.sh` xóa sạch toàn bộ tài nguyên (`0440461`).

### 9.3 Tài liệu tham khảo
- [1] Amazon Web Services, *SaaS Architecture Fundamentals — Silo, Pool, and Bridge Models*, https://docs.aws.amazon.com/whitepapers/latest/saas-architecture-fundamentals/silo-pool-and-bridge-models.html
- [2] Amazon Web Services, *Amazon API Gateway Developer Guide (REST API, Lambda Authorizers & Usage Plans)*, https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-rest-api.html
- [3] Amazon Web Services, *AWS Lambda Developer Guide (Python)*, https://docs.aws.amazon.com/lambda/latest/dg/lambda-python.html
- [4] Amazon Web Services, *Amazon DynamoDB Developer Guide (On-Demand & Multi-Tenant Design)*, https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-general-nosql-design.html
- [5] Amazon Web Services, *AWS CloudFormation User Guide*, https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/Welcome.html
- [6] Amazon Web Services, *AWS Systems Manager Parameter Store & CloudWatch Logs Insights*, https://docs.aws.amazon.com/AmazonCloudWatch/latest/logs/CWL_QuerySyntax.html
- [7] IETF RFC 7519, *JSON Web Token (JWT)*, https://datatracker.ietf.org/doc/html/rfc7519
- [8] Nhóm `toni18106`, *Repository tham khảo Advanced-CloudWatch-Monitoring*, https://github.com/toni18106/Advanced-CloudWatch-Monitoring
