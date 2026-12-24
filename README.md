<div align="center">

# Skill Gap

**Nhà tuyển dụng IT cần gì mà bạn chưa có, và nên học gì trước?**

Phân tích 14.999 tin tuyển dụng IT tại Việt Nam, chỉ ra kỹ năng còn thiếu<br>và lập kế hoạch học vừa với số giờ bạn có.

[![Tests](https://github.com/ZuyHung05/KHDL/actions/workflows/tests.yml/badge.svg)](https://github.com/ZuyHung05/KHDL/actions/workflows/tests.yml)
![Python 3.11+](https://img.shields.io/badge/Python-3.11+-1d6ac4?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
[![License: MIT](https://img.shields.io/badge/code-MIT-5e5e5e)](LICENSE)

[**Chạy thử**](#chạy-thử) · [**Kết quả**](#kết-quả-đánh-giá) · [**Kiến trúc**](#kiến-trúc) · [**Vận hành**](docs/RUNBOOK.md)

<img src="docs/assets/landing.png" width="860" alt="Trang giới thiệu Skill Gap, bên phải là một tin tuyển dụng thật với các kỹ năng được đánh dấu">

</div>

| 14.999 | 7 | 233 | 17 | 216 |
|:---:|:---:|:---:|:---:|:---:|
| tin tuyển dụng IT | nguồn dữ liệu | kỹ năng chuẩn hoá | nghề | kiểm thử tự động |

## Dùng như thế nào

Kể về mình bằng vài câu, hoặc dán phần kỹ năng trong CV:

> *"Mình là sinh viên năm 3, đã học Java, SQL và Git, muốn làm backend. Mỗi tuần rảnh 6 giờ, trong 4 tuần."*

<p align="center"><img src="docs/assets/demo.gif" width="820" alt="Demo: từ đoạn giới thiệu, hệ thống hiện mức đáp ứng, kỹ năng còn thiếu, kế hoạch học 24 giờ và gợi ý học tiếp"></p>

<table>
<tr>
<td width="50%" valign="top">

**1. Bạn còn thiếu gì?**

Kỹ năng nào nghề này hay cần mà bạn chưa có, bao nhiêu phần trăm tin yêu cầu, kèm trích đoạn từ tin thật.

<img src="reports/final/shots/p_gap.png" alt="Danh sách kỹ năng còn thiếu cho nghề Backend, REST API đứng đầu với 51,5% tin yêu cầu">

</td>
<td width="50%" valign="top">

**2. Học gì trước với số giờ có hạn?**

Chọn nhóm kỹ năng giúp bạn đáp ứng nhiều tin nhất trong quỹ giờ. Số giờ lấy từ thời lượng khóa học thật.

<img src="reports/final/shots/p_plan.png" alt="Kế hoạch học 24 giờ cho nghề Backend, mức đáp ứng từ 11,7% lên 23,1%">

</td>
</tr>
</table>

> Mức đáp ứng đo kỹ năng bạn khai so với kỹ năng ghi trong tin. Nó không phải xác suất trúng tuyển.

## Dữ liệu nói gì

<table>
<tr>
<td width="50%" valign="top">

**Kỹ năng nào hay đi cùng nhau?**

<img src="docs/assets/network.png" alt="Mạng 40 kỹ năng, đường nối là các cặp hay xuất hiện trong cùng một tin">

</td>
<td width="50%" valign="top">

**Kỹ năng nào đang lên?** CI/CD tăng 3,3 lần, Kubernetes 2,5 lần.

<img src="docs/assets/trend.png" alt="Bảng kỹ năng tăng và giảm đều trong giai đoạn 2022 đến 2026">

</td>
</tr>
<tr>
<td width="50%" valign="top">

**Nghề nào được trả cao hơn?** Trung vị cao nhất: AI/ML Engineer, 30 triệu.

<img src="docs/assets/salary.png" alt="Phân bố lương quảng cáo theo nghề">

</td>
<td width="50%" valign="top">

**Mỗi nghề cần gì?** Python và SQL trải nhiều nghề, Figma chỉ của UI/UX.

<img src="docs/assets/heatmap.png" alt="Bản đồ nhiệt tỷ lệ tin nhắc tới 18 kỹ năng theo 16 nghề">

</td>
</tr>
</table>

Lương là mức ghi trong tin, xu hướng tính trên một nguồn duy nhất để các năm so được với nhau. Trang `/story` có đủ 12 phát hiện.

<details>
<summary><b>Giao diện tối và điện thoại</b></summary>
<br>
<p align="center">
<img src="docs/assets/story-dark.png" height="380" alt="Trang dữ liệu ở chế độ tối">
<img src="docs/assets/mobile.png" height="380" alt="Trang phân tích trên điện thoại">
</p>
</details>

## Chạy thử

```bash
git clone https://github.com/ZuyHung05/KHDL.git && cd KHDL
python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn src.skillgap.api:app --port 8000
```

Mở <http://127.0.0.1:8000>. Lần đầu server cần 1–2 phút để nạp dữ liệu.

| Trang | Nội dung |
|---|---|
| `/` | Giới thiệu, xem nhanh nhu cầu kỹ năng theo nghề |
| `/app` | Phân tích hồ sơ: mức đáp ứng, kỹ năng thiếu, kế hoạch học, thử bật tắt từng kỹ năng |
| `/story` | 12 phát hiện về thị trường tuyển dụng |
| `/research` | Lọc theo nghề, địa điểm, cấp độ; hồ sơ nghề; mạng kỹ năng |
| `/check` | Trang gán nhãn Có / Không để kiểm tra phần trích kỹ năng |
| `/docs` | Tài liệu API |

<details>
<summary><b>Tuỳ chọn: đọc câu phức tạp bằng Gemini</b></summary>

Mặc định, một bộ luật đọc đoạn giới thiệu của người dùng, đủ cho câu đơn giản và không gửi gì ra ngoài. Để hiểu câu phức
tạp hơn, chạy `cp .env.example .env.local`, tạo key ở [Google AI Studio](https://aistudio.google.com/apikey) rồi điền
`SKILLGAP_PROFILE_API_KEY=<key>`.

- Gemini chỉ tách kỹ năng, nghề và thời gian; mọi con số vẫn tính từ tin tuyển dụng.
- Email, số điện thoại và liên kết được che trước khi gửi; người dùng có thể chọn không gửi.
- Khi Gemini lỗi hoặc quá tải, bộ luật đọc thay.

So hai cách đọc trên các câu mẫu: `python scripts/check_profile_reader.py`.

</details>

## Kết quả đánh giá

Đo trên tin giữ lại, không dùng khi xây mô hình. Tập train và test được tách theo cụm tin trùng để tránh rò rỉ; khoảng tin cậy 95% bằng bootstrap.

| Câu hỏi | Kết quả | Kết luận |
|---|---|---|
| Từ kỹ năng, đoán đúng nghề được bao nhiêu? | Đúng ngay vị trí đầu 58,2%, trong 3 nghề đầu 87,8%; hơn cách đếm kỹ năng trùng 6,3 điểm [4,0; 9,0] | Có tín hiệu; đáp án do bộ quy tắc gán, chưa phải người |
| Trích xuất kỹ năng có khớp không? | F1 0,971 [0,961; 0,979] trên 200 tin gán độc lập, chưa dùng khi sửa từ điển; hơn khớp từ khoá 9,1 đến 12,4 điểm. Trên 34 tin có câu kiểm tra: 0,949 | Mỗi tin một người gán; chưa đo được độ đồng thuận giữa hai người |
| Nghề do quy tắc gán có đúng không? | Đúng 157/164 tin quy tắc đã gán nghề [0,915; 0,979]; 94/94 ở lần kiểm tra trước | 36/200 tin bị để `unknown`; tính cả chúng, macro-F1 là 0,836 |
| Kế hoạch tối ưu có hơn chọn kỹ năng phổ biến nhất? | +1,07 điểm ở 80 giờ [0,24; 2,05]; không khác ở 8–40 giờ | Chỉ có lợi khi quỹ giờ lớn, chưa qua hiệu chỉnh đa so sánh (p = 0,154) |
| Gợi ý bằng PageRank có hơn đếm đồng xuất hiện? | Hit@5 0,438 so với 0,434 | Không hơn; chỉ dùng để giải thích gợi ý |

### Trích kỹ năng qua nhiều lớp lọc

Một đoạn chữ chỉ thành kỹ năng khi qua đủ ba lớp trong [`skill_dictionary.py`](src/preparation/skill_dictionary.py):

1. **Khớp tên gọi.** So với mọi tên gọi đã duyệt của 233 kỹ năng, có ranh giới từ (`Java` không khớp `JavaScript`).
2. **Giải quyết chồng lấn.** Hai tên gọi đè lên nhau thì giữ đoạn dài hơn (`Spring Boot` thắng `Spring`).
3. **Luật ngữ cảnh.** Tên trùng với từ thường (`Go`, `R`, `C`, `Excel`) chỉ được nhận khi câu xung quanh hợp nghĩa. Ví dụ
   `Go` phải đi cùng "lập trình", "golang" hoặc tên một ngôn ngữ khác, nên "Lập trình Go, Python" cho ra Go còn
   "let us go to work" thì không.

Chúng tôi đã thử thêm một mô hình học máy làm lớp tìm kỹ năng bị bỏ sót: một mô hình tiếng Anh dùng sẵn (JobBERT) và một
mô hình tiếng Việt huấn luyện từ 28.282 đoạn văn mà từ điển đã gán (multilingual-e5-small, 2 epoch trên GPU).
Kết quả trên cùng 34 tin có nhãn người:

| Cách trích | F1 | Chênh so với từ điển, điểm [CI 95%] |
|---|---:|---:|
| Từ điển + luật ngữ cảnh (đang dùng) | **0,949** | |
| JobBERT | 0,896 | −5,3 [−8,0; −3,3] |
| Mô hình tiếng Việt tự huấn luyện | 0,936 | −1,3 [−3,1; +0,5] |
| Từ điển gộp thêm mô hình tiếng Việt | 0,949 | −0,1 [−1,5; +1,3] |

Thêm lớp mô hình chỉ tìm thêm được 5 kỹ năng đúng trên 34 tin và F1 không tăng, trong khi phải chạy thêm một mô hình
470 MB. Vì vậy pipeline giữ ba lớp trên; mã và kết quả so sánh nằm ở [`reports/final/ml_skill_ner/`](reports/final/ml_skill_ner/).

**Giới hạn cần biết.** 25% tin không trích được kỹ năng nào, phần lớn vì văn bản nguồn bị cắt hoặc tin chỉ mô tả công việc
bằng lời. 60% kho đến từ một nguồn, nên số tin mỗi nghề không phản ánh quy mô tuyển dụng. Số giờ học là độ dài khoá nhập
môn, không phải thời gian để thành thạo. Phân tích đầy đủ có trong báo cáo LaTeX ở [`reports/final/`](reports/final/BaoCao_KHDL.tex) (biên dịch theo mục [Tái lập kết quả](#tái-lập-kết-quả)).

## Kiến trúc

```mermaid
flowchart LR
  subgraph data [Dữ liệu]
    A[TopCV, ITviec<br/>thu thập hằng tháng] --> P[Chuẩn hoá<br/>khử trùng, gán nghề]
    B[Bộ tin công khai<br/>Tinix, VietJobs…] --> P
    P --> D[(14.999 tin)]
  end
  subgraph analysis [Phân tích]
    D --> E[Trích xuất kỹ năng<br/>tên gọi, chồng lấn, ngữ cảnh]
    E --> M[Khai phá<br/>xu hướng, lương, mạng kỹ năng]
    E --> G[Khoảng trống kỹ năng<br/>kèm trích đoạn tin]
    G --> O[Tối ưu học tập<br/>knapsack theo giờ]
  end
  subgraph product [Sản phẩm]
    M --> API[FastAPI]
    G --> API
    O --> API
    API --> W[Web]
    U[Lời tự kể, CV] --> API
  end
```

| Thư mục | Nội dung |
|---|---|
| `crawlers/`, `src/collection/` | Thu thập TopCV, ITviec |
| `src/preparation/` | Chuẩn hoá, khử trùng, gán nghề, từ điển và trích kỹ năng, kiểm tra trôi dữ liệu |
| `src/mining/` | Thống kê, luật kết hợp, ghép nghề |
| `src/skillgap/` | Khoảng trống kỹ năng, kế hoạch học, phân tích thị trường, API và web |
| `src/decision/` | Bản cài đặt độc lập của phần tối ưu, dùng để đối chiếu |
| `configs/`, `datasets/` | Từ điển kỹ năng, phân loại nghề, giờ học; bộ tin dùng chung |
| `reports/` | Kết quả thực nghiệm và mã nguồn báo cáo LaTeX |
| `tests/` | 216 kiểm thử offline, chạy trên GitHub Actions |

## Tái lập kết quả

```bash
make test                                   # 216 kiểm thử
make h3                                     # so sánh kế hoạch học theo ngân sách giờ
python -m src.skillgap.insights             # phân tích thị trường, gợi ý kỹ năng tiếp theo
python reports/final/analysis.py            # bootstrap, kiểm định hoán vị, hiệu chỉnh Holm
python reports/final/extra.py               # độ nhạy chi phí, phân tích lỗi
python -m src.skillgap.check evaluate       # chấm phần trích kỹ năng trên nhãn từ trang /check
python -m src.skillgap.b200                  # chấm trên 200 tin do Nguyễn Duy Hưng gán độc lập
python reports/final/ml_skill_ner/compare.py   # so từ điển với hai mô hình học máy
python reports/final/tables.py && python reports/final/figures.py
cd reports/final && xelatex BaoCao_KHDL.tex # biên dịch báo cáo, chạy 2 lần
```

Tài liệu thêm: [kiến trúc](docs/ARCHITECTURE.md) · [pipeline dữ liệu](docs/DATA_PIPELINE.md) · [hợp đồng dữ liệu](docs/CURATED_DATA_CONTRACT.md) ·
[từ điển kỹ năng 0.3.0](docs/DICTIONARY_0.3.0.md) · [đặc tả](docs/reference/IT4930_Proposed_Project_Specification.md) · [sổ tay vận hành](docs/RUNBOOK.md)

## Giấy phép và dữ liệu

Đồ án môn **IT4930, Khoa học dữ liệu**, Đại học Bách khoa Hà Nội. Mã nguồn theo giấy phép [MIT](LICENSE). Dữ liệu từ bên thứ ba **không** thuộc giấy phép này:

- [Tinix](https://huggingface.co/datasets/tinixai/vietnamese-job-descriptions): CC BY-NC 4.0, chỉ dùng phi thương mại và phải ghi nguồn.
- [VietJobs](https://github.com/VinNLP/VietJobs): MIT.
- [Coursera course dataset](https://huggingface.co/datasets/azrai99/coursera-course-dataset): Apache-2.0, dùng cho thời lượng khóa học.

Email và số điện thoại trong tin đã được che. Các nguồn còn lại: [sổ tay vận hành](docs/RUNBOOK.md#dataset-chia-sẻ-cho-nhóm).
