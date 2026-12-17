# Nhật ký công việc Tuần 2 (Worklog) & Khai báo sử dụng AI

- **Đề tài:** Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343`
- **GVHD:** TS. Huỳnh Xuân Phụng
- **Thời gian:** `11/12/2026 – 17/12/2026`
- **Môi trường AWS:** AWS Academy Learner Lab (`Account ID: 010516407829`) — Region: `us-east-1` — IAM: `LabRole`
- **Kho lưu trữ GitHub:** https://github.com/shinn1603/cloud-multitenant-saas

---

## 1. Nhật ký công việc Tuần 2 (Appendix A)

| Ngày | Công việc thực hiện | Số giờ | Dịch vụ / Tài nguyên | Minh chứng (Commit / Evidence) | Vấn đề & cách khắc phục |
|---|---|---:|---|---|---|
| `11/12` | Xây dựng thư viện dùng chung trong `src/shared/` (`jwt_utils.py`, `http_utils.py`, `ssm_utils.py`) và chạy kiểm thử đơn vị cục bộ (`10/10` pass). | 2.0 | HS256 JWT (stdlib), SSM Parameter Store | `3585d60`, `7553306`, `a27418a` | Sửa kiểm tra `exp` kiểu `bool`/`Infinity`, chặn ký tự non-ASCII khi decode JWT và phân tách cache SSM theo tên tham số. |
| `13/12` | Triển khai 3 Lambda handler (`auth_service`, `authorizer`, `items_service`) và bộ kiểm thử cách ly logic giả lập DynamoDB trong RAM (`14/14` pass). | 2.5 | AWS Lambda (Python 3.12), DynamoDB | `8e7ea98`, `0c2ae37`, `9666883` | Chuyển metric `rcu`/`wcu`/`duration_ms` sang `Decimal` (tránh lỗi `float` của `boto3`), chuẩn hóa Stage ARN cho Authorizer cache, chặn spoof `tenant_id` (`403`) và trả `401` đồng nhất tránh dò username. |
| `15/12` | Viết script `week2_deploy.sh` & `week2_seed.py`; triển khai thực tế trên AWS CloudShell (`JWT_SECRET` trong SSM `SecureString`, 3 Lambda, REST API v1 `ktv70910ia`, `TenantJwtAuthorizer`, Usage Plans `FREE`/`PRO`, 3 API Keys, nạp 3 tenant `acme`, `beta`, `globex`) và lưu 9 ảnh Console/CLI. | 2.5 | SSM `SecureString`, Lambda, API Gateway REST v1, DynamoDB | `84567d7`, `24c9681`, `b47c81d` + `evidence/week2/01..09` | Thêm `aws lambda wait function-updated-v2` tránh `ResourceConflictException`, chuyển log hàm sang `stderr`, cấu hình CORS `OPTIONS` + `DEFAULT_4XX`/`5XX` và bắt buộc kiểm tra `api_key_id` cho tenant `ACTIVE`. |
| `17/12` | Viết và chạy kiểm thử live API trên AWS (`scripts/week2_smoke_test.py` đạt `PASS=17 | FAIL=0`), kiểm tra bản ghi `ITEM#` và `USAGE#` trên DynamoDB Console, viết `worklog-week2.md`, cập nhật `README.md` và gỡ default password khỏi script. | 2.0 | API Gateway `prod`, Lambda, DynamoDB | `d8d116c`, `09bc2b4`, `f89af3e`, `evidence/week2/10..11` và commit bảo mật ngày `17/12` | Bổ sung tự tìm `MultiTenantSaaS-API` và API Key IDs qua `boto3` khi mất `/tmp/week2_outputs.json`; gỡ chuỗi mật khẩu mặc định khỏi `week2_seed.py` và `week2_smoke_test.py` (chuyển sang `DEMO_TENANT_PASSWORD` / `getpass`). |
| **Tổng** | **Hoàn thành các mục tiêu Tuần 2** | **9.0** | **—** | **—** | **Đạt tối thiểu 8.0 giờ/tuần** |

---

