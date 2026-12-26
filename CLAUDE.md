# CLAUDE.md

@context/conventions.md

## コマンド

- テスト: `cd server && PYTHONPATH=. pytest`（外部 DB 不要なモック構成）
- 構文チェック: `python -m py_compile server/app/main.py`（変更ファイルごと）
- 依存: `nix-shell` に入れば venv 作成と pip install が自動実行される。**`pip install` を直接実行しない**（`nix-shell` 外での pip / ensurepip は禁止）
- テスト実行: `nix-shell --run "cd server && PYTHONPATH=. pytest"`

## アーキテクチャの要点

- Pico W（MicroPython）が給餌棚のリードスイッチ開閉を検知し `POST /api/events` で FastAPI サーバへ送信。
- サーバは PostgreSQL に記録し、APScheduler で 1 日 3 回（JST 11:00 / 16:00 / 21:00）LINE にまとめ通知。
- LINE Webhook で給餌履歴・体重記録・設定変更を対話的に操作。
- DB は psycopg2 の生 SQL（ORM なし）。マイグレーションは `server/migrations/` に生 SQL、手動適用。

## 保証

サーバの HTTP API（`GET /healthz`・`POST /api/events`・`POST /api/webhook/line`）と、LINE に届く通知の本文が約束することを、それを守るテストの直前に `# Guarantee: <英語の1文>` として書く。通知の本文はテストが関数を直接呼んでいても、そのまま利用者に届くので載せる。DB スキーマ・SQL・Pico W 側の実装、LINE の画面での見え方、手で確かめる操作、構文チェックは保証にしない。

- 保証を足す・変える・消すときは、先に Issue の保証節に英文と日本語訳を置き、user の承認を受ける
- コメントを直したら `python3 .claude/scripts/guarantees.py list --write` で `docs/guarantees.md` を書き出す。手で直さない
- commit の前に `python3 .claude/scripts/guarantees.py changed` を実行し、承認していない保証が出たら user に聞く

## 検証手段

- `nix-shell --run "cd server && PYTHONPATH=. pytest"`
- 変更した `.py` に `python -m py_compile`
- `pico/` 変更時は MicroPython 構文互換を目視確認（標準 Python では import 不可）
