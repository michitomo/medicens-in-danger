# 薬品名 → 赤字薬品 / 原薬原産国 検索サイト 設計書

> 「薬品名を入力すると、それが赤字薬品（不採算品再算定対象品目）かどうか、また原薬の原産国がわかる」サイトの設計。

---

## 1. 背景と問題意識

新生児に処方される K2 シロップ（ケイツーシロップ／メナテトレノン）が「製薬利権だ」と話題になり、その後「いやむしろ大赤字の薬だ」と訂正される流れが SNS で起きた。

実際、厚労省は薬価改定時に「**不採算品再算定対象品目リスト**」を公開しており、各社からの要望をもとに「採算が取れない薬」の薬価を引き上げている。ただし令和6年度（2024）特例の対象は「基礎的医薬品 / 安定確保医薬品カテゴリA・B / 厚労大臣の増産要請品」に限定され、リスト掲載されない医薬品メーカーは個別の要望書で対応するしかない状況がある。

また、原薬の海外依存（特に中国・インド）は経済安全保障上の論点で、抗菌薬は経済安保推進法の「特定重要物資」に指定された。

**本サイトの提供価値**：手元の薬の「経済的・地政学的な薄氷ぶり」を一目で可視化する。

---

## 2. 提供する情報（出力スキーマ）

ユーザが薬剤名（商品名 / 一般名 / YJ コード）を入力すると、以下を表示する。

| カテゴリ | 項目 | 情報源 |
|---|---|---|
| **基本情報** | 商品名（販売名）、カナ名 | 薬価基準収載品目リスト |
|  | 一般名 | 一般名処方マスタ |
|  | 規格、剤形（内服/注射/外用） | 薬価基準収載品目リスト |
|  | 製造販売業者 | 薬価基準収載品目リスト |
|  | YJ コード、薬価、収載日 | 薬価基準収載品目リスト |
| **赤字フラグ** | 不採算品再算定 対象（R6 / R7） | 厚労省 別添 PDF/Excel |
|  | 基礎的医薬品 該当 | 厚労省 別添 PDF/Excel |
|  | 最低薬価品目 該当 | 厚労省 別添 PDF |
| **安定確保フラグ** | 安定確保医薬品 カテゴリ A / B / C | 安定確保医薬品リスト（R3.10.1版） |
|  | 経済安保 特定重要物資（抗菌薬等） | 内閣府／厚労省 認定公表 |
| **原薬原産国** | 最終精製工程国（複数可） | JGA 28社の自主公開ページ |
|  | 開示メーカー名と一次ソース URL | JGA リンク集 |
|  | カバレッジステータス（公開／未公開／先発品） | サイト独自 |
| **出典** | 各データ項目の一次ソース URL | — |

### 「データなし」の明示
- 先発品・新薬は原薬国がほぼ取れない。「**先発品のため未公開（原則開示義務なし）**」とラベル表示する。
- 後発品で JGA 非会員社の場合は「**メーカー自主公開なし**」と区別する。
- これが日本市場の構造的な開示状況であること自体を価値として可視化する。

---

## 3. データソース（全てオープンデータ）

### 3.1 マスタ／突合に使うもの

| # | データ | 形式 | URL | ライセンス |
|---|---|---|---|---|
| M1 | **薬価基準収載品目リスト**（YJ・薬価・販売名・規格・会社） | Excel（月次） | https://www.mhlw.go.jp/topics/2025/04/tp20250401-01.html | 政府標準利用規約 2.0（≈CC-BY 4.0） |
| M2 | **一般名処方マスタ**（商品名⇔一般名⇔YJ） | xlsx | https://www.mhlw.go.jp/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/dl/ippanmeishohoumaster_260401.xlsx | 政府標準利用規約 2.0 |
| M3 | 支払基金 医薬品マスター（補助） | CSV（ZIP） | https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/r06/kihonmasta_04.html | 公衆送信可（出典明示） |
| M4 | HOT コードマスター（参考、再配布制限あり） | テキスト | https://www2.medis.or.jp/master/hcode/ | 利用申請要・再配布制限 → **内部利用のみ** |

