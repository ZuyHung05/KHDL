# Báo cáo Person 2 — Role & Market Analyst (M03, M05, M07, H2)

## 1. Dữ liệu & Taxonomy mở
- Nguồn JD: `/Users/macbook/Documents/Code/KHDL/datasets/eligible_jds.csv` (tổng **4,467** JD eligible; đại diện **4,903** bản ghi gốc trước dedup).
- Taxonomy nghề: phiên bản `1.0.0` (17 nghề trong catalog; không khóa cứng 4 nghề).
- Từ điển kỹ năng: `dictionary` (phiên bản `0.1.0`).
- Số JD trích xuất được ≥ 1 kỹ năng (`|J+|`): **2,893/4,467** (thiếu kỹ năng: 35.24%).
- Ngưỡng đủ mẫu so sánh: `|J+| >= 30` → **15** nghề đủ mẫu, **2** nghề gắn nhãn `insufficient_data`.

## 2. M03 — Đánh giá phân loại nghề
- Số JD chưa rõ nghề (`unknown`): **1,157** (25.9%).
- Hàng đợi cần kiểm tra (`unknown` / `ambiguous` / `body_only_heuristic`): **1,337** JD (xuất mẫu tại `role_error_samples.csv`).
- Trạng thái đánh giá trên nhãn độc lập: `pending_human_labels` (chưa có file nhãn tay; giữ nguyên `None` thay vì bịa chỉ số).

## 3. M05 — EDA & Tác động chuẩn hoá
- Trước chuẩn hoá (cột `skills` regex thô): 2,641 JD có kỹ năng (78 kỹ năng duy nhất).
- Sau chuẩn hoá (`skill_dictionary.v1.json`): 2,893 JD có kỹ năng (164 kỹ năng duy nhất).

### Các insight chính có bằng chứng JD
- **insight_overall_top_skills**: Trên toàn bộ corpus có trích xuất được kỹ năng (|J+|=2,893/4,467), 3 kỹ năng dẫn đầu là: Python (29.76%, n=861/2893), SQL (28.9%, n=836/2893), Java (26.48%, n=766/2893). *(Caveat: Phản ánh các kỹ năng đã approved trong từ điển; một số kỹ năng trạng thái candidate chưa được tính.)*
- **insight_missingness_and_unknowns**: Tỷ lệ thiếu dữ liệu đáng kể: 1157/4467 JD (25.9%) chưa xác định primary_role (`unknown`), 3293/4467 JD (73.7%) không ghi rõ cấp độ (`seniority_norm`), và 1574/4467 JD không trích xuất được kỹ năng nào. *(Caveat: Không tự suy đoán giá trị thiếu; các phép tính coverage loại JD rỗng kỹ năng khỏi mẫu số |J+|.)*
- **insight_role_differentiation**: Nhu cầu kỹ năng phân hóa rõ theo từng nghề đủ mẫu: AI/ML Engineer (n+=98): Python (88.78%) & PyTorch (50.0%); Backend (n+=326): Java (49.69%) & Docker (44.79%); Business Analyst (n+=84): Agile (45.24%) & Jira (30.95%); Cybersecurity (n+=43): Python (51.16%) & Amazon Web Services (39.53%). *(Caveat: Chỉ so sánh các nhóm nghề có |J+| >= 30; các nhóm ít mẫu hơn được gắn nhãn insufficient_data.)*

## 4. M07 & H2 — Role Profiles & Role Matching (Explore Mode)
- Trạng thái H2: `exploratory_pending_independent_labels` (số truy vấn đánh giá: **200**).
- Ghi chú khoa học: Chưa có bộ nhãn hồ sơ–role độc lập (profile_role_labels.csv). Kết quả dưới đây chỉ là kiểm thử thăm dò (exploratory) dùng 20% JD held-out làm proxy, không được dùng để khẳng định H2 đã được chứng minh.

| Phương pháp | NDCG@3 | NDCG@5 | Recall@3 | Recall@5 |
|---|---:|---:|---:|---:|
| Baseline (Simple Overlap) | 0.565 | 0.6242 | 0.705 | 0.85 |
| Weighted Structural (TF-IDF + Cosine) | 0.6408 | 0.6922 | 0.775 | 0.9 |
