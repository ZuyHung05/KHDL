# Báo cáo Person 3 — Skill Graph, Skill Gap, Optimization & H3 (M06, M08–M10)

## 1. Dữ liệu & Tính nhất quán đầu vào
- Nguồn JD: `/Users/macbook/Documents/Code/KHDL/datasets/eligible_jds.csv` (phiên bản corpus `skills_v030_20261221`).
- Tổng JD eligible: **14,999** | JD có ≥ 1 kỹ năng chuẩn (`|J+|`): **11,203**.
- Nguồn trích xuất kỹ năng: `dictionary` (dictionary `0.3.0`, taxonomy `1.0.0`).

## 2. M06 — Đồ thị đồng xuất hiện kỹ năng (Skill Co-occurrence Graph)
- Số nút kỹ năng (≥ 10 JD): **212** | Số cạnh `co_occurs_with` (≥ 5 JD chung, lift ≥ 1.0): **5180**.
- Số cộng đồng (Louvain): **6** (Modularity = `0.2154`).
- Lưu ý khoa học: Quan hệ cạnh 'co_occurs_with' chỉ phản ánh hai kỹ năng hay xuất hiện cùng nhau trong JD, KHÔNG phải quan hệ nhân quả và KHÔNG tự suy ra thứ tự học tiên quyết (prerequisite_of).

## 3. M08–M10 — Ví dụ luồng Target Mode (Backend, biết Python/SQL/Git, ngân sách 24h)
- Nhóm mẫu Backend: `|J| = 834`, `|J+| = 824`.
- Coverage ban đầu: **0.1084** (10.84%).
- M09 Đề xuất tối ưu (exact_knapsack, 24.0h / 24.0h): **REST API, Agile, Redis** → coverage ước tính **0.2016** (tăng **+9.32** điểm %).
- M10 What-if thêm Docker + PostgreSQL: `0.1084` → `0.1843` (**+7.59%**).

## 4. Thực nghiệm H3 — So sánh tối ưu theo ngân sách giờ trên Held-out Test
- Chia dữ liệu theo `duplicate_cluster_id` (seed=4930): Train **11,998** JD | Test **3,001** JD | Rò rỉ cluster giữa Train/Test: **0**.
- Số hồ sơ × ngân sách thử nghiệm: **225** trials (75 profiles × 3 mức giờ [12.0, 24.0, 40.0]).
- Tổng số lần vi phạm ràng buộc (quá giờ / sai tiên quyết): **0**.

### Kết quả trung bình trên Held-out Test
| Phương pháp | Mean Coverage Gain (Test) | Thắng / Hòa / Thua vs Baseline | 95% CI chênh lệch | Wilcoxon p-value |
|---|---:|---|---|---:|
| Baseline (Frequency) | +12.41% | — | — | — |
| Greedy (Gain / Hour) | +12.45% | 99 / 70 / 56 | [-0.33%, +0.41%] | 0.04540155 |
| Exact Knapsack | +12.85% | 86 / 108 / 31 | [+0.14%, +0.75%] | 4.43e-06 |

- **Kết luận H3 trên bộ giả định giờ học hiện tại:** Exact Knapsack vượt Baseline có ý nghĩa thống kê (`exact_supported = True`, 95% CI `[+0.14%, +0.75%]`, p = `4.43e-06`); Greedy (`greedy_supported = False`, 95% CI `[-0.33%, +0.41%]`, p = `0.04540155`).

### Kết quả theo ngân sách giờ
| Ngân sách | Số trials | Baseline (Test) | Greedy (Test) | Exact (Test) | Chênh lệch Exact vs Baseline |
|---:|---:|---:|---:|---:|---:|
| 12h | 75 | +5.55% | +5.63% | +5.68% | +0.13% |
| 24h | 75 | +12.65% | +12.96% | +13.30% | +0.65% |
| 40h | 75 | +19.02% | +18.76% | +19.57% | +0.55% |

### Kiểm tra độ vững (Ablation & Sensitivity)
- **Chỉ giữ kỹ năng kỹ thuật (bỏ Agile/Scrum/Kanban/Jira/Confluence):** Baseline `+10.32%` vs Greedy `+10.16%` vs Exact `+10.49%` (supported = `False`).
- **Nhiễu ±25% ước lượng giờ học:** Baseline `+12.17%` vs Greedy `+12.20%` vs Exact `+12.62%` (supported = `True`).

## 5. Giới hạn khoa học cần nêu trong báo cáo cuối kỳ
- Số giờ học mỗi kỹ năng (`skill_learning_costs.v1.json`) là ước lượng giả định ban đầu, có thể sai lệch tùy nền tảng của từng sinh viên.
- Chỉ số coverage phản ánh độ bao phủ kỹ năng được đề cập trong mẫu JD thu thập được, không phải xác suất trúng tuyển hay năng lực thực tế.
- Cạnh `co_occurs_with` trong Skill Graph phản ánh sự đồng xuất hiện thống kê, không suy ra quan hệ tiên quyết.
- Từ điển hiện tại (`0.3.0`) đã kích hoạt `Java`, `Go`, `C`, `R`, `REST API`; tuy nhiên từ `Make` vẫn có thể bắt nhầm cụm tiếng Anh phổ thông (hiện được giữ là `unknown_cost` trong bảng giờ học).