### 3.2 フラグデータ

| # | データ | 形式 | URL |
|---|---|---|---|
| F1 | 不採算品再算定 R6 別添5 | PDF（699成分 1,943品目） | https://www.mhlw.go.jp/content/12404000/001218699.pdf |
| F2 | 不採算品再算定 R7 別添2 | Excel + PDF（182成分 443品目） | https://www.mhlw.go.jp/content/12404000/001429317.xlsx |
| F3 | 基礎的医薬品 R7 別添1 | Excel + PDF | https://www.mhlw.go.jp/content/12404000/001429314.xlsx |
| F4 | 最低薬価品目 R7 別添7 | PDF | https://www.mhlw.go.jp/content/12404000/001432382.pdf |
| F5 | 安定確保医薬品（R3.10.1 確定版、506成分 A21/B29/C456） | PDF | https://www.mhlw.go.jp/content/10807000/000785498.pdf |
| F6 | 経済安保 特定重要物資（抗菌薬）認定企業・成分 | HTML / PDF | https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/keizaianpo_koukinseizai.html |

### 3.3 原薬原産国（最大の難所）

「医薬品名 → 原薬国」を一括で引ける**公的オープンデータは存在しない**。最も実用的なのは:

| # | データ | URL | カバレッジ |
|---|---|---|---|
| O1 | **JGA「原薬製造国情報の自主的な公開」リンク集**（28社） | https://www.jga.gr.jp/medical/information.html | 後発品の **推定50〜70%** |
| O2 | 沢井製薬、東和、日医工等の個社 PDF/Excel（O1 経由でリンク） | 各社サイト | 各社の全製品 |
| O3 | PMDA 法人文書開示請求（製造販売承認書） | https://www.pmda.go.jp/about-pmda/disclosures/0001.html | 1件300円・30日・営業秘密黒塗りリスク → **本サイトでは使わない** |

### 3.4 集計・参考（フラグ強化用）

- 厚労省 サプライチェーン強靱化資料（中国・インド依存率） https://www.mhlw.go.jp/content/10807000/001074101.pdf
- 日本薬業貿易協会 輸入原薬集計 https://www.mhlw.go.jp/content/10807000/001174281.pdf
- 厚労省 医療用医薬品供給状況報告（限定出荷／供給停止、月次 Excel） https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html

---

## 4. データパイプライン

```
┌────────────────────────────────────────────────────┐
│ 1) Source Fetch  (Python, monthly cron)            │
│   - mhlw 各 PDF/Excel/HTML を URL リストから取得     │
│   - JGA 28社のリンク先を巡回しスクレイプ              │
│   - 取得 raw を data/raw/<source>/<yyyymm>/ に保存   │
└────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────┐
│ 2) Parse & Normalize  (Python)                     │
│   - Excel: openpyxl / pandas                       │
│   - PDF: pdftotext -layout → 正規表現で表抽出       │
│   - JGA 各社 PDF: 個社別パーサ（フォーマット差吸収）  │
│   - 共通スキーマ（DBスキーマ §5）に変換              │
└────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────┐
│ 3) Join & Enrich  (Python)                         │
│   - 薬価基準リスト（YJ）を主キーに                  │
│   - 不採算品リストは「品名+規格+会社名」でファジー一致 │
│   - 安定確保医薬品は「一般名」で一致（要正規化）     │
│   - 一致失敗ログを残し人手レビュー                  │
└────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────┐
│ 4) Build  (SQLite + Search Index)                  │
│   - SQLite (FTS5) で全文検索                       │
│   - 静的 JSON dump も並行生成（Cloudflare KV/R2）   │
└────────────────────────────────────────────────────┘
                       │
                       ▼
┌────────────────────────────────────────────────────┐
│ 5) Web App                                         │
│   - フロント: SSG + クライアント検索                │
│   - API: 検索エンドポイント or 完全静的             │
└────────────────────────────────────────────────────┘
```

