# VocaRank

[English](README.md) | **日本語**

**VocaRank** は、ボーカロイド音楽向けの最も包括的かつ最先端のランキングプラットフォームです。ニコニコ動画と YouTube のリアルタイム再生数を追跡し、日次スナップショットを集計して、VOCALOID・SynthesizerV・UTAU・CeVIO・VoiSona をはじめとするあらゆる音声合成エンジンの楽曲を対象にした最新ランキングを提供します。充実したデータパイプライン、多言語対応、そしてコミュニティ機能を備えた VocaRank は、現在最も高機能なボーカロイドランキングサイトです。

サイト: **[vocarank.live](https://vocarank.live)**

<table>
  <tr>
    <td><img src="docs/screenshots/s1.png"/></td>
    <td><img src="docs/screenshots/s2.png"/></td>
    <td><img src="docs/screenshots/s3.png"/></td>
    <td><img src="docs/screenshots/s4.png"/></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/s5.png"/></td>
    <td><img src="docs/screenshots/s6.png"/></td>
    <td><img src="docs/screenshots/s7.png"/></td>
    <td><img src="docs/screenshots/s8.png"/></td>
  </tr>
</table>

---

## 機能

- **ランキング** — 日間・週間・月間の再生数増加ランキング、累計ランキング、ボーカル合成エンジン種別によるフィルタリング
- **トレンド** — 再生数が急上昇中の楽曲
- **楽曲・アーティストページ** — メタデータ、再生数履歴グラフ、ムード投票、コメント、PV埋め込み
- **統計** — ボーカロイドエコシステム分析、プロデューサーコラボレーションネットワーク、ボーカリストネットワークグラフ
- **プレイリスト** — ユーザー作成プレイリスト、管理者によるオフィシャルライブコレクション
- **お気に入り** — 楽曲・アーティストをプロフィールにブックマーク
- **検索** — 楽曲・アーティストの全文検索
- **プレイヤー** — 専用タブで動作するキュー式 YouTube プレイヤー
- **報告・ロードマップ** — コミュニティによるバグ報告・機能リクエストとアップボート
- **ユーザープロフィール** — Google OAuth サインイン、アバターアップロード、SNS リンク、エディター権限
- **多言語対応** — English、繁體中文、日本語、العربية、Español

---

## 技術スタック

[![Tech Stack](https://skillicons.dev/icons?i=nextjs,react,ts,tailwind,fastapi,py,postgres)](https://skillicons.dev)

| レイヤー | 技術 |
|---|---|
| フロントエンド | Next.js 16、React 19、TypeScript、Tailwind CSS、next-intl |
| バックエンド | FastAPI (Python)、Uvicorn |
| データベース | PostgreSQL 16 |
| 認証 | Google OAuth (NextAuth) + FastAPI JWT（7日間トークン） |
| チャート | Recharts、D3-force、react-player |
| データパイプライン | Python + psycopg2、VocaDB データダンプ + 負荷に配慮した API クライアント、YouTube Data API v3。定期ジョブは worker サービスで実行 |

---

## リポジトリ構成

```
VocaRank/
├── api/                  # FastAPI バックエンド
│   ├── main.py           # アプリエントリーポイント・ルーター登録
│   ├── models.py         # SQLAlchemy ORM モデル
│   ├── routers/          # songs, artists, rankings, auth, favorites,
│   │                     #   votes, statistics, playlists, official_lives, about
│   ├── cache.py          # インメモリ TTLCache（有効期限 1 時間）
│   └── images.py         # 画像アップロードの検証・保存
├── vocarank/             # 共通 Python パッケージ（API とジョブで共用）
│   ├── config.py         # 全設定（環境変数 / .env から読み込み）
│   ├── worker.py         # 定期ジョブサービス（cron の代わり）。スケジュールは jobs/schedule.py
│   ├── db.py, log.py     # ジョブ用 DB 接続、キャッシュテーブル書き込み、ログ出力
│   ├── synth.py          # 音声合成エンジンのアーティスト種別
│   ├── rankings.py       # ランキングクエリ（API とキャッシュジョブで共用）
│   ├── song_rows.py      # 楽曲リストの行データ（アーティスト、サムネイル）
│   ├── vocaloid_stats.py # 統計クエリ（API と統計ジョブで共用）
│   └── sources/vocadb/   # 負荷に配慮した VocaDB API クライアント、差分同期、レコードインポーター
├── scripts/              # データパイプライン（リポジトリルートから Python モジュールとして実行）
│   ├── import_dump.py    # VocaDB データダンプのインポート（メタデータ一括取り込み）
│   ├── fetch_views.py    # YouTube + ニコニコ再生数取得・日次スナップショット作成
│   ├── calculate_rankings_cache.py        # ranking_cache テーブルの事前計算
│   ├── calculate_vocaloid_stats_cache.py  # statistic_cache テーブルの事前計算
│   └── calculate_network_graph.py         # プロデューサー・ボーカリスト協力グラフ生成
├── website/              # Next.js フロントエンド
│   ├── src/app/[locale]/ # ページ: ranking, search, song, artist, player,
│   │                     #         favorites, playlist, profile, statistic,
│   │                     #         trending, about, login
│   ├── src/lib/api.ts    # FastAPI 呼び出しはすべてここを経由
│   ├── src/i18n/         # next-intl ルーティング・リクエストヘルパー
│   └── messages/         # 翻訳ファイル (en, zh-TW, ja, ar, es)
├── docs/                 # 詳細ガイド
│   ├── deployment.md     # 本番環境構築 (Ubuntu, systemd, NGINX, worker)
│   ├── database.md       # スキーマ、サイズ見積もり、チューニング、バックアップ
│   └── admin.md          # 管理者・エディター権限、オフィシャルライブ
├── migrations/           # Alembic データベースマイグレーション
├── deploy/               # systemd ユニット (api, web, worker)
├── run_vocarank.sh       # 手動コマンド（ジョブの即時実行、1 曲の再生数取得、ダンプインポート）
├── database_backup.sh    # PostgreSQL ダンプ・ローテーションスクリプト
└── .env.example          # 環境変数テンプレート
```

---

## ローカル開発

### 前提条件

- Python 3.11+、Node.js 20+、PostgreSQL 16
- リポジトリルートに `.env` ファイル（`.env.example` からコピー）

### セットアップ

```bash
git clone <repo-url> VocaRank
cd VocaRank
cp .env.example .env
# 各値を入力（後述の環境変数設定を参照）

# Python 依存パッケージ
pip3 install -r requirements.txt

# フロントエンド依存パッケージ
cd website && npm install && ln -sf ../.env .env.local && cd ..
```

### サービス起動

```bash
# ターミナル 1 — FastAPI (http://localhost:8000/docs)
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# ターミナル 2 — Next.js (http://localhost:3000)
cd website && npm run dev
```

両サービスの停止・再起動: `fuser -k 3000/tcp; fuser -k 8000/tcp`

---

## 環境変数

| 変数名 | 説明 |
|---|---|
| `DATABASE_URL` | `postgresql://vocarank:<password>@localhost/vocarank` |
| `AUTH_GOOGLE_ID` | Google OAuth クライアント ID |
| `AUTH_GOOGLE_SECRET` | Google OAuth クライアントシークレット |
| `AUTH_SECRET` | 32文字のランダム文字列 — `openssl rand -base64 32`（NextAuth 用） |
| `JWT_SECRET` | 32文字のランダム文字列 — `openssl rand -base64 32`（FastAPI JWT 用） |
| `NEXTAUTH_URL` | サイトのベース URL（例: `https://vocarank.live`） |
| `YOUTUBE_KEYS_GENERAL` | カンマ区切りの YouTube Data API v3 キー（全楽曲更新用） |
| `YOUTUBE_KEYS_POPULAR` | カンマ区切りの YouTube API キー（人気楽曲の頻繁な更新用） |

Google OAuth の設定: 認証済み JavaScript オリジンにドメインを、リダイレクト URI に `<ドメイン>/api/auth/callback/google` を設定してください。

---

## データパイプライン

定期ジョブは **worker**（systemd サービス `vocarank-worker`、`python3 -m vocarank.worker`）で実行され、
スケジュールは `vocarank/jobs/schedule.py` にあります。各実行はロックを取得し（重複実行なし）、タイムアウトが設定され、
`job_runs` テーブルに記録されます。出力は `journalctl -u vocarank-worker` で確認できます。

```bash
python3 -m vocarank.worker --list            # スケジュールと各ジョブの最終実行
./run_vocarank.sh views all                  # ジョブを即時実行（worker と同じロック）: views all|popular、
./run_vocarank.sh rankings                   #   rankings、vocaloid-stats、artist-stats
./run_vocarank.sh views-song <id>            # 特定楽曲の再生数取得
./run_vocarank.sh import-dump --download --only-if-new   # VocaDB データダンプのインポート
```

楽曲・アーティストのメタデータは VocaDB のデータダンプから取り込み、ダンプ間の変更は
`vocarank/sources/vocadb` 経由でのみ VocaDB API から取得します（毎秒最大 1 リクエスト、403/429 で停止）。

---

## 関連ドキュメント

- [デプロイガイド](docs/deployment.md) — Ubuntu 環境構築、systemd サービス (api, web, worker)、NGINX、SSL
- [データベース](docs/database.md) — スキーマ、サイズ・成長見積もり、PostgreSQL チューニング、バックアップ
- [管理者・エディターガイド](docs/admin.md) — 権限付与、オフィシャルライブ、アナウンス管理
- [VocaDB](https://vocadb.net) — 楽曲・アーティストのメタデータはコミュニティ運営のボーカロイド音楽データベース VocaDB から提供されています

---

## お問い合わせ

開発、研究・データ利用に関するお問い合わせは以下までご連絡ください:

**vocaloid.rankings@gmail.com**
