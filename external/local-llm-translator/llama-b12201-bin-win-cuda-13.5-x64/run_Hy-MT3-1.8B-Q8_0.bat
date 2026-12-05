
@echo off
title Tencent Hy-MT3 1.8B - llama.cpp

cd /d "%~dp0"

echo.
echo ========================================
echo       Tencent Hy-MT3 1.8B
echo       llama.cpp Local AI Server
echo ========================================
echo.

llama-server.exe ^
    -m "models\Hy-MT3-1.8B-Q8_0.gguf" ^
    --host 0.0.0.0 ^
    --port 8085 ^
    -ngl 99 ^
    -c 8192 ^
    -fa on ^
    --parallel 1 ^
    --alias hymt3-1.8b ^
    --jinja ^
    --temp 0.7 ^
    --top-p 0.6 ^
    --top-k 20 ^
    --repeat-penalty 1.05 ^
    --cache-type-k q8_0 ^
    --cache-type-v q8_0 ^
    -n 2048

echo.
echo Server stopped.
pause
