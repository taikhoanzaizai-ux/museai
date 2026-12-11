# QMG Muse Studio

Bản đầu cho Windows, chạy bằng Python 3.11 và Tkinter có sẵn trong bộ cài Python. Mở thư mục đã giải nén rồi chạy `py -3.11 app.py`.

1. Trong NHD MuseAI, mở **Cài đặt → Kết nối Claude (MCP)** và lấy cấu hình Claude Desktop. Lưu cấu hình vào tệp JSON riêng. Nếu app đã được cấu hình trong Claude Desktop, có thể chọn tệp cấu hình hiện có.
2. Chọn tệp JSON trong QMG Muse Studio rồi bấm **Đọc công cụ MCP**. Kiểm tra lệnh trong JSON trước khi xác nhận khởi động.
3. Chọn công cụ tạo nội dung và trường chứa prompt theo schema hiển thị trong khung phản hồi. Điền các tham số bắt buộc còn lại vào ô **Tham số JSON**.
4. Nhập prompt hoặc mở tệp TXT UTF-8. Dùng một dòng `---` để tách các cảnh. Bấm **Gửi hàng đợi sang Muse** để gửi lần lượt. Ứng dụng ghi từng phản hồi MCP và dừng hàng đợi nếu máy chủ báo lỗi.
5. Dùng **Lưu dự án** để lưu danh sách prompt thành JSON và mở lại sau. Tệp dự án QMG không chứa thông tin đăng nhập.

Bản này dùng máy chủ MCP stdio từ cấu hình do NHD MuseAI cung cấp. Phản hồi MCP có thể là mã tác vụ, URL hoặc nội dung khác tùy công cụ. Bản này chưa theo dõi tác vụ sau khi gửi, tự tải video, điều hành tài khoản, hay nhập dự án JSON của NHD MuseAI.

## Cập nhật qua GitHub

Bấm **Update** để kiểm tra phiên bản. Nếu đồng ý cài, ứng dụng tải `app.py` từ commit được chỉ định trong `update.json`, kiểm tra SHA-256 và cú pháp Python, rồi thay tệp bằng thao tác nguyên tử. Tệp trước đó được giữ ở `app.py.bak`. Lưu dự án và mở lại ứng dụng để dùng bản mới. Dùng bản giải nén trong thư mục người dùng có quyền ghi.

Khi phát hành, tăng `VERSION` trong `app.py` và đưa tệp đó lên nhánh `main` trước. Sau đó cập nhật `update.json` với ba trường `version`, `commit` (SHA của commit có tệp mới) và `sha256` (SHA-256 của đúng tệp `app.py` ở commit đó). Máy khách chỉ cài phiên bản cao hơn phiên bản đang chạy.

## Phạm vi đối chiếu

NHD MuseAI v2.0.1 có các màn tạo video từ văn bản, từ ảnh, video đồng nhất, ảnh theo kịch bản và Workflow. Hướng dẫn đi kèm mô tả lưu dự án riêng, hồ sơ trình duyệt, cơ sở dữ liệu cục bộ và tích hợp MCP. Cấu hình có tùy chọn số luồng, phân phối tài khoản, thử lại, tự tải và tự ghép. QMG ưu tiên gửi batch qua công cụ MCP được công bố. Các tính năng yêu cầu phiên đăng nhập hoặc dịch vụ Muse thật cần được kiểm chứng trước khi coi là thay thế được bản gốc.
