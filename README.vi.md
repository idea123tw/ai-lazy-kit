<!-- 這份是 tools/design/build_readme.py 產生的，文字在 docs/readme/text/vi.json，不要直接改這裡 -->

<p align="center"><img src="docs/readme/圖/icon.webp" alt="" width="96"></p>
<h1 align="center">AI Lazy Kit</h1>
<p align="center">Vẽ hình, làm video, chép lời bản ghi âm, chuyển hình ảnh thành văn bản và đọc văn bản thành tiếng bằng chính tài khoản web của bạn. Miễn phí, không cần khóa API.</p>
<p align="center"><a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.md">繁體中文</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.en.md">English</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ja.md">日本語</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ko.md">한국어</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.es.md">Español</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.fr.md">Français</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.de.md">Deutsch</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.pt.md">Português</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.ru.md">Русский</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.it.md">Italiano</a> · <b>Tiếng Việt</b> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.th.md">ไทย</a> · <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/README.id.md">Bahasa Indonesia</a></p>
<p align="center">
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases/latest"><img src="https://img.shields.io/github/v/release/idea123tw/ai-lazy-kit?color=C4502C" alt="Version"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases"><img src="https://img.shields.io/github/downloads/idea123tw/ai-lazy-kit/total?color=1E7770" alt="Downloads"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2E9A58" alt="MIT License"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/releases/latest"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows 10 | 11"></a>
  <a href="https://github.com/idea123tw/ai-lazy-kit/stargazers"><img src="https://img.shields.io/github/stars/idea123tw/ai-lazy-kit?color=D69A00" alt="Stars"></a>
  <a href="https://ai-lazy-kit.idea123.com.tw/"><img src="https://img.shields.io/badge/website-online-6E6359" alt="Website"></a>
</p>

<p align="center"><img src="docs/readme/圖/vi/hero.webp" alt="AI Lazy Kit"></p>

## Bắt đầu với ba bước