### 突合の難しさ（要注意）
- **不採算品リストに YJ がない** → 「品名 + 規格単位 + 会社名」でジョイン。会社名の表記揺れ（「武田薬品」「武田薬品工業」）と規格の単位揺れ（「100mg1錠」「100mg 1 錠」）の正規化が必須。
- **安定確保医薬品リストは一般名のみ** → 「セファゾリンナトリウム（水和物含む）」のような括弧付き表記を分解して一般名処方マスタにマッチさせる。
- **JGA データは各社 PDF フォーマットが異なる** → 個社別パーサ（28個）が初期コスト。半年〜年単位で再利用可能。

---

## 5. データベーススキーマ（SQLite）

```sql
-- 主マスタ
CREATE TABLE drug (
  yj_code         TEXT PRIMARY KEY,         -- 12桁 YJコード
  brand_name      TEXT NOT NULL,            -- 販売名
  brand_kana      TEXT,                     -- カナ
  generic_name    TEXT,                     -- 一般名
  generic_kana    TEXT,
  dosage_form     TEXT,                     -- 内服/注射/外用
  strength        TEXT,                     -- 規格単位
  company         TEXT,                     -- 製造販売業者
  nhi_price       REAL,                     -- 薬価
  listed_date     DATE,
  is_generic      BOOLEAN,                  -- 後発品か
  last_updated    DATETIME
);

-- フラグ
CREATE TABLE drug_flag (
  yj_code         TEXT,
  flag_type       TEXT,    -- 'futasaisan_r6' | 'futasaisan_r7' | 'kisoteki' | 'saitei_yakka' | 'antei_kakuho_A/B/C' | 'keizai_anpo'
  source_url      TEXT,
  source_doc_date DATE,
  raw_row_id      TEXT,    -- 元データの行ID（デバッグ用）
  PRIMARY KEY (yj_code, flag_type)
);

-- 原薬製造国
CREATE TABLE api_origin (
  yj_code         TEXT,
  country         TEXT,            -- 'CN'|'IN'|'JP'|'IT'|...
  step            TEXT,            -- '最終精製'|'中間体'等
  manufacturer    TEXT,            -- 開示メーカー名
  source_url      TEXT,
  disclosed_at    DATE,
  PRIMARY KEY (yj_code, country, step)
);

-- 開示ステータス（カバレッジを明示するため）
CREATE TABLE disclosure_status (
  yj_code         TEXT PRIMARY KEY,
  status          TEXT,    -- 'disclosed' | 'innovator_unpublished' | 'generic_no_disclosure'
  reason          TEXT
);

-- 全文検索
CREATE VIRTUAL TABLE drug_fts USING fts5(
  brand_name, brand_kana, generic_name, generic_kana, yj_code,
  content='drug', content_rowid='rowid'
);
```

---

## 6. 技術スタック候補

### 候補 A: 完全静的（推奨）
- **ETL**: Python 3.11+（pandas, openpyxl, pdfplumber, httpx, BeautifulSoup）。GitHub Actions で月次実行
- **DB**: SQLite（成果物としてリポジトリに同梱、~数十 MB）
- **フロント**: Astro or Next.js（SSG）
- **検索**: クライアント側 Fuse.js or SQLite WASM
- **ホスティング**: Cloudflare Pages（無料・高速・静的）
- **長所**: 運用コスト ≒ 0、ETL の月次バッチだけで済む
- **短所**: 全件 JSON が重い場合は検索インデックス分割が必要

### 候補 B: 動的 API
- **バックエンド**: FastAPI + SQLite FTS5 を Fly.io / Render
- **フロント**: Next.js
- **長所**: フィルタ・集計・統計ページが柔軟
- **短所**: ホスティング費用が継続発生

