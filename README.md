# Skill Gap — khoảng trống kỹ năng trên thị trường tuyển dụng IT Việt Nam

[![Offline tests](https://github.com/ZuyHung05/KHDL/actions/workflows/tests.yml/badge.svg)](https://github.com/ZuyHung05/KHDL/actions/workflows/tests.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-1d6ac4)
![Dữ liệu: 14.999 JD](https://img.shields.io/badge/d%E1%BB%AF%20li%E1%BB%87u-14.999%20JD-1d6ac4)
[![Code: MIT](https://img.shields.io/badge/code-MIT-5e5e5e)](LICENSE)

Đồ án môn **IT4930 — Khoa học dữ liệu**. Hệ thống đọc 14.999 tin tuyển dụng (JD) IT tại Việt Nam và trả lời ba câu hỏi
của một sinh viên: *kỹ năng của mình khớp với nghề nào*, *còn thiếu gì cho nghề mục tiêu*, và *với số giờ học có hạn
thì nên học gì trước*. Mọi con số đều truy về JD gốc và được kiểm chứng trên tập JD không dùng để xây mô hình.

<p align="center"><img src="docs/assets/demo.gif" width="860" alt="Demo: chọn hồ sơ mẫu Java, SQL, Git hướng Backend; hệ thống hiện mức đáp ứng theo nhóm nghề, kỹ năng còn thiếu kèm JD minh chứng, kế hoạch học 24 giờ và gợi ý học tiếp."></p>

📄 **Báo cáo đầy đủ:** [reports/final/BaoCao_KHDL.pdf](reports/final/BaoCao_KHDL.pdf) (27 trang, LaTeX) ·
📋 **Đặc tả:** [docs/reference/IT4930_Proposed_Project_Specification.md](docs/reference/IT4930_Proposed_Project_Specification.md)

## Chạy thử trong 2 phút

```bash
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn src.skillgap.api:app --port 8000
```

Lần đầu server cần 1–2 phút để nạp dữ liệu. Sau đó mở:

| Địa chỉ | Dành cho | Nội dung |
|---|---|---|
| <http://127.0.0.1:8000/> | Sinh viên | Nhập kỹ năng → mức đáp ứng, kỹ năng thiếu kèm JD minh chứng, kế hoạch học theo ngân sách giờ, mô phỏng what-if |
| <http://127.0.0.1:8000/story> | Người đọc | 13 phát hiện về thị trường, kèm giới hạn của dữ liệu |
| <http://127.0.0.1:8000/research> | Giảng viên, analyst | Lọc theo nghề/địa điểm/cấp độ, hồ sơ nghề, mạng kỹ năng, kết quả H1–H3 |
| <http://127.0.0.1:8000/docs> | Lập trình viên | API (FastAPI, chỉ đọc) |

| Trang chính | Câu chuyện dữ liệu | Bảng nghiên cứu | Điện thoại |
|---|---|---|---|
| <img src="docs/assets/home.png" alt="Trang chính: nhập kỹ năng và xem mức đáp ứng"> | <img src="docs/assets/story.png" alt="Trang câu chuyện dữ liệu: nguồn dữ liệu quyết định nghề nào hot"> | <img src="docs/assets/research.png" alt="Trang nghiên cứu: bảng kỹ năng theo lát cắt"> | <img src="docs/assets/mobile.png" width="150" alt="Giao diện trên điện thoại"> |

Giao diện có chế độ sáng/tối, dùng được bằng bàn phím, và chữ đạt chuẩn tương phản WCAG 2.2 AA.

## Kết quả chính

Đánh giá trên JD giữ lại (held-out), tách train/test theo cụm JD trùng để tránh rò rỉ, và chạy lại với cụm
gần trùng (MinHash); ở H3 chỉ mức 80 giờ còn ý nghĩa trong lần chạy lại này. Khoảng tin cậy
95% bằng bootstrap; H3 dùng thêm kiểm định hoán vị trên 16 nghề, hiệu chỉnh Holm cho 5 mức ngân sách.

| Câu hỏi | Kết quả | Kết luận |
|---|---|---|
| **H1** — Trích xuất có ngữ cảnh tốt hơn khớp từ khóa? | So với nhãn tham chiếu **do LLM tạo** (36 JD test): F1 0,936, từ khóa 0,860. Nhãn người mới có 3/120 JD | ⏳ Chưa kiểm định bằng nhãn người |
| **H2** — Ghép nghề có cấu trúc tốt hơn đếm kỹ năng trùng? | Recall@1 0,36 → 0,40 (+3,8 điểm, CI [1,5; 6,2]); NDCG@5 +4,4 điểm | 🔎 Thăm dò: có tín hiệu, nhãn nghề còn do luật |
| **H3** — Chọn kỹ năng theo lợi ích/chi phí tốt hơn chọn theo tần suất? | +1,48 điểm độ phủ ở 80 giờ (p<sub>Holm</sub> = 0,029), +0,91 ở 40 giờ (0,038); chưa có ý nghĩa ở 24 giờ | 🟡 Một phần: hướng bền khi nhiễu chi phí ×0,5–2, nhưng không còn ý nghĩa thống kê với bảng chi phí thứ hai |
| **Q4** — PageRank cá nhân hoá gợi ý kỹ năng tiếp theo tốt hơn? | Hit@5 0,448 so với 0,445; MRR 0,319 so với 0,318 | ❌ Không hơn cách đếm đơn giản |
| **Q5** — Thị trường nói gì? | CI/CD, Docker tăng 1,9–2,7 lần (2022→2026); lương lệch phải mạnh; JD gom theo bộ công nghệ hơn là theo nghề | Xem trang `/story` |

Báo cáo ghi rõ cả các kết quả âm và hạn chế: 36% JD không trích được kỹ năng nào, phần lớn do từ điển còn thiếu công
cụ của nghề dữ liệu (Excel, Power BI, Tableau…). Phân tích lỗi đầy đủ ở mục 12.8 của báo cáo.

## Kiến trúc

```mermaid
flowchart LR
  subgraph data [Dữ liệu]
    A[TopCV, ITviec<br/>crawl hằng tháng] --> P[preparation<br/>chuẩn hoá, khử trùng, gán nghề]
    B[Bộ JD công khai<br/>Tinix, VietJobs…] --> P
    P --> D[(datasets/eligible_jds.csv<br/>14.999 JD)]
  end
  subgraph analysis [Phân tích]
    D --> E[Trích xuất kỹ năng<br/>từ điển 0.2.0, 169 mục]
    E --> M[Khai phá<br/>EDA, luật kết hợp, mạng kỹ năng]
    E --> G[Khoảng trống kỹ năng<br/>độ phủ, minh chứng JD]
    G --> O[Tối ưu học tập<br/>knapsack 0/1 theo giờ]
  end
  subgraph product [Sản phẩm]
    M --> API[FastAPI chỉ đọc]
    G --> API
    O --> API
    API --> W[Web: /, /story, /research, /label]
  end
```

## Cấu trúc thư mục

| Thư mục | Nội dung |
|---|---|
| `crawlers/`, `src/collection/` | Thu thập TopCV, ITviec; lịch crawl tháng |
| `src/preparation/` | Chuẩn hoá, khử trùng, gán nghề, xuất bộ dữ liệu chung |
| `src/mining/` | Trích xuất kỹ năng, EDA, luật kết hợp, mạng kỹ năng, H2 |
| `src/skillgap/` | Khoảng trống kỹ năng, tối ưu học tập (H3, **bản chính thức**), phân tích thị trường, API và web (`static/`) |
| `src/decision/` | Bản cài đặt M06, M08–M10 và H3 độc lập trên kho 4.467 JD (`reports/decision/`), dùng để đối chiếu |
| `configs/` | Từ điển kỹ năng, phân loại nghề, bảng chi phí học (giả định) |
| `datasets/` | Bộ JD dùng chung và bảng phụ lương/năm đăng |
| `reports/` | Kết quả thực nghiệm (`evaluation/`, `mining/`) và báo cáo cuối (`final/`) |
| `tests/` | 170 kiểm thử offline, chạy trên GitHub Actions |
| `docs/` | Kiến trúc, hợp đồng dữ liệu, [sổ tay vận hành](docs/RUNBOOK.md) |

## Tái lập kết quả

```bash
make test                                   # 170 kiểm thử
make h3                                     # thực nghiệm H3 -> reports/evaluation/
python -m src.skillgap.insights             # Q4, Q5 -> reports/evaluation/next_skill_results.json
python reports/final/analysis.py            # thống kê của báo cáo (bootstrap, hoán vị, Holm)
python reports/final/extra.py               # độ nhạy chi phí, phân tích lỗi
python reports/final/tables.py && python reports/final/figures.py
cd reports/final && xelatex BaoCao_KHDL.tex # biên dịch báo cáo (chạy 2 lần)
```

Từ điển kỹ năng `0.2.0`: preparation và mining dùng cùng một quy tắc trích xuất; các tên ngắn C, Go, R chỉ được nhận khi có
ngữ cảnh lập trình. Kiểm tra bằng `python -m src.preparation.skill_dictionary check`; khi đổi từ điển, tạo release mới với
`--dictionary` và `--run-id` mới, không ghi đè release đã phát hành.

Thu thập dữ liệu, cập nhật bộ JD, API và công cụ gán nhãn: xem [docs/RUNBOOK.md](docs/RUNBOOK.md).
Ảnh trong README được chụp lại bằng `python scripts/readme_screens.py` khi server đang chạy.

## Nhóm

| Phần việc | Module (theo đặc tả) |
|---|---|
| Thu thập và chuẩn bị dữ liệu | M01 Thu thập · M02 Chuẩn bị, khử trùng |
| Khai phá dữ liệu | M03 Phân loại nghề · M05 EDA · M06 Mạng kỹ năng · M07 Ghép nghề (H2) |
| Trích xuất kỹ năng và đánh giá | M04 Trích xuất kỹ năng · M13 Đánh giá, tái lập |
| Khoảng trống kỹ năng và sản phẩm | M08 Khoảng trống · M09 Tối ưu học tập (H3) · M10 What-if · M12 Web, API |

## Giấy phép và dữ liệu

Mã nguồn theo giấy phép [MIT](LICENSE). Dữ liệu JD đến từ bên thứ ba và **không** thuộc giấy phép MIT: phần từ
[Tinix](https://huggingface.co/datasets/tinixai/vietnamese-job-descriptions) theo CC BY-NC 4.0 (chỉ phi thương mại, phải
ghi nguồn), phần từ [VietJobs](https://github.com/VinNLP/VietJobs) theo MIT. Email và số điện thoại trong JD đã được che.
Nguồn và điều kiện chi tiết: [docs/RUNBOOK.md](docs/RUNBOOK.md#dataset-chia-sẻ-cho-nhóm).
