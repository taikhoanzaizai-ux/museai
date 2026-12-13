# QMG Muse Studio

Ứng dụng Windows quản lý dự án và gửi yêu cầu tạo ảnh, video, Skill qua cầu MCP của MG MUSE. Khởi động bằng `py -3.11 app.py`.

## Kết nối và chạy

1. Mở MG MUSE, kích hoạt và đăng nhập trong ứng dụng đó.
2. Trong QMG, mở **Cài đặt → Kiểm tra kết nối MG Muse**. Nếu cần đổi thư mục cài, chọn tệp `bin/mg-mcp-bridge.exe`.
3. Dùng các bàn tạo ảnh/video để gửi từng card hoặc cả danh sách. Chọn model, tỷ lệ và thời lượng phù hợp. Dùng **MG Muse · Skill** để gọi Skill, tra hàng đợi, sửa tác vụ và lấy MP4 theo mã.
4. Dùng **Kho tài sản @tag** để xem hoặc lưu mô tả tài sản và thêm ảnh tham chiếu. **Thư viện thành phẩm** đọc các đầu ra đã nhận và thư mục cục bộ.

QMG gửi từng card. MG MUSE quản lý quá trình xử lý. Nếu một yêu cầu hết thời gian chờ, kiểm tra hàng đợi trước khi gửi lại. Hồ sơ Edge ở màn **Tài khoản** dành cho đăng nhập web, còn phiên chạy tác vụ được quản lý trong MG MUSE.

## Xử lý tệp trên máy

FFmpeg mặc định là tệp có sẵn trong bộ MG MUSE. **Âm thanh và ghép clip** cần thêm FFprobe tương thích. Chọn FFprobe trong **Cài đặt** nếu chương trình chưa có trong PATH hoặc cùng thư mục với FFmpeg. **Upscale** dùng FFmpeg. **Voice Studio** xuất WAV bằng giọng Windows và mục **Kịch bản YouTube** lưu nội dung soạn thảo.

## Cập nhật

**Update qua GitHub** tải mã từ commit được ghi trong `update.json`, kiểm tra SHA-256, giữ bản sao và tự mở lại với các card đang soạn.
