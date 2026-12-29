# Nhật ký công việc Tuần 4 (Worklog) & Khai báo sử dụng AI

- **Đề tài:** Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343`
- **GVHD:** TS. Huỳnh Xuân Phụng
- **Thời gian:** `25/12/2026 – 31/12/2026`
- **Môi trường AWS:** AWS Academy Learner Lab (`Account ID: 010516407829`) — Region: `us-east-1` — IAM: `LabRole`
- **Kho lưu trữ GitHub:** https://github.com/shinn1603/cloud-multitenant-saas

---

## 1. Nhật ký công việc Tuần 4 (Appendix A)

| Ngày | Công việc thực hiện | Số giờ | Dịch vụ / Tài nguyên | Minh chứng (Commit / Evidence) | Vấn đề & cách khắc phục |
|---|---|---:|---|---|---|
| `25/12` | Đổi `git config --local user.email` sang `24110343@student.hcmute.edu.vn`, làm rõ số test theo file và tổng cộng dồn trong `worklog-week3.md`; viết `scripts/demo_e2e.py`, giao diện demo tĩnh `web/index.html` và `tests/test_demo_e2e.py` (`5` test mới, tổng cộng dồn `34/34` pass); chạy live E2E + `detect-stack-drift` đạt `PASS=19, FAIL=0`. | 2.0 | CloudFormation Drift, API Gateway, Lambda, DynamoDB, CloudWatch Alarms & Logs Insights | `49d7711`, `85b9bef`, `a137a4c`, `7333621`, `51008b3`, `feaa538` + `evidence/week4/01` | Đồng bộ lại mật khẩu demo trên bảng `MultiTenantSaaS-CFN-Data` sau khi tệp `/tmp/week3_cfn_outputs.json` bị xóa giữa các phiên CloudShell; bổ sung chẩn đoán logical resource ID khi có drift và kiểm tra không dùng `innerHTML`/`localStorage` trên `web/index.html`. |
| `28/12` | Đối soát chi phí trên AWS Billing Home (`$0.64`) và viết `scripts/cost_summary.py` truy vấn Cost Explorer API bóc tách theo từng dịch vụ (`$0.640247`); viết `scripts/week4_cleanup.sh` (hỗ trợ `--dry-run` và kiểm tra hậu dọn dẹp) + `tests/test_cleanup_script.py` (`3` test mới, tổng cộng dồn `37/37` pass); chạy kiểm kê `--dry-run` giữ nguyên stack để phục vụ quay video demo. | 2.5 | AWS Cost Explorer (`ce:GetCostAndUsage`), Billing, CloudFormation, API Gateway, S3, DynamoDB | `efa81ff`, `7b48cef`, `4fd9c0a`, `2e4133a` + `evidence/week4/02..04`, `aws-cost-summary.md` | Trang `Bills` trên Console bị giới hạn quyền IAM trong Learner Lab nhưng Cost Explorer API chạy thành công, cho thấy `AmazonCloudWatch` chiếm `99.89%` (`$0.639558`); bổ sung lọc `None` khi gỡ `apiStages` trước khi xóa Usage Plan và tránh đụng hàm ngoài dự án. |
| `29/12` | Hoàn thiện báo cáo tổng kết đồ án `docs/final-report.md` (9 mục theo Rubric, đối chiếu chi phí thực tế và phân tích mô hình Pool vs Silo/Bridge cho Phase 2–3), cập nhật toàn diện `README.md` và lập `docs/worklog-week4.md`. | 2.5 | Tài liệu tổng kết, GitHub Repository | `docs/final-report.md`, `README.md`, `docs/worklog-week4.md` và commit tài liệu ngày `29/12` | Kiểm tra nhất quán số liệu giữa `final-report.md`, `per-tenant-cost-report.md`, `aws-cost-summary.md`, `37/37` unit test và không lỗi định dạng bảng Markdown hay lưu tệp `.docx`. |
| `31/12` | *(Buổi 4 — Chốt nộp cuối kỳ)* Quay Video Demo (`<= 10 phút`) trên hệ thống live, chạy `bash scripts/week4_cleanup.sh us-east-1` xóa sạch toàn bộ tài nguyên dự án, lưu ảnh xác nhận hậu dọn dẹp, gắn link video vào báo cáo và push trước khi nộp. | 2.0 | Video Demo, AWS Cleanup Verification | *(Cập nhật ảnh hậu cleanup, link video và commit chốt ngày `31/12`)* | Giữ stack sống cho tới sau khi quay video rồi mới xóa thật để tránh dựng lại; đảm bảo `0` tài nguyên `MultiTenantSaaS*` còn tồn tại sau cleanup. |
| **Tổng** | **Hoàn thành kiểm thử E2E, chi phí, dọn dẹp, báo cáo & demo Tuần 4** | **9.0** | **—** | **—** | **Đạt tối thiểu 8.0 giờ/tuần (Tổng 4 tuần: 36.0 giờ)** |

---

## 2. Minh chứng ảnh chụp & dữ liệu AWS (Tuần 4)
1. [01-e2e-regression-pass.png](../evidence/week4/01-e2e-regression-pass.png) — Kết quả chạy `scripts/demo_e2e.py` trên AWS CloudShell (`25/12/2026 13:56`, `Stack Drift = IN_SYNC`, `3/3` Alarms `OK`, Per-Tenant Cost Report, `E2E Regression Summary: PASS=19, FAIL=0`).
2. [02-billing-cost-summary.png](../evidence/week4/02-billing-cost-summary.png) — AWS Billing and Cost Management Home (`28/12/2026 18:57`, Month-to-date cost `$0.64`).
3. [03-cost-explorer-by-service.png](../evidence/week4/03-cost-explorer-by-service.png) — Kết quả chạy `scripts/cost_summary.py` gọi Cost Explorer API (`01/12–29/12`, tổng `$0.640247`).
4. [04-cleanup-dry-run.png](../evidence/week4/04-cleanup-dry-run.png) — Kết quả chạy `scripts/week4_cleanup.sh us-east-1 --dry-run` kiểm kê đầy đủ tài nguyên dự án trước khi dọn sạch (`28/12/2026 19:04`).
5. [aws-cost-summary.md](../evidence/week4/aws-cost-summary.md) — Bảng Markdown đối soát chi phí thực tế theo dịch vụ trích xuất từ Cost Explorer.
6. *(Cập nhật Buổi 4 ngày `31/12`)* — Ảnh kết quả chạy xóa thật `week4_cleanup.sh` (`0` tài nguyên còn lại) và ảnh AWS Console hậu dọn dẹp.

---

## 3. Khai báo sử dụng công cụ AI (Appendix B)

| Phần công việc | Công cụ AI | Nội dung AI tạo ban đầu (Commit) | Phần em tự kiểm tra, sửa và hoàn thiện (Commit) |
|---|---|---|---|
| Script E2E regression & giao diện demo `web/index.html` | Antigravity (Google Gemini) | Sinh khung `scripts/demo_e2e.py` (`85b9bef`) và giao diện tĩnh `web/index.html` (`feaa538`). | Bổ sung liệt kê logical ID khi drift, tự dọn item tạm tránh chạm quota `FREE` (`a137a4c`), viết `tests/test_demo_e2e.py` (`7333621`), tự chạy live trên CloudShell đạt `PASS=19, FAIL=0` (`51008b3`). |
| Script dọn dẹp toàn diện & đối soát Cost Explorer | Antigravity (Google Gemini) | Sinh khung `scripts/week4_cleanup.sh` và `scripts/cost_summary.py` (`efa81ff`). | Thêm chế độ `--dry-run`, lọc `None` khi gỡ `apiStages` trước khi xóa Usage Plan, bổ sung kiểm tra hậu dọn dẹp 7 nhóm tài nguyên (`7b48cef`), viết `tests/test_cleanup_script.py` đạt `37/37` (`4fd9c0a`), tự chạy thu thập Billing/Cost Explorer (`$0.640247`) và `--dry-run` (`2e4133a`). |
| Báo cáo tổng kết `final-report.md`, `README.md` & `worklog-week4.md` | Antigravity (Google Gemini) | Hỗ trợ dàn ý 9 mục theo Rubric và tổng hợp bảng so sánh Pool vs Silo/Bridge. | Tự đối chiếu toàn bộ số liệu đo thực tế (unit test `37/37`, live test `9/17/20/19`, Logs Insights `$0.000194`, Cost Explorer `$0.640247`), kiểm tra cú pháp bảng Markdown và lịch sử commit mang email sinh viên `24110343@student.hcmute.edu.vn`. |
