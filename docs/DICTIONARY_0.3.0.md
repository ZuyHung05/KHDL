# Đề xuất từ điển kỹ năng 0.3.0 (chờ nhóm duyệt)

Nhánh `feature/tu-dien-0.3`. Từ điển là tệp dùng chung, nên cần cả nhóm đồng ý trước khi gộp.

## Kết quả trên 14.999 JD (cùng một đoạn văn bản cho hai phiên bản)

| | 0.2.0 | 0.3.0 |
|---|---:|---:|
| Kỹ năng / bí danh | 169 / 193 | 233 / 355 |
| JD không trích được kỹ năng nào | 5.431 (36,2%) | 3.796 (25,3%) |
| Tổng số cặp JD–kỹ năng | 56.950 | 75.983 |

Độ khớp với **nhãn tham chiếu do LLM tạo** (52 JD, chỉ tính 169 kỹ năng của 0.2.0):

| | P | R | F1 | Nhận nhầm | Bỏ sót |
|---|---:|---:|---:|---:|---:|
| 0.2.0 | 0,968 | 0,909 | 0,938 | 10 | 30 |
| 0.3.0 | 0,994 | 0,967 | 0,980 | 2 | 11 |

Đây **không** phải độ chính xác so với nhãn người, và con số 0.3.0 **lạc quan**: các luật được viết sau khi đã xem lỗi
(gồm lỗi trong 36 JD test) và danh sách tên thiếu lấy từ toàn bộ dữ liệu. Không dùng nó để kết luận H1.

Mẫu ngẫu nhiên 150 cặp mới (`reports/mining/dictionary_0.3.0_sample.csv`): 148 đúng rõ ràng, 2 ở mức ranh giới.
Mẫu do Claude đọc, chưa có người kiểm tra. Mẫu được rút sau lần sửa luật cuối cùng.

## Thay đổi

1. **Thêm bí danh cho kỹ năng đã có**: ReactJS, NodeJS, VueJS, NextJS, ExpressJS, AngularJS, RESTful, Kafka, MS SQL, ASP.NET, GitHub/GitLab (tính là Git)...
2. **Thêm 64 kỹ năng**: Excel, Power BI, Tableau, HTML, CSS, Photoshop, Illustrator, RabbitMQ, Firebase, VMware, Cisco, Windows Server, SAP, WordPress...
3. **Từ thường trùng tên công cụ phải có ngữ cảnh**: Make (bỏ 455 JD kiểu "make sure"), React ("ReAct", "react to"), Excel ("excel in"), Spark, Spring, Oracle, Sketch, SAP; HTML không bắt đuôi `.html` của đường link.
4. Hàm trích xuất bỏ qua sớm các bí danh không xuất hiện trong văn bản. Hàm của mining, decision và preparation được đối chiếu trên mẫu JD và cho cùng kết quả.

## Cần nhóm quyết định

- GitHub, GitLab, Bitbucket tính là **Git**; AngularJS tính là **Angular**; ASP.NET tính là **ASP.NET Core**. Có gộp như vậy không?
- Chứng chỉ CCNA/CCNP tính là **Cisco Networking**, MCSA là **Windows Server**. Có chấp nhận không?
- HTML, CSS, Sass đang xếp loại `framework_library` nên nhận giả định 30 giờ học. SAP, Odoo, Salesforce, SharePoint xếp loại `other` nên **chưa có chi phí** và không được đưa vào kế hoạch học.
- Chưa thêm khái niệm chung (machine learning, SEO, ERP, CRM, firewall), vì khó xác định đúng/sai. Có cần thêm không?
- "MS SQL" chỉ tính Microsoft SQL Server, không tính thêm SQL (152 JD mất nhãn SQL), giống cách 0.2.0 xử lý "SQL Server".
- Make.com (công cụ tự động hoá) cố ý không tính là Make.

## Trước khi gộp vào nhánh chính

Các bảng, hình và số liệu trong `reports/`, README và báo cáo **vẫn tính trên 0.2.0**. `src/decision` còn đọc tệp
`reports/mining/jd_skills_extracted.csv` của 0.2.0. Phải chạy lại toàn bộ mining, H2, H3, decision và báo cáo trong cùng lần gộp.
Nhãn LLM được gán theo danh mục cũ, nên khi chấm 0.3.0 phải giới hạn ở 169 kỹ năng cũ; nếu không, kỹ năng mới bị tính là nhận nhầm.
