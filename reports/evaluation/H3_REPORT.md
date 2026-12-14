# H3 — Chọn kỹ năng theo ngân sách giờ

**Giả thuyết:** chọn kỹ năng theo gain/cost (greedy) hoặc nghiệm tối ưu knapsack cho mức tăng coverage trên JD held-out lớn hơn chọn theo tần suất, ở cùng ngân sách giờ.

- Dữ liệu: 15 role đủ mẫu, 450 hồ sơ mô phỏng (lấy từ JD train), tách train/held-out theo `duplicate_cluster_id`.
- Vi phạm ngân sách: **0** trên 9000 lần chọn.
- Giờ học là **giả định** (`learning_cost_assumptions.v1`), nên kết luận là về thuật toán dưới giả định đó.

## Kết quả theo ngân sách (điểm % coverage held-out)

| Ngân sách | Frequency | Gain only | Greedy | Exact | Exact − Frequency (CI 95%) | Thắng/Hoà/Thua | H3 |
|---:|---:|---:|---:|---:|---|---|---|
| 8h | +4.76 | +4.96 | +5.47 | +5.04 | +0.28 [+0.06, +0.51] | 46/378/26 | supported |
| 16h | +12.15 | +13.69 | +14.32 | +14.39 | +2.24 [+1.97, +2.53] | 223/217/10 | supported |
| 24h | +19.73 | +19.55 | +21.19 | +21.07 | +1.33 [+1.10, +1.57] | 158/276/16 | supported |
| 40h | +24.07 | +23.85 | +26.11 | +26.34 | +2.27 [+1.92, +2.64] | 193/209/48 | supported |
| 80h | +34.12 | +34.10 | +36.40 | +36.94 | +2.82 [+2.34, +3.28] | 251/140/59 | supported |

## Ablation: mọi kỹ năng cùng 20 giờ

Khi chi phí như nhau, lợi thế còn lại chỉ đến từ việc dùng gain thật thay cho tần suất.

| Ngân sách | Exact − Frequency (CI 95%) | H3 |
|---:|---|---|
| 8h | +0.00 [+0.00, +0.00] | inconclusive |
| 16h | +0.00 [+0.00, +0.00] | inconclusive |
| 24h | -0.23 [-0.35, -0.11] | not_supported |
| 40h | -0.29 [-0.46, -0.11] | not_supported |
| 80h | +1.04 [+0.77, +1.34] | supported |

## Theo role (ngân sách 24h)

| Role | Frequency | Exact | Chênh |
|---|---:|---:|---:|
| UI/UX | +80.72 | +86.90 | +6.17 |
| Fullstack | +4.06 | +9.47 | +5.41 |
| Mobile | +13.62 | +17.89 | +4.28 |
| Backend | +7.72 | +10.24 | +2.51 |
| AI/ML Engineer | +3.49 | +4.59 | +1.10 |
| Business Analyst | +35.94 | +36.52 | +0.58 |
| Embedded | +13.76 | +14.06 | +0.30 |
| Cybersecurity | +8.95 | +9.18 | +0.23 |
| Data Analyst/BI | +29.95 | +29.95 | +0.00 |
| Data Scientist | +10.62 | +10.62 | +0.00 |
| DevOps/SRE | +9.25 | +9.25 | +0.00 |
| QA/Testing | +31.34 | +31.34 | +0.00 |
| Frontend | +11.35 | +11.35 | -0.00 |
| Data Engineer | +19.93 | +19.75 | -0.18 |
| System/Network/IT Support | +15.26 | +14.87 | -0.40 |

## Giới hạn

- Hồ sơ người dùng là mô phỏng từ JD, chưa phải hồ sơ sinh viên thật.
- Số giờ học theo loại kỹ năng là giả định của nhóm; chưa có nguồn kiểm chứng.
- Chưa có dữ liệu tiên quyết được kiểm chứng nên không đánh giá dependency-aware optimization.
- Coverage là độ bao phủ kỹ năng được nhắc trong JD, không phải năng lực hay xác suất trúng tuyển.
