# OCR Translator

Ứng dụng dịch văn bản trên màn hình, hộp thoại và truyện tranh bằng cách phát hiện vùng chữ, OCR, dịch, xóa chữ gốc và vẽ bản dịch.

## Tính năng

- **Translate Screen:** Dịch toàn màn hình hoặc vùng được chọn.
- **Translate Box Chat:** Dịch nội dung trong một vùng chat.
- **Translate Comic:** Dịch và thay chữ trong ảnh truyện tranh.

## Yêu cầu

- Windows 10/11 64-bit.
- NVIDIA GPU và driver hỗ trợ CUDA cho cấu hình TurboOCR/local LLM mặc định.
- Khuyến nghị: RTX 3060 12 GB VRAM và RAM 16 GB trở lên.

Người dùng chạy bản đã build không cần cài Python hoặc uv. Developer cần Python 3.12 và [uv](https://docs.astral.sh/uv/).

## Cài đặt dịch vụ

Ứng dụng cần các dịch vụ OCR và dịch đang chạy. Cấu hình mặc định trong `config\config.toml` dùng TurboOCR tại `http://127.0.0.1:9080`, local LLM tại `http://localhost:8085/v1/chat/completions`, và OpenCV để xóa chữ.

### TurboOCR

Cài Docker Desktop, bật WSL 2 và GPU support. Từ thư mục dự án, chạy:

```powershell
Set-Location external\turbo-ocr
docker compose up -d
docker compose ps
```

Chờ container tải model và chuyển sang trạng thái healthy. TurboOCR mặc định dùng cổng `9080`.

### Local LLM

Thư mục `external\local-llm-translator\llama-b12201-bin-win-cuda-13.5-x64` cần có `llama-server.exe`, các DLL đi kèm và model `models\Hy-MT3-1.8B-Q8_0.gguf`.

Tải bản llama.cpp Windows CUDA phù hợp từ [GitHub Releases](https://github.com/ggml-org/llama.cpp/releases), chép executable cùng DLL vào thư mục trên, rồi đặt model GGUF vào thư mục `models`. Các file thực thi và model không được tải kèm repository.

Chạy `run_Hy-MT3-1.8B-Q8_0.bat`; server mặc định dùng cổng `8085`.

## Chạy bản đã build (người dùng)

1. Đảm bảo TurboOCR và local LLM đã khởi động.
2. Kiểm tra cấu hình tại `config\config.toml` cạnh file EXE (ví dụ: `dist\config\config.toml`).
3. Chạy `OCRTranslator.exe`.

## Chạy từ source (developer)

Cài Git, Python 3.12 và uv, sau đó chạy từ thư mục dự án:

```powershell
uv sync
Copy-Item config\config.example.toml config\config.toml
setup\run.bat
```

Chỉnh `config\config.toml` nếu cần thay model, ngôn ngữ hoặc địa chỉ dịch vụ.

Để tạo bản build:

```powershell
setup\build.bat
```

Bản build chỉ hỗ trợ TurboOCR qua API. File EXE nằm tại
`dist\OCRTranslator\OCRTranslator.exe`, với cấu hình tại
`dist\OCRTranslator\config\config.toml`. Phân phối toàn bộ thư mục `dist\OCRTranslator`.
