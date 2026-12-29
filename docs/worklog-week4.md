# Nhật ký công việc Tuần 4 (Worklog) & Khai báo sử dụng AI

- **Đề tài:** Serverless Multi-Tenant SaaS Backend with Per-Tenant Data Isolation
- **Thực hiện:** Nguyễn Phước Thọ — MSSV: `24110343`
- **GVHD:** TS. Huỳnh Xuân Phụng
- **Thời gian:** `25/12/2026 – 29/12/2026` *(khung Tuần 4: `25/12 – 31/12/2026`)*
- **Môi trường AWS:** AWS Academy Learner Lab (`Account ID: 010516407829`) — Region: `us-east-1` — IAM: `LabRole`
- **Kho lưu trữ GitHub:** https://github.com/shinn1603/cloud-multitenant-saas
- **Video Demo (`09:27`, `<= 10 phút`):** https://drive.google.com/file/d/1D3JlJlMPqvmwXw3iC7SW4wsPlZEj15zl/view?usp=drive_link

---

## 1. Nhật ký công việc Tuần 4 (Appendix A)

| Ngày | Công việc thực hiện | Số giờ | Dịch vụ / Tài nguyên | Minh chứng (Commit / Evidence) | Vấn đề & cách khắc phục |
|---|---|---:|---|---|---|
| `25/12` | Đổi `git config --local user.email` sang `24110343@student.hcmute.edu.vn`, làm rõ số test theo file và tổng cộng dồn trong `worklog-week3.md`; viết `scripts/demo_e2e.py`, giao diện demo tĩnh `web/index.html` và `tests/test_demo_e2e.py` (`5` test mới, tổng cộng dồn `34/34` pass); chạy live E2E + `detect-stack-drift` đạt `PASS=19, FAIL=0`. | 2.0 | CloudFormation Drift, API Gateway, Lambda, DynamoDB, CloudWatch Alarms & Logs Insights | `49d7711`, `85b9bef`, `a137a4c`, `7333621`, `51008b3`, `feaa538` + `evidence/week4/01` | Đồng bộ lại mật khẩu demo trên bảng `MultiTenantSaaS-CFN-Data` sau khi tệp `/tmp/week3_cfn_outputs.json` bị xóa giữa các phiên CloudShell; bổ sung chẩn đoán logical resource ID khi có drift và kiểm tra không dùng `innerHTML`/`localStorage` trên `web/index.html`. |
| `28/12` | Đối soát chi phí trên AWS Billing Home (`$0.64`) và viết `scripts/cost_summary.py` truy vấn Cost Explorer API bóc tách theo từng dịch vụ (`$0.640247`); viết `scripts/week4_cleanup.sh` (hỗ trợ `--dry-run` và kiểm tra hậu dọn dẹp) + `tests/test_cleanup_script.py` (`3` test mới, tổng cộng dồn `37/37` pass); chạy kiểm kê `--dry-run` giữ nguyên stack để phục vụ quay video demo. | 2.5 | AWS Cost Explorer (`ce:GetCostAndUsage`), Billing, CloudFormation, API Gateway, S3, DynamoDB | `efa81ff`, `7b48cef`, `4fd9c0a`, `2e4133a` + `evidence/week4/02..04`, `aws-cost-summary.md` | Trang `Bills` trên Console bị giới hạn quyền IAM trong Learner Lab nhưng Cost Explorer API chạy thành công, cho thấy `AmazonCloudWatch` chiếm `99.89%` (`$0.639558`); bổ sung lọc `None` khi gỡ `apiStages` trước khi xóa Usage Plan và tránh đụng hàm ngoài dự án. |
| `29/12` *(Buổi 3)* | Hoàn thiện báo cáo tổng kết đồ án `docs/final-report.md` (9 mục theo Rubric, đối chiếu chi phí thực tế và phân tích mô hình Pool vs Silo/Bridge cho Phase 2–3), cập nhật toàn diện `README.md` và lập `docs/worklog-week4.md`. | 2.5 | Tài liệu tổng kết, GitHub Repository | `d1ed072`, `c45e036` | Kiểm tra nhất quán số liệu giữa `final-report.md`, `per-tenant-cost-report.md`, `aws-cost-summary.md`, `37/37` unit test và đảm bảo không lỗi cú pháp bảng Markdown hay lưu tệp `.docx` trong repo. |
| `29/12` *(Buổi 4)* | Thiết kế lại giao diện `web/index.html` màu sáng dễ quan sát và chuyển burst test sang pool 5 luồng liên tục (`25` reqs); quay Video Demo live (`09:27`, đạt `PASS=19, FAIL=0`, Cost Explorer `$0.742904`); chạy thật `bash scripts/week4_cleanup.sh us-east-1` xóa sạch toàn bộ tài nguyên dự án (`7/7` hạng mục về `0`); lưu ảnh hậu dọn dẹp, gắn link video và đồng bộ `48` tài nguyên CloudFormation vào báo cáo tổng kết. | 2.0 | Video Demo, Web Demo UI, API Gateway Usage Quota, AWS Cleanup Verification (`0` resources) | `36f68d0`, `0440461`, commit hoàn thiện tài liệu Tuần 4 + `evidence/week4/05..07` + Video Demo | Khi quay thử nhiều lần trong ngày, `acme` (`FREE`) chạm hạn mức `100` req/ngày -> dùng `aws apigateway update-usage` nạp lại `remaining=100` (không gây lệch CloudFormation drift `IN_SYNC`); sửa bộ gõ `VIE -> ENG` khi nhập mật khẩu demo; dọn dẹp toàn bộ tài nguyên sau quay đạt `0` tài nguyên tồn dư. |
| **Tổng** | **Hoàn thành kiểm thử E2E, chi phí, Video Demo, dọn dẹp sạch & báo cáo tổng kết Tuần 4** | **9.0** | **—** | **—** | **Đạt tối thiểu 8.0 giờ/tuần (Tổng 4 tuần: 36.0 giờ)** |

