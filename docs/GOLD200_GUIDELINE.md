# Quy tắc gán nhãn bộ gold200

Viết trước khi đọc JD đầu tiên. Người gán: **Claude Opus 5.6 (AI)**, đọc từng JD, không chạy script hay từ điển để sinh
nhãn và không xem nhãn của code cho các JD này. Đây là nhãn do AI gán, **không phải nhãn người**.

Văn bản đọc: tiêu đề + đúng đoạn mà bộ trích kỹ năng đọc (`labeling.jd_text`: nhiệm vụ + yêu cầu).

## Nghề

Chọn đúng một nhãn, theo công việc thật sự mô tả trong tin, không chỉ theo tiêu đề.

- Một trong 17 nghề của `role_catalog.v1.json`.
- `OTHER_IT`: việc CNTT nhưng không thuộc 17 nghề (quản lý dự án, làm game, IT Comtor, trưởng phòng CNTT, giảng viên lập trình...).
- `NON_IT`: không phải việc CNTT (telesales, thiết kế đồ họa in ấn, kế toán...).
- `UNCLEAR`: là lập trình viên hoặc việc CNTT nhưng tin không đủ căn cứ để chọn một nghề.

Lập trình viên không ghi rõ mảng: làm cả giao diện web và phía máy chủ thì `Fullstack`; chủ yếu phía máy chủ, API, cơ sở dữ
liệu thì `Backend`; không phân biệt được thì `UNCLEAR`. Tech lead, trưởng nhóm lập trình lấy theo mảng kỹ thuật.

Khi đối chiếu, nhãn `unknown` của code được coi là đúng nếu nhãn chuẩn là `OTHER_IT`, `NON_IT` hoặc `UNCLEAR`.

## Kỹ năng

Theo đúng quy tắc nhóm đã dùng (`llm_annotator.py`): chỉ gán khi tin yêu cầu, giao việc hoặc nêu là ưu tiên; không suy diễn
(React không kéo theo JavaScript); bỏ công nghệ chỉ dùng để giới thiệu công ty hoặc nằm ở phúc lợi.

Các quy ước gộp lấy theo `DICTIONARY_0.3.0.md`: GitHub/GitLab/Bitbucket là Git; AngularJS là Angular; ASP.NET là ASP.NET Core;
CCNA/CCNP là Cisco Networking; MCSA là Windows Server; "MS SQL" chỉ là Microsoft SQL Server.

- Dấu `?` sau tên kỹ năng: phụ thuộc cách hiểu quy ước (ví dụ "tin học văn phòng" có phải Microsoft Office không). Cặp này
  không tính vào điểm chính, chỉ dùng để kiểm tra độ nhạy.
- `other`: công nghệ, công cụ cụ thể mà tin yêu cầu nhưng từ điển 233 mục không có. Không ghi kỹ năng mềm, ngoại ngữ, bằng cấp
  hay khái niệm chung (machine learning, ERP, CRM).

## Bổ sung trong lúc gán

- Kỹ năng chỉ có ở tiêu đề vẫn được gán.
- Một số nguồn làm mất dấu `#`: "C, ASP.NET" được hiểu là C#. Khi ngữ cảnh không đủ rõ thì để ở cột chưa chắc.
- ".NET" chung gán .NET Framework; riêng ".NET Core" để cả .NET Framework và ASP.NET Core ở cột chưa chắc.
- Tin có liên quan CNTT nhưng là lắp đặt mạng, sửa máy tính, triển khai và hỗ trợ phần mềm: gán System/Network/IT Support.
