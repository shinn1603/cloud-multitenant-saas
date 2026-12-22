# Per-Tenant Cost Report (CloudWatch Logs Insights)

- **Account ID:** `010516407829` | **Region:** `us-east-1`
- **Log Group:** `/aws/lambda/MultiTenantSaaS-CFN-ItemsFunction`
- **Window:** Last `168` hours | **Generated (UTC+7):** `2026-12-22 11:42:49 +0700`

| Tenant | Plan | Requests | 4XX | Security Events | Duration (ms) | Lambda GB-s | RCU | WCU | API GW ($) | Lambda ($) | DDB ($) | Total ($) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `beta` | `PRO` | 16 | 1 | 1 | 8216.28 | 2.054070 | 7.50 | 2.00 | 0.000056 | 0.000037 | 0.000004 | 0.000098 |
| `acme` | `FREE` | 22 | 9 | 5 | 132.92 | 0.033230 | 8.00 | 10.00 | 0.000077 | 0.000005 | 0.000015 | 0.000096 |
| **Total** | **—** | **38** | **10** | **6** | **8349.20** | **2.087300** | **15.50** | **12.00** | **0.000133** | **0.000042** | **0.000019** | **0.000194** |
