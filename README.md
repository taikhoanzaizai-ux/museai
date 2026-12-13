# QMG Muse Studio

Ứng dụng Windows để xếp card sản xuất và gửi tác vụ qua MCP. Chạy bằng Python 3.11 và Tkinter với lệnh `py -3.11 app.py`.

## Không gian sản xuất

**Tổng quan** đọc số card, tệp và hồ sơ từ dữ liệu QMG. **Kho tài sản @tag** mở danh sách MG Muse, lưu mô tả gói tài sản và thêm ảnh dự án. **Thư viện thành phẩm** đọc tệp từ card và thư mục đã chọn. **Âm thanh và ghép clip** sắp thứ tự và ghép clip cục bộ bằng FFmpeg và FFprobe, với tùy chọn chuẩn hóa −14 LUFS. Chọn tỷ lệ 9:16, 1:1 hoặc 16:9 ở bàn sản xuất trước khi ghép.

## Sản xuất

- **Văn bản → Video, Ảnh → Video, Video đồng nhất và Ảnh theo kịch bản** có bảng card riêng. Có thể nhập nhiều prompt qua TXT UTF-8, mỗi cảnh cách nhau bằng dòng `---`, nhân đôi, đổi thứ tự và gửi từng card hoặc cả màn.
- **Ảnh → Video** nhập được một thư mục ảnh. Kho ảnh tham chiếu dùng chung trong dự án; một card nhất quán hoặc ảnh theo kịch bản nhận tối đa 10 ảnh.
- **Workflow** xếp card thuộc nhiều chế độ và gửi theo thứ tự. Đây là hàng đợi tuần tự; chưa truyền tự động đầu ra giữa các bước.
- **Kịch bản YouTube** có hai card ban đầu cho hai yêu cầu. Tạo nội dung yêu cầu MCP tương ứng. **Voice Studio** hỗ trợ gửi qua MCP hoặc xuất WAV bằng giọng nói tương thích được cài trong Windows.
- **Upscale** dùng FFmpeg để đổi kích thước video theo khung hình gốc, với các mức 1080p, 2K và 4K. Chọn riêng thư mục nguồn và thư mục lưu.
- **Tài khoản** đọc được danh sách nếu máy chủ công bố công cụ tương thích. Proxy vận hành trong Muse. Nhật ký QMG có thể xuất TXT.

## MG Muse · Skill

QMG tự nhận cầu MCP từ bộ MG MUSE tại đường dẫn trên ổ D nếu bộ này có sẵn. Mở MG MUSE và hoàn tất kích hoạt, đăng nhập tại ứng dụng đó trước khi dùng. Mục **MG Muse · Skill** cho phép kiểm tra kết nối, xem danh sách Skill và hàng đợi, gửi chủ đề theo mã Skill, và xuất MP4 theo mã tác vụ hoặc mã dự án. Khi tùy chọn **Dùng MG Muse cho các card video và ảnh** bật, các card tạo ảnh và video dùng cầu MG MUSE. Hãy kiểm tra hàng đợi trước khi gửi lại nếu một lệnh hết thời gian chờ.

Màn **MG Muse · Skill** có ba thẻ **Cấu hình tạo**, **Sản xuất theo Skill**, và **Hàng đợi và MP4**. Các màn card hiển thị nguồn tạo và thanh chọn nhanh khi bật cầu MG Muse. Trong **Cấu hình tạo**, chọn model, thời lượng clip (5/10/15/20/30 giây), độ phân giải, và ngôn ngữ thoại nếu cần. Phần tạo ảnh có model và độ phân giải riêng. Dùng **Kho @tag** để kiểm tra tài sản, sau đó giữ nguyên @tag trong prompt hoặc đính kèm ảnh tham chiếu vào card. Dùng **Trạng thái hàng đợi** để lấy mã tác vụ. Nhập mã và prompt mới để gửi lại đúng tác vụ, hoặc chọn **Lấy MP4** khi hoàn tất.