## 2. Minh chứng ảnh chụp AWS (Tuần 2)
1. [01-cloudshell-foundation-reuse.jpg](../evidence/week2/01-cloudshell-foundation-reuse.jpg) — Xác nhận tái sử dụng S3 & DynamoDB từ Tuần 1 trên CloudShell (`15/12/2026 13:57`).
2. [02-cloudshell-week2-deploy.jpg](../evidence/week2/02-cloudshell-week2-deploy.jpg) — Kết quả chạy `scripts/week2_deploy.sh us-east-1` tạo SSM, 3 Lambda, REST API `ktv70910ia`, Authorizer `ywj4hl` và Usage Plans (`15/12/2026 14:01`).
3. [03-cloudshell-week2-seed.jpg](../evidence/week2/03-cloudshell-week2-seed.jpg) — Kết quả chạy `scripts/week2_seed.py` nạp 6 item cho `acme`, `beta`, `globex` (`15/12/2026 14:02`).
4. [04-console-lambdas.jpg](../evidence/week2/04-console-lambdas.jpg) — 3 hàm Lambda `MultiTenantSaaS-*` (`Python 3.12`) trên Lambda Console.
5. [05-console-apigw-api.jpg](../evidence/week2/05-console-apigw-api.jpg) — REST API v1 `MultiTenantSaaS-API` (`ktv70910ia`, `Regional`).
6. [06-console-apigw-resources.jpg](../evidence/week2/06-console-apigw-resources.jpg) — Cây tài nguyên `/health`, `/auth/login`, `/items`, `/{itemId}` và CORS `OPTIONS`.
7. [07-console-apigw-authorizer.jpg](../evidence/week2/07-console-apigw-authorizer.jpg) — `TenantJwtAuthorizer` (`ywj4hl`, `Token`, `Authorization`, cache `60s`).
8. [08-console-usage-plans.jpg](../evidence/week2/08-console-usage-plans.jpg) — 2 Usage Plans `MultiTenantSaaS-FREE` (`2 req/s`, burst `5`, `100/ngày`) và `MultiTenantSaaS-PRO` (`50 req/s`, burst `100`, `10000/ngày`).
9. [09-console-dynamodb-tenants.jpg](../evidence/week2/09-console-dynamodb-tenants.jpg) — Bảng `MultiTenantSaaSData` hiển thị 6 bản ghi `METADATA` & `USER#` đã băm mật khẩu.
10. [10-api-smoke-test.png](../evidence/week2/10-api-smoke-test.png) — Kết quả chạy `scripts/week2_smoke_test.py` trên API thật đạt `PASS=17 | FAIL=0` (`17/12/2026 12:40`).
11. [11-console-dynamodb-items-usage.png](../evidence/week2/11-console-dynamodb-items-usage.png) — Bảng `MultiTenantSaaSData` (`17/12/2026 12:44`) ghi nhận đủ `ITEM#b29ef17a` và bản ghi `USAGE#2026-12-17` theo từng tenant.

---

## 3. Khai báo sử dụng công cụ AI (Appendix B)

| Phần công việc | Công cụ AI | Nội dung AI tạo ban đầu (Commit) | Phần em tự kiểm tra, sửa và hoàn thiện (Commit) |
|---|---|---|---|
| Thư viện dùng chung `src/shared/` & test JWT | Antigravity (Google Gemini) | Tạo bản đầu `jwt_utils.py`, `http_utils.py`, `ssm_utils.py` (`3585d60`). | Kiểm tra và sửa lỗi ép kiểu `exp` (`bool`/`Infinity`), lỗi ký tự non-ASCII, đổi SSM cache theo `param_name` (`7553306`) và bổ sung unit test đạt `10/10` (`a27418a`). |
| 3 Lambda Handlers (`auth`, `authorizer`, `items`) & test isolation | Antigravity (Google Gemini) | Tạo khung 3 hàm Lambda handler (`8e7ea98`). | Đổi metric DynamoDB sang `Decimal` (tránh lỗi `float`), sửa Stage Wildcard ARN cho Authorizer cache, thêm kiểm tra spoof `tenant_id`, đồng nhất `401` (`0c2ae37`) và viết test mô phỏng DynamoDB đạt `14/14` (`9666883`). |
| Script triển khai AWS & Seed dữ liệu | Antigravity (Google Gemini) | Tạo khung `week2_deploy.sh` và `week2_seed.py` (`84567d7`). | Thêm `lambda wait function-updated-v2`, chuyển log hàm sang `stderr`, thêm CORS `OPTIONS` + `DEFAULT_4XX`/`5XX` và kiểm tra `api_key_id` (`24c9681`), sau đó tự chạy triển khai thật trên CloudShell và chụp 9 ảnh (`b47c81d`). |
| Kiểm thử live endpoint & tài liệu Tuần 2 | Antigravity (Google Gemini) | Tạo khung `week2_smoke_test.py` (`d8d116c`) và dàn ý báo cáo Tuần 2. | Bổ sung cơ chế tự dò API Gateway khi mất `/tmp/week2_outputs.json`, thêm test `DELETE`, chặn `globex` `403`, cross-tenant `404`, key mismatch `403` (`09bc2b4`), trực tiếp chạy trên CloudShell đạt `PASS=17 | FAIL=0` và đối chiếu toàn bộ link commit/ảnh. |
