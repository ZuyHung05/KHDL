# Báo cáo Person 3 — Skill Graph, Skill Gap, Optimization & H3 (M06, M08–M10)

## 1. Dữ liệu & Tính nhất quán đầu vào
- Nguồn JD: `/home/fiores/Documents/Data Science/KHDL/datasets/eligible_jds.csv` (phiên bản corpus `skills_v020_20261212_final`).
- Tổng JD eligible: **4,467** | JD có ≥ 1 kỹ năng chuẩn (`|J+|`): **2,890**.
- Nguồn trích xuất kỹ năng: `p2_export:jd_skills_extracted.csv` (dictionary `0.2.0`, taxonomy `1.0.0`).

## 2. M06 — Đồ thị đồng xuất hiện kỹ năng (Skill Co-occurrence Graph)
- Số nút kỹ năng (≥ 10 JD): **128** | Số cạnh `co_occurs_with` (≥ 5 JD chung, lift ≥ 1.0): **2364**.
- Số cộng đồng (Louvain): **4** (Modularity = `0.1477`).
- Lưu ý khoa học: Quan hệ cạnh 'co_occurs_with' chỉ phản ánh hai kỹ năng hay xuất hiện cùng nhau trong JD, KHÔNG phải quan hệ nhân quả và KHÔNG tự suy ra thứ tự học tiên quyết (prerequisite_of).

## 3. M08–M10 — Ví dụ luồng Target Mode (Backend, biết Python/SQL/Git, ngân sách 24h)
- Nhóm mẫu Backend: `|J| = 331`, `|J+| = 326`.
- Coverage ban đầu: **0.1145** (11.45%).
- M09 Đề xuất tối ưu (greedy_gain_per_cost, 24.0h / 24.0h): **Agile, REST API, Redis** → coverage ước tính **0.2075** (tăng **+9.30** điểm %).
- M10 What-if thêm Docker + PostgreSQL: `0.1145` → `0.1968` (**+8.23%**).

## 4. Thực nghiệm H3 — So sánh tối ưu theo ngân sách giờ trên Held-out Test
- Chia dữ liệu theo `duplicate_cluster_id` (seed=4930): Train **3,574** JD | Test **893** JD | Rò rỉ cluster giữa Train/Test: **0**.
- Số hồ sơ × ngân sách thử nghiệm: **105** trials (35 profiles × 3 mức giờ [12.0, 24.0, 40.0]).
- Tổng số lần vi phạm ràng buộc (quá giờ / sai tiên quyết): **0**.

### Kết quả trung bình trên Held-out Test
| Phương pháp | Mean Coverage Gain (Test) | Thắng / Hòa / Thua vs Baseline | 95% CI chênh lệch | Wilcoxon p-value |
|---|---:|---|---|---:|
| Baseline (Frequency) | +16.21% | — | — | — |
| Greedy (Gain / Hour) | +16.81% | 50 / 38 / 17 | [+0.15%, +0.99%] | 0.00374589 |
| Exact Knapsack | +17.02% | 41 / 54 / 10 | [+0.40%, +1.18%] | 0.00017042 |

- **Kết luận H3 trên bộ giả định giờ học hiện tại:** Exact Knapsack vượt Baseline có ý nghĩa thống kê (`exact_supported = True`, 95% CI `[+0.40%, +1.18%]`, p = `0.00017042`); Greedy (`greedy_supported = True`, 95% CI `[+0.15%, +0.99%]`, p = `0.00374589`).

### Kết quả theo ngân sách giờ
| Ngân sách | Số trials | Baseline (Test) | Greedy (Test) | Exact (Test) | Chênh lệch Exact vs Baseline |
|---:|---:|---:|---:|---:|---:|
| 12h | 35 | +7.06% | +7.73% | +7.73% | +0.67% |
| 24h | 35 | +18.09% | +18.19% | +18.51% | +0.42% |
| 40h | 35 | +23.46% | +24.50% | +24.81% | +1.34% |

### Kiểm tra độ vững (Ablation & Sensitivity)
- **Chỉ giữ kỹ năng kỹ thuật (bỏ Agile/Scrum/Kanban/Jira/Confluence):** Baseline `+12.91%` vs Greedy `+13.42%` vs Exact `+13.44%` (supported = `True`).
- **Nhiễu ±25% ước lượng giờ học:** Baseline `+16.44%` vs Greedy `+17.32%` vs Exact `+17.65%` (supported = `True`).

## 5. Giới hạn khoa học cần nêu trong báo cáo cuối kỳ
- Số giờ học mỗi kỹ năng (`skill_learning_costs.v1.json`) là ước lượng giả định ban đầu, có thể sai lệch tùy nền tảng của từng sinh viên.
- Chỉ số coverage phản ánh độ bao phủ kỹ năng được đề cập trong mẫu JD thu thập được, không phải xác suất trúng tuyển hay năng lực thực tế.
- Cạnh `co_occurs_with` trong Skill Graph phản ánh sự đồng xuất hiện thống kê, không suy ra quan hệ tiên quyết.
- Từ điển hiện tại (`0.2.0`) đã kích hoạt `Java`, `Go`, `C`, `R`, `REST API`; tuy nhiên từ `Make` vẫn có thể bắt nhầm cụm tiếng Anh phổ thông (hiện được giữ là `unknown_cost` trong bảng giờ học).