Bản giải nén có thể lưu hồ sơ Edge trong thư mục `MuseAccounts` cạnh `app.py`. QMG sẽ dùng thư mục này khi nó đã tồn tại.

## Quản lý hồ sơ Muse

Màn **Tài khoản** có tìm theo nickname, lọc và gán nhóm, mở Edge, mở thư mục hồ sơ và kiểm tra phiên. Kiểm tra phiên mở đúng hồ sơ bằng Playwright và chỉ đánh dấu đăng nhập khi thấy ô chat trên Muse.ai. Đóng cửa sổ của đúng hồ sơ đó trước khi kiểm tra nếu Edge đang giữ phiên. Trạng thái hiển thị là kết quả lần kiểm tra trong phiên QMG hiện tại.

## Tạo video qua Muse.ai

Vào **Tài khoản** để tạo hồ sơ Edge và đăng nhập trên Muse.ai. Trong **Văn bản → Video**, chọn **Tạo** hoặc **Chạy tất cả**, rồi chọn thư mục đích. QMG cài Playwright khi cần, gửi từng card vào chat phụ riêng và theo dõi tối đa 3 card trong một nhóm. QMG lưu tệp khi Muse trả video hoặc liên kết MP4 nhận diện được trong chat. Nếu không thấy MP4 trong thời hạn theo dõi, dùng URL chat trong **Kết quả** để kiểm tra. Nếu hồ sơ Edge đang mở, đóng cửa sổ của hồ sơ đó để QMG có thể mở lại bằng Playwright.

## Kết nối Muse cho các màn còn lại

Trong **Tài khoản**, dùng **Tạo hồ sơ Muse** để đặt nickname rồi chọn **Mở đăng nhập Muse**. Thao tác mở trang Muse bằng Microsoft Edge với thư mục hồ sơ riêng. Đăng nhập hoặc đăng ký bằng các lựa chọn Muse cung cấp. QMG lưu nickname và mã hồ sơ trên máy, còn Edge quản lý phiên đăng nhập. Hồ sơ Edge của QMG và tài khoản chạy qua NHD MuseAI MCP dùng hai kho riêng.

1. Mở **Cài đặt**, chọn EXE NHD MuseAI hoặc tệp JSON cấu hình MCP stdio. Với EXE, ứng dụng dùng tham số `--mcp`.
2. Bấm **Đọc công cụ MCP** rồi ánh xạ công cụ và trường tham số thực của từng chế độ. Chỉ các trường đã ánh xạ mới được gửi. Ảnh tham chiếu được gửi dưới dạng đường dẫn tệp cho công cụ có schema phù hợp.
3. Dùng hộp **Kết quả** để đọc phản hồi hoặc lưu JSON. Khi MCP trả đường dẫn tệp ảnh, audio hoặc video cục bộ đã tồn tại, hộp kết quả cho phép lưu media sang thư mục khác. Phản hồi chỉ chứa mã tác vụ không được tính là có tệp đầu ra.

Ứng dụng hỗ trợ mở dự án QMG cũ chỉ chứa prompt. Dự án hiện tại lưu các card, ảnh tham chiếu và tùy chọn. Hiện chưa hỗ trợ nhập định dạng dự án NHD, tải hoặc ghép thành phẩm tự động, clone giọng, quản lý phiên tài khoản hoặc điều phối proxy. Ánh xạ MCP được giữ trong phiên đang chạy.

## Update qua GitHub

Bấm **Update qua GitHub** ở thanh bên. Nếu đồng ý cài, ứng dụng tải đúng `app.py` từ commit trong `update.json`, kiểm tra SHA-256 và cú pháp Python, giữ `app.py.bak` rồi thay mã nguồn. Ứng dụng lưu các card đang soạn và tự mở lại sau khi cập nhật.

Khi phát hành, tăng `VERSION` và đưa `app.py` lên nhánh `main`. Sau đó cập nhật `update.json` với `version`, `commit` và `sha256` của đúng tệp tại commit đó.
