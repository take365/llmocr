# OCR Demo (gpt-4o / gpt-4o-mini)

最小構成のOCRデモ。APIキーをフロントに出さず、FastAPI経由でOpenAI Visionを呼びます。フロントは同一オリジンで提供されます。

## 機能
- 画像/JPEG・PNG、PDF（複数ページ対応）をアップロード
- プロンプトとモデルを指定してOCR（`gpt-4o`, `gpt-4o-mini`）
- JSON結果の表示・コピー・ダウンロード
- 画像・キーは保存しない

## 起動（ローカル）
```
python -m venv .venv && source .venv/bin/activate
pip install fastapi uvicorn[standard] python-multipart pydantic openai pillow pymupdf
export OPENAI_API_KEY=sk-...   # or send per-request in header X-OpenAI-Api-Key
uvicorn backend.main:app --host 0.0.0.0 --port 8080
```

アクセス: http://localhost:8080/

## 環境変数
- `OPENAI_API_KEY`: サーバ側の既定キー（空でも可）
- `ALLOWED_ORIGINS`: CORS許可オリジン（同一オリジン配信が前提なので通常は空）
- `MAX_UPLOAD_MB`: アップロード上限（デフォルト10）
- `ALLOWED_MIME`: `image/jpeg,image/png,application/pdf`
- `REQUEST_TIMEOUT_SECONDS`: OpenAI呼び出しのタイムアウト（デフォルト30秒）
- `PDF_MAX_PAGES`: PDFの最大ページ数（デフォルト10）
- `WORKERS`: Uvicornワーカー（Docker時）

## API
- `GET /settings`: 注意事項、初期プロンプト、許容MIME等
- `POST /ocr/run`: multipart（`file`必須、`model`必須、`prompt`任意）。キー優先: ヘッダ`X-OpenAI-Api-Key` > `OPENAI_API_KEY`。JSON統一形式でエラー返却。

## 注意
- ログはstdoutのみ。APIキー全文と元ファイル名は出力しません。
- CSPやCORSは同一オリジン前提のため最小限です。

## Docker
```
docker build -t ocr-demo .
docker run --rm -p 8080:8080 -e OPENAI_API_KEY=sk-... ocr-demo
```

