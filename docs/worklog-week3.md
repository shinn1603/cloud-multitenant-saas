# Nhật ký công việc Tuần 3 (Worklog) & Khai báo sử dụng AI

- **Đề tài:** Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343`
- **GVHD:** TS. Huỳnh Xuân Phụng
- **Thời gian:** `19/12/2026 – 24/12/2026`
- **Môi trường AWS:** AWS Academy Learner Lab (`Account ID: 010516407829`) — Region: `us-east-1` — IAM: `LabRole`
- **Kho lưu trữ GitHub:** https://github.com/shinn1603/cloud-multitenant-saas

---

## 1. Nhật ký công việc Tuần 3 (Appendix A)

| Ngày | Công việc thực hiện | Số giờ | Dịch vụ / Tài nguyên | Minh chứng (Commit / Evidence) | Vấn đề & cách khắc phục |
|---|---|---:|---|---|---|
| `19/12` | Viết CloudFormation template `infra/template.yaml` và script `scripts/deploy_stack.sh`, kiểm tra cục bộ (`5` test mới trong `tests/test_cfn_template.py`, tổng cộng dồn `19/19` test toàn repo) và deploy thành công stack `MultiTenantSaaS-CFN` (`44` tài nguyên, bảng riêng `MultiTenantSaaS-CFN-Data`). | 2.5 | CloudFormation, SSM `SecureString`, S3, Lambda, API Gateway REST v1, DynamoDB | `27f745f`, `f85d26d`, `992ec35`, `2ec5891` + `evidence/week3/01..03` | CloudFormation không tạo trực tiếp `SecureString` và Learner Lab hạn chế `ReservedConcurrentExecutions` nên tạo SSM trước trong script và điều tiết bằng Usage Plan; bổ sung CORS `OPTIONS`, `GatewayResponses`, SSE cho DynamoDB và hash SHA256 cho gói `.zip`. |
| `21/12` | Xây dựng bộ test bảo mật `tests/test_security_cross_tenant.py` (`6` test mới, tổng cộng dồn `25/25` test toàn repo) và `scripts/week3_security_test.py`; chạy kiểm thử live trên API Gateway `MultiTenantSaaS-CFN` đạt `PASS=20, FAIL=0` (cross-tenant `404`, spoof `403`, mismatch `403`, quota `403`, `FREE` burst `200: 2, 429: 18`, `PRO` burst `200: 12`). | 2.5 | API Gateway `prod`, Lambda Authorizer, Items Lambda, DynamoDB | `f2f71f0`, `eaa8cab`, `0530713` + `evidence/week3/04..05` | Chặn thêm spoof `tenantId` (camelCase) và `PK=TENANT#...`, fail closed khi thiếu `expectedApiKeyId`; dùng `read -s` nhập mật khẩu ẩn (tránh lộ trên màn hình) và đồng bộ lại seed cho `MultiTenantSaaS-CFN-Data`. |
| `22/12` | Tích hợp **CloudWatch Dashboard** `MultiTenantSaaS-CFN-Observability` (`6` widget) và **3 CloudWatch Alarms** vào `infra/template.yaml`; viết `scripts/cost_report.py` truy vấn Logs Insights (thêm `1` test JSON Dashboard + `3` test `test_cost_report.py`, tổng cộng dồn `29/29` test toàn repo), chạy cập nhật stack và thu thập số liệu thực tế (`38` requests, `$0.000194`). | 2.0 | CloudWatch Dashboard, Alarms, Logs Insights, CloudFormation | `246dff2`, `b75567f`, `605299d`, `f4a14c4` + `evidence/week3/06..10`, `per-tenant-cost-report.md` | Khắc phục lỗi `git pull` trên CloudShell do `chmod +x` đổi file mode (`git checkout -- scripts/` và chạy bằng `bash scripts/deploy_stack.sh`); bỏ `Tags` khỏi `AWS::CloudWatch::Dashboard` (không hỗ trợ trong CFN) và thêm JSON test cho `DashboardBody`. |
| `24/12` | Cập nhật sơ đồ kiến trúc `docs/architecture-diagram.png` bổ sung **SSM Parameter Store**, **CloudWatch** và nhãn **CloudFormation IaC**; viết `docs/worklog-week3.md`, cập nhật `README.md`, rà soát toàn bộ repo và push trước khi nộp. | 2.0 | Documentation, GitHub Repository, Architecture Diagram | `docs/architecture-diagram.png`, `docs/worklog-week3.md`, `README.md` và commit chốt ngày `24/12` | Đồng bộ sơ đồ thực tế với stack `MultiTenantSaaS-CFN`, kiểm tra `29/29` unit test, đảm bảo không có file `.docx` hay secret trong repo và hoàn tất `git push` trước khi nộp. |
| **Tổng** | **Hoàn thành các mục tiêu Tuần 3** | **9.0** | **—** | **—** | **Đạt tối thiểu 8.0 giờ/tuần** |

---