---

## 2. Minh chứng ảnh chụp, dữ liệu AWS & Video Demo (Tuần 4)
1. **Video Demo (`09:27`, `<= 10 phút`):** https://drive.google.com/file/d/1D3JlJlMPqvmwXw3iC7SW4wsPlZEj15zl/view?usp=drive_link — Trình bày kiến trúc, AWS Console thực tế (`48` tài nguyên, Usage Plans, DynamoDB), Web Demo (`web/index.html` — `401`/`403`/`429`), CloudShell `demo_e2e.py` (`PASS=19, FAIL=0`), CloudWatch Dashboard/Alarms, `cost_summary.py` (`$0.742904`) và `week4_cleanup.sh --dry-run`.
2. [01-e2e-regression-pass.png](../evidence/week4/01-e2e-regression-pass.png) — Kết quả chạy `scripts/demo_e2e.py` trên AWS CloudShell (`25/12/2026 13:56`, `Stack Drift = IN_SYNC`, `3/3` Alarms `OK`, Per-Tenant Cost Report, `E2E Regression Summary: PASS=19, FAIL=0`).
3. [02-billing-cost-summary.png](../evidence/week4/02-billing-cost-summary.png) — AWS Billing and Cost Management Home (`28/12/2026 18:57`, Month-to-date cost `$0.64`).
4. [03-cost-explorer-by-service.png](../evidence/week4/03-cost-explorer-by-service.png) — Kết quả chạy `scripts/cost_summary.py` gọi Cost Explorer API (`01/12–29/12`, tổng `$0.640247`).
5. [04-cleanup-dry-run.png](../evidence/week4/04-cleanup-dry-run.png) — Kết quả chạy `scripts/week4_cleanup.sh us-east-1 --dry-run` kiểm kê đầy đủ tài nguyên dự án trước khi dọn sạch (`28/12/2026 19:04`).
6. [aws-cost-summary.md](../evidence/week4/aws-cost-summary.md) — Bảng Markdown đối soát chi phí thực tế theo dịch vụ trích xuất từ Cost Explorer.
7. [05-cleanup-cloudshell.png](../evidence/week4/05-cleanup-cloudshell.png) — Kết quả chạy xóa thật `bash scripts/week4_cleanup.sh us-east-1` trên CloudShell (`29/12/2026 17:42`, `Post-Cleanup Verification Audit`: `7/7` nhóm tài nguyên dự án đều về `0`).
8. [06-post-cleanup-cfn.png](../evidence/week4/06-post-cleanup-cfn.png) — CloudFormation Console hậu dọn dẹp (`29/12/2026 17:43`, `Account 0105-1640-7829`, `us-east-1`): stack `MultiTenantSaaS-CFN` đã bị xóa hoàn toàn, chỉ còn stack hệ thống của Learner Lab.
9. [07-post-cleanup-dynamodb.png](../evidence/week4/07-post-cleanup-dynamodb.png) — DynamoDB Dashboard hậu dọn dẹp (`29/12/2026 17:43`, `Account 0105-1640-7829`, `us-east-1`): `Table count = 0`, `Total table size = 0 B`, `Alarms = 0`.

---

## 3. Khai báo sử dụng công cụ AI (Appendix B)

| Phần công việc | Công cụ AI | Nội dung AI tạo ban đầu (Commit) | Phần em tự kiểm tra, sửa và hoàn thiện (Commit) |
|---|---|---|---|
| Script E2E regression & giao diện demo `web/index.html` | Antigravity (Google Gemini) | Sinh khung `scripts/demo_e2e.py` (`85b9bef`), giao diện tĩnh `web/index.html` (`feaa538`) và thiết kế lại giao diện màu sáng kèm pool burst 5 luồng (`36f68d0`). | Bổ sung liệt kê logical ID khi drift, tự dọn item tạm tránh chạm quota `FREE` (`a137a4c`), viết `tests/test_demo_e2e.py` (`7333621`), tự chạy live trên CloudShell đạt `PASS=19, FAIL=0` (`51008b3`) và kiểm thử trực tiếp trên trình duyệt trong Video Demo. |
| Script dọn dẹp toàn diện & đối soát Cost Explorer | Antigravity (Google Gemini) | Sinh khung `scripts/week4_cleanup.sh` và `scripts/cost_summary.py` (`efa81ff`). | Thêm chế độ `--dry-run`, lọc `None` khi gỡ `apiStages` trước khi xóa Usage Plan, bổ sung kiểm tra hậu dọn dẹp 7 nhóm tài nguyên (`7b48cef`), viết `tests/test_cleanup_script.py` đạt `37/37` (`4fd9c0a`), tự chạy thu thập Billing/Cost Explorer (`2e4133a`) và tự chạy xóa thật xác minh còn `0` tài nguyên (`0440461`). |
| Báo cáo tổng kết `final-report.md`, `README.md` & `worklog-week4.md` | Antigravity (Google Gemini) | Hỗ trợ dàn ý 9 mục theo Rubric, bảng so sánh Pool vs Silo/Bridge và soạn dàn ý kịch bản demo. | Tự đối chiếu toàn bộ số liệu đo thực tế trên AWS Console (`48` tài nguyên CFN, unit test `37/37`, live test `9/17/20/19`, Logs Insights `$0.000194`, Cost Explorer `$0.640247–$0.742904`), tự quay Video Demo `09:27`, kiểm tra cú pháp bảng Markdown và lịch sử commit mang email sinh viên `24110343@student.hcmute.edu.vn`. |
