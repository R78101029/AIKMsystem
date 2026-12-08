# AIKMsystem 疾病認證雙向知識圖譜與自評表編譯引擎（純離線／院內地端生產映像）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AIKM_STORAGE_DIR=/var/lib/aikm/blobs

# 安裝無頭 LibreOffice 與繁體中文字體，確保 .docx/.pptx 轉高保真 A4 PDF 專卷與頁數閘門正常運作
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    libreoffice-impress \
    libreoffice-calc \
    fonts-noto-cjk \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先安裝 Python 套件依賴
COPY pyproject.toml README.md ./
COPY src ./src
COPY domain_packs ./domain_packs
COPY db ./db

RUN pip install --no-cache-dir .

# 建立非 root 執行帳號與內容尋址 Blob 儲存區
RUN useradd --create-home --shell /bin/bash aikm \
    && mkdir -p /var/lib/aikm/blobs \
    && chown -R aikm:aikm /app /var/lib/aikm

USER aikm

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
