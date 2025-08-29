# OpenAI-APIを使用したOCRデモサイト（マルチモーダル）

OpenAIのマルチモーダル（画像入力）機能を使ったOCRデモ。APIキーはフロントに出さず、FastAPIのプロキシ経由でOpenAIを呼びます。フロントは同一オリジンで提供、PDFの複数ページにも対応します。

## システム概要
- アーキテクチャ: Browser(Front, 静的HTML/JS) → FastAPI(Backend, プロキシ) → OpenAI API
- セキュリティ: 同一オリジン前提のCORS、CSPヘッダ、APIキーは保存せず。画像は前処理時にEXIF除去、処理後は破棄。
- マルチモーダル: 画像（JPEG/PNG）/PDF（複数ページ）を入力。サーバ側で画像化し、Visionモデルに渡します。
- UI: 左に設定/結果、右にアップロード/プレビュー（画像はピクセルサイズ表示）。結果は表形式＋JSONダウンロード、トークン使用量から概算料金（JPY換算）を表示。

## 対応モデルと参考価格（$/100万トークン, Input/Output）
- gpt-5 (1.25 / 10.00)
- gpt-5-mini (0.25 / 2.00)
- gpt-5-nano (0.05 / 0.40)
- gpt-4.1 (2.00 / 8.00)
- gpt-4.1-mini (0.40 / 1.60)
- gpt-4.1-nano (0.10 / 0.40)
- gpt-4o (2.50 / 10.00)
- gpt-4o-mini (0.15 / 0.60)

注: 価格は参考（/settingsに同梱、UIに表示）。最新は公式のPricingを参照してください。
https://platform.openai.com/docs/pricing

## 使い方（ローカル）
### 1) Windows一括起動
- `start.bat` を実行
- ブラウザで http://localhost:8080/

### 2) 手動起動（任意）
```
python -m venv .venv && . .venv/Scripts/activate  # Windows PowerShellなら .venv\Scripts\Activate.ps1
pip install fastapi uvicorn[standard] python-multipart pydantic openai pillow pymupdf python-dotenv
set OPENAI_API_KEY=sk-...  # or send per-request in header X-OpenAI-Api-Key
uvicorn backend.main:app --host 0.0.0.0 --port 8080
```

## Docker
```
docker build -t ocr-demo .
docker run --rm -p 8080:8080 -e OPENAI_API_KEY=sk-... ocr-demo
# または .env を使う場合
docker run --rm -p 8080:8080 --env-file .env ocr-demo
```

## 環境変数（.env）
`.env.example` に詳細なコメント付きで一覧を用意しています。主なもの:
- OPENAI_API_KEY: 既定のAPIキー（WebはUIからキー入力も可）
- REQUEST_TIMEOUT_SECONDS: OpenAI呼び出しの総タイムアウト。gpt-5系は大きめ推奨（例: 300）
- PDF_MAX_PAGES: PDFの最大ページ数（サーバ/バッチ共通）
- BATCH_MODEL / BATCH_PROMPT_FILE / BATCH_OUTPUT_MODE: バッチ処理用設定

## バッチ処理（ローカル即時実行）
- 実行: `run_ocr_batch_now.bat`
- 挙動:
  - `input/` の `jpg/jpeg/png/pdf` を走査
  - OCR → `output/<元ファイル名>.json` を出力（整形）
  - 正常処理した元ファイルを `archive/` に移動
- 出力モード（.env の `BATCH_OUTPUT_MODE`）:
  - `data`（既定）: `{"model","result","usage"}` の詳細JSON
  - `result`: 結果のみ。`result.raw` が ```json フェンス付きなら可能な限りパースして保存

## API
- `GET /settings`
  - フロントに表示する注意事項/初期プロンプト/許容MIME/モデル一覧と価格/JPY換算レートを返却
- `POST /ocr/run`
  - multipart: `file`(必須), `model`(必須), `prompt`(任意)
  - ヘッダ `X-OpenAI-Api-Key`（任意）> 環境変数 OPENAI_API_KEY
  - 200例: `{"requestId","model","elapsed_ms","result","usage"}`
  - 主なエラー: 400/401/413/415/429/502/504（JSON形式で`requestId`/`error`を返却）

## モジュール構成
- `backend/`
  - `main.py`: FastAPIエントリ。CORS/CSP、`/settings` と `/ocr/run`、静的配信（同一オリジン）
  - `deps/files.py`: 入力検証（MIME/サイズ）、画像前処理（EXIF除去・リサイズ）、PDF→画像化
  - `services/openai_service.py`: OpenAI SDK呼び出し。gpt-5系はtemperature未指定、httpx Timeoutを明示
  - `data/notice.txt`, `data/default_prompt.txt`: 注意事項と既定プロンプト
- `frontend/`
  - `index.html`, `style.css`, `app.js`: 最小UI。モデル選択（価格ラベル付き）、画像プレビュー（ピクセル数表示）、表形式サマリ、JSONダウンロード、設定折りたたみ、料金概算表示
- `scripts/ocr_batch.py`: バッチ本体（共通サービスを利用）。`run_ocr_batch_now.bat`から起動
- `Dockerfile`: 8080でFastAPIを起動
- `.env.example`: 主要設定のテンプレート（詳細コメント付き）

## セキュリティ/プライバシー要点
- 同一オリジン前提のCORS。HTTPS環境での利用を推奨
- CSP, Referrer-Policy, X-Content-Type-Options, Permissions-Policy を送出
- 画像/キーは保存しない。ログにAPIキー全文や元ファイル名を出力しない
- 画像前処理時にEXIF除去。サイズ上限/許容MIMEで入力を制限

## 補足
- gpt-5系は仕様差によりtemperatureを付けずに呼びます
- 応答時間が長い場合は `.env` の `REQUEST_TIMEOUT_SECONDS` を十分に大きく設定してください
- UIの料金表示は参考（/settingsのレートを使用、JPY換算は既定150円/USD）
