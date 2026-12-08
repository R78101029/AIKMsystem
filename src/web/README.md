# `src/web` — 輕量伺服器端渲染介面層

## 職責
- 依據 [AIKM-ARC-002](../../docs/02-architecture/architecture-v2-disease-cert.md) 提供繁體中文伺服器端渲染頁面（Jinja2），供團隊檢視 39 條 CKD 示範框架與進行雙模式文件上傳解析、個資遮蔽預覽及 SSOT 檢查。

## 對外公開介面
- `routes.create_web_router(domain_pack, repository)`：建立前端頁面 `APIRouter`。

## 依賴模組
- `src/core`（僅讀取型別與顯示資訊）

## 對應需求
- `CERT-01`、`ING-01`、`ING-02`、`ING-04`