### 推奨：**A（完全静的）から始め、必要なら B に拡張**
- 全件で約 1.3 万品目。フラグ・原薬国カラムを足しても数 MB の JSON で済む。クライアント検索で十分。

---

## 7. UI 設計

### 7.1 検索画面（トップ）
```
┌─────────────────────────────────────────────┐
│  💊 この薬、大丈夫？                          │
│                                             │
│  [ ロキソニン                            🔍 ] │
│   ↑ 商品名・一般名・YJ コードで検索           │
│                                             │
│  最近話題: ケイツーシロップ、セファゾリン      │
└─────────────────────────────────────────────┘
```

### 7.2 詳細画面
```
┌─────────────────────────────────────────────┐
│  ケイツーシロップ 0.2%                        │
│  一般名: メナテトレノン  |  YJ: 3160001Q1037 │
│  会社: エーザイ          |  薬価: ¥xx / mL   │
│                                             │
│  ━━ 経済的ステータス ━━━━━━━━━━━━━━━━━━━━ │
│  🔴 不採算品再算定 R6 対象                    │
│     └ 厚労省 別添5（2024年4月）              │
│  🟡 安定確保医薬品 カテゴリ B                 │
│  ⚪ 基礎的医薬品 非対象                       │
│  ⚪ 最低薬価品目 非対象                       │
│                                             │
│  ━━ 原薬原産国 ━━━━━━━━━━━━━━━━━━━━━━━ │
│  ⚠️ 先発品のため未公開（原則開示義務なし）    │
│                                             │
│  ━━ 解説 ━━━━━━━━━━━━━━━━━━━━━━━━━━━ │
│  この薬は採算が取れず、製薬会社が薬価引き上げ │
│  を申請して認められた「赤字薬」です…           │
│                                             │
│  ━━ 出典 ━━━━━━━━━━━━━━━━━━━━━━━━━━━ │
│  • 不採算品: mhlw.go.jp/content/.../001218699.pdf │
│  • 薬価: mhlw.go.jp/topics/.../tp20250401-01.html │
└─────────────────────────────────────────────┘
```

### 7.3 ランキング／統計ページ（拡張）
- 「赤字薬カテゴリ別件数」「中国原薬依存上位リスト」「カテゴリ A 安定確保医薬品の経年推移」など。
- マクロ集計データ（厚労省サプライチェーン資料）を引用。

---

## 8. ライセンス・出典まわり

- 厚労省データ：**政府標準利用規約 2.0**（CC-BY 4.0 互換）。出典明示で商用利用可。
- JGA／各社：自主公開のため、サイトには**一次 URL リンクのみ**を貼り、PDF 再配布はしない。データ値（国名）だけを抽出して表示する分には問題なし（事実の記述）。
- MEDIS HOT コード：内部処理にのみ使用、再配布しない。
- サイトのデータライセンス：**CC-BY 4.0**（フェアユーザビリティ＆コミュニティ貢献）

---

## 9. リスク・運用上の注意

| リスク | 対策 |
|---|---|
| 各 PDF のフォーマット変更で ETL が壊れる | 月次バッチで失敗時に Slack/Discord 通知。テストフィクスチャを残す |
| 不採算品リストとの突合ミス | 突合失敗品目を `unmatched.csv` に出力、レビューフロー |
| JGA データの更新タイミングがバラバラ | `disclosed_at` をカラムに持ち、UI で「最終更新: ◯ヶ月前」を出す |
| 「原薬国 = 安全」と誤解される | サイト下部に注釈：「原薬国≠最終リスク。中間体国は別途。新薬は開示義務なし」 |
| 医療判断との混同 | 「医療判断には用いないでください。本サイトは経済・産業構造の可視化を目的とします」を明示 |
| 中医協資料の見直し（重要供給確保医薬品への呼称改編議論あり） | スキーマに `regime_version` を持たせて新旧併存可能に |