1. **Tải** [ai-lazy-kit-windows.zip](https://github.com/idea123tw/ai-lazy-kit/releases/latest/download/ai-lazy-kit-windows.zip), nhấp chuột phải rồi chọn **Extract All**. **Không cần cài đặt**: mọi thứ cần thiết đã có bên trong. Nên đặt ở `C:\ai-lazy-kit`. Tránh các thư mục được OneDrive đồng bộ (thường là Desktop và Documents).
2. **Mở**: nhấp đúp vào **AI-Lazy-Kit** trong thư mục vừa giải nén. Nếu hiện “Windows protected your PC”, bấm **More info** → **Run anyway**.
3. **Đăng nhập**: bấm **＋ Thêm tài khoản** trong cửa sổ. Ở Chrome vừa mở ra, đăng nhập Muse (và Google nếu muốn dùng Gemini), rồi **đóng Chrome đó lại**.

Từ đó về sau, chỉ cần dùng biểu tượng **AI Lazy Kit** trên màn hình nền. Cần có Windows 10 hoặc 11 và Google Chrome.

Đã có trợ lý AI (Claude Code, OpenCode…)? Dán câu này cho nó, nó sẽ cài đặt giúp bạn:

```text
Hãy tải https://github.com/idea123tw/ai-lazy-kit/releases/latest/download/ai-lazy-kit.zip , giải nén vào C:\ai-lazy-kit, đọc AGENTS.md bên trong rồi cài đặt giúp tôi. Hãy nói chuyện bằng tiếng Việt.
```

## Làm được những gì

### Vẽ hình

Viết điều bạn muốn vẽ, chọn khung hình và số lượng. Có nhiều tài khoản thì các hình được vẽ **cùng lúc**, hình nào xong sẽ hiện ra ngay. Bạn cũng có thể đính kèm hình tham khảo.

<p align="center"><img src="docs/readme/圖/vi/draw.webp" alt="Vẽ hình" width="820"></p>

### Làm video

Viết mô tả, sau 1 đến 3 phút bạn có một video khoảng 10 giây có âm thanh.

<p align="center"><img src="docs/readme/圖/vi/video.webp" alt="Làm video" width="820"></p>

### Chép lời bản ghi âm

Cuộc họp hai tiếng xong trong vài phút, kèm theo **ai nói câu nào**. Tên sai thì bấm vào để sửa, từ nghe nhầm có thể thay một lượt trong toàn văn bản.

<p align="center"><img src="docs/readme/圖/vi/tr.webp" alt="Chép lời bản ghi âm" width="820"></p>

### Hình ảnh và PDF thành văn bản

Ảnh chụp, ảnh màn hình và PDF quét trở thành **tệp Word** và tệp văn bản. Bảng vẫn giữ nguyên các cột.

<p align="center"><img src="docs/readme/圖/vi/ocr.webp" alt="Hình ảnh và PDF thành văn bản" width="820"></p>

### Đọc văn bản thành tiếng

Dán bài viết và nhận một tệp mp3. Bài dài được chia nhỏ, nhiều tài khoản đọc cùng lúc rồi ghép lại.

<p align="center"><img src="docs/readme/圖/vi/sp.webp" alt="Đọc văn bản thành tiếng" width="820"></p>

## Hoặc chỉ cần nói

Mở trợ lý AI trong thư mục của bộ công cụ và nói điều bạn muốn bằng lời bình thường:

- Vẽ 4 hình: chú mèo cam nằm phơi nắng bên cửa sổ, ấm áp và chân thực, khổ ngang
- Làm video một chú chó Shiba chạy trên bãi biển lúc hoàng hôn
- Chép lời C:\ghi-am\hop-tuan.m4a
- Gộp các hóa đơn này thành một tệp Word
- Đọc bài này thành mp3, chậm một chút
- Mỗi tài khoản còn bao nhiêu?

## Vì sao nên dùng

- **Không cần khóa API, không cần lập trình**: chỉ cần đăng nhập tài khoản web bạn đang có.
- **Không đụng tới Chrome bạn dùng hằng ngày**: bộ công cụ dùng một Chrome riêng cho AI và không bao giờ bảo bạn chép cookie.
- **Nhiều tài khoản luân phiên**: tài khoản này hết thì chuyển sang tài khoản khác, và bạn thấy mỗi tài khoản còn bao nhiêu.
- **Tự cập nhật**: bản mới được thử trước, dùng được mới thay.
- **Dùng được từ dự án khác**: trợ lý AI ở các dự án khác cũng gọi được, và hình được xếp vào thư mục riêng của từng dự án.
- **14 ngôn ngữ**: cửa sổ theo ngôn ngữ Windows của bạn và đổi được ở góc trên bên phải. Màn hình cài đặt và phần “Chi tiết” là tiếng Trung phồn thể.

## Tìm hiểu thêm

- [Hướng dẫn sử dụng (tiếng Anh)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/guide.en.md): cài đặt từng bước, cách dùng từng tính năng, dùng từ dự án khác
- [Câu hỏi thường gặp (tiếng Anh)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/faq.en.md): thông báo lạ, lỗi đăng nhập, lỗi cài đặt
- [Có gì mới](https://github.com/idea123tw/ai-lazy-kit/blob/main/CHANGELOG.en.md): thay đổi trong từng phiên bản (tiếng Anh)
- [Cách hoạt động (tiếng Anh)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/how-it-works.en.md): từng chương trình làm gì, vì sao cần Chrome riêng, có rủi ro gì
- [Quyền riêng tư và ký mã (Code signing policy)](https://github.com/idea123tw/ai-lazy-kit/blob/main/docs/code-signing.md) (tiếng Anh): kết nối tới đâu và tệp chương trình được tạo ra thế nào

## Cùng làm cho tốt hơn

Gặp lỗi, muốn thêm tính năng hay thấy bản dịch lạ tai? Hãy [mở một issue](https://github.com/idea123tw/ai-lazy-kit/issues). Nếu thấy hữu ích, hãy tặng ⭐ và chia sẻ cho bạn bè.

## Giấy phép và lưu ý

**Đây không phải công cụ chính thức của Muse hay Google.** Bộ công cụ dùng các công cụ mã nguồn mở của cộng đồng ([muse-cli](https://github.com/nikships/muse-cli), gemini-webapi, notebooklm-py), kết nối theo cách của trang web. Nền tảng có thể coi đó là vi phạm điều khoản và hạn chế tài khoản của bạn. Hãy tự cân nhắc rủi ro và đừng dùng tài khoản quan trọng nhất.

Bộ công cụ theo [giấy phép MIT](https://github.com/idea123tw/ai-lazy-kit/blob/main/LICENSE), © 2026 創意123.