## 2. Minh chứng ảnh chụp & dữ liệu AWS (Tuần 3)
1. [01-cloudshell-cfn-deploy.png](../evidence/week3/01-cloudshell-cfn-deploy.png) — Kết quả chạy `scripts/deploy_stack.sh us-east-1` tạo stack `MultiTenantSaaS-CFN` (`19/12/2026 14:51`).
2. [02-console-cfn-stack-info.png](../evidence/week3/02-console-cfn-stack-info.png) — Thông tin stack `MultiTenantSaaS-CFN` trạng thái `CREATE_COMPLETE` trên CloudFormation Console.
3. [03-console-cfn-resources.png](../evidence/week3/03-console-cfn-resources.png) — Tab `Resources` hiển thị `44` tài nguyên `CREATE_COMPLETE`.
4. [04-security-cross-tenant-test.png](../evidence/week3/04-security-cross-tenant-test.png) — Kết quả live test `globex` `403`, token lỗi/`alg:none`/sai chữ ký `401`, cross-tenant `404`, spoof `403`, API Key mismatch `403` và `429` (`21/12/2026 13:35`).
5. [05-security-cross-tenant-summary.png](../evidence/week3/05-security-cross-tenant-summary.png) — Tổng kết chạy `scripts/week3_security_test.py` đạt `PASS=20, FAIL=0` (`FREE` burst `200: 2, 429: 18`, `PRO` burst `200: 12`).
6. [06-cloudshell-cfn-monitoring-update.png](../evidence/week3/06-cloudshell-cfn-monitoring-update.png) — Cập nhật stack `MultiTenantSaaS-CFN` tích hợp CloudWatch Dashboard & Alarms (`22/12/2026 11:42`).
7. [07-per-tenant-cost-report.png](../evidence/week3/07-per-tenant-cost-report.png) — Output thực tế của `scripts/cost_report.py` truy vấn Logs Insights (`beta`: `$0.000098`, `acme`: `$0.000096`, tổng `$0.000194`).
8. [08-cloudwatch-dashboard.png](../evidence/week3/08-cloudwatch-dashboard.png) — Dashboard `MultiTenantSaaS-CFN-Observability` (`1w`, `68` requests, `0` lỗi `5XX`, Avg `291.3 ms`, p95 `1.8 s`).
9. [09-cloudwatch-alarms.png](../evidence/week3/09-cloudwatch-alarms.png) — 3 CloudWatch Alarms (`ItemsLambda-Errors`, `API-5XX-Errors`, `Lambda-Concurrency-High`) đều trạng thái `OK`.
10. [10-cloudwatch-logs-insights.png](../evidence/week3/10-cloudwatch-logs-insights.png) — Truy vấn Log Analytics trên `/aws/lambda/MultiTenantSaaS-CFN-ItemsFunction` (`158/158 matched`).
11. [per-tenant-cost-report.md](../evidence/week3/per-tenant-cost-report.md) — Bảng dữ liệu Markdown trích xuất trực tiếp từ Logs Insights phục vụ báo cáo chi phí.

---

## 3. Phân tích nhanh kết quả kiểm thử & chi phí Tuần 3
- **Cách ly & Giới hạn gói dịch vụ:** `100%` kịch bản tấn công chéo tenant (`GET/PUT/DELETE` trả `404`), giả mạo `tenant_id`/`tenantId`/`PK` (`403`), trộn API Key (`403`), và token bất thường (`401`) đều bị chặn đúng thiết kế; gói `FREE` (`2 req/s, burst 5`) trả `18/20` mã `429` khi burst `6` luồng song song trong khi gói `PRO` đạt `12/12` mã `200`.
- **Giám sát CloudWatch:** API Gateway ghi nhận `68` request, `0` lỗi `5XX` và toàn bộ `3/3` Alarm ở trạng thái `OK` (những mã `4XX` phát sinh đều do kịch bản test bảo mật và `429` có chủ đích).
- **Chi phí ước tính theo tenant (từ `38` bản ghi `TENANT_USAGE`):** `beta` có tổng thời lượng `8216.28 ms` cao hơn `acme` (`132.92 ms`) chủ yếu do **cold start** và khởi tạo kết nối `boto3` ở lượt gọi đầu tiên; các lượt warm invocation của `acme` chỉ trung bình khoảng `6 ms/request`.

---

## 4. Khai báo sử dụng công cụ AI (Appendix B)

| Phần công việc | Công cụ AI | Nội dung AI tạo ban đầu (Commit) | Phần em tự kiểm tra, sửa và hoàn thiện (Commit) |
|---|---|---|---|
| CloudFormation IaC & `deploy_stack.sh` | Antigravity (Google Gemini) | Tạo khung `infra/template.yaml` và `scripts/deploy_stack.sh` (`27f745f`). | Bổ sung CORS `OPTIONS`, `GatewayResponses`, SSE cho DynamoDB, hash `sha256` và preflight checks (`f85d26d`); thêm `tests/test_cfn_template.py` (`992ec35`), tự validate & deploy stack trên AWS (`2ec5891`). |
| Bộ test bảo mật & `429` throttling | Antigravity (Google Gemini) | Sinh khung `test_security_cross_tenant.py` và `week3_security_test.py` (`f2f71f0`). | Bổ sung chặn spoof `tenantId`/`PK`, fail closed API Key binding và điều tiết nhịp gọi test `FREE` (`eaa8cab`); tự chạy live trên CloudShell đạt `PASS=20, FAIL=0` và lưu 2 ảnh (`0530713`). |
| CloudWatch Dashboard, Alarms & `cost_report.py` | Antigravity (Google Gemini) | Sinh khung Dashboard/Alarms và `scripts/cost_report.py` (`246dff2`). | Thêm cột `4XX`, tách chi phí API GW/Lambda/DDB, thêm metric `Account Total` concurrency (`b75567f`); viết `test_cost_report.py` + kiểm tra JSON Dashboard đạt `29/29` (`605299d`); xử lý `git pull` trên CloudShell, cập nhật stack và lưu 5 ảnh + file bảng (`f4a14c4`). |
| Sơ đồ kiến trúc, Worklog & README Tuần 3 | Antigravity (Google Gemini) | Hỗ trợ cập nhật script vẽ sơ đồ `architecture-diagram.png` và khung Markdown Tuần 3. | Tự kiểm tra bố cục ảnh (chỉnh nhãn không chồng lấp), đối chiếu toàn bộ hash commit, số liệu Logs Insights và chạy lại `29/29` unit test trước khi push. |