---

## 10. マイルストーン提案

| フェーズ | 内容 | 目安 |
|---|---|---|
| **P0 PoC** | 薬価基準リスト + R6/R7 不採算品リスト + 安定確保リストの ETL を組み、検索 UI で 1 万件ヒットを確認 | 1〜2 日 |
| **P1 MVP** | JGA 28社の主要 5 社（沢井・東和・日医工・トーアエイヨー・あゆみ）の原薬国データを統合。Cloudflare Pages 公開 | +3〜5 日 |
| **P2 Full** | JGA 28 社すべて／基礎的医薬品／最低薬価／経済安保特定重要物資を統合。月次バッチ自動化 | +1〜2 週間 |
| **P3 拡張** | 統計ページ、API、英語版、供給状況（DSJP 連携）、SNS シェア OGP | 任意 |

---

## 11. K2 シロップ事例で検証する受入テスト

サイト完成後、最初に検索すべきクエリ：

| 入力 | 期待される出力 |
|---|---|
| `ケイツーシロップ` | 商品名一致、メナテトレノン、不採算品再算定 R6 対象（要 PDF 再確認）、原薬国「先発品のため未開示」 |
| `セファゾリン` | 後発各社の一覧、不採算品再算定 R6 多数、安定確保医薬品 カテゴリ A、経済安保 特定重要物資 |
| `タミフル` | 商品名一致、一般名オセルタミビル、各種フラグ非該当（参考対照） |
| `アセトアミノフェン` | カロナール 等で展開、解熱鎮痛薬として R7 で不採算品再算定特例適用品 |

---

## 12. オープン質問（着手前に確定したいこと）

1. **技術スタック**：Astro vs Next.js vs Python(Streamlit) — どれが好み？
2. **ホスティング**：Cloudflare Pages（無料）／Vercel／自前？
3. **原薬国カバレッジ**：JGA 28 社全部スクレイプ？まず主要 5 社で MVP？
4. **公開範囲**：β 版として早めに公開して継続改善？じっくり全件揃えてから？
5. **ドメイン**：取得済みか、これから？

---

## 付録 A: 一次ソース URL リスト（クイックリファレンス）

不採算品再算定:
- R6 別添5 PDF: https://www.mhlw.go.jp/content/12404000/001218699.pdf
- R7 別添2 Excel: https://www.mhlw.go.jp/content/12404000/001429317.xlsx
- R7 改定ハブ: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000188411_00063.html

安定確保医薬品:
- R3.10.1 修正版 PDF: https://www.mhlw.go.jp/content/10807000/000785498.pdf
- 会議ハブ: https://www.mhlw.go.jp/stf/newpage_10314.html

マスタ:
- 薬価基準収載品目リスト: https://www.mhlw.go.jp/topics/2025/04/tp20250401-01.html
- 一般名処方マスタ: https://www.mhlw.go.jp/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/dl/ippanmeishohoumaster_260401.xlsx
- 支払基金 医薬品マスター: https://www.ssk.or.jp/seikyushiharai/tensuhyo/kihonmasta/r06/kihonmasta_04.html

原薬国:
- JGA 自主公開リンク集: https://www.jga.gr.jp/medical/information.html
- 沢井製薬: https://med.sawai.co.jp/pdf/announce/announce06.pdf

経済安保:
- 抗菌性物質製剤: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/keizaianpo_koukinseizai.html

供給状況:
- 厚労省供給状況報告: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html
- DSJP（民間）: https://drugshortage.jp/

中医協根拠資料:
- R5.8.2 薬-1（不採算品再算定の要件）: https://www.mhlw.go.jp/content/12404000/001129375.pdf
- R6.11.18 第18回安定確保関係者会議 資料1: https://www.mhlw.go.jp/content/10807000/001333722.pdf
