# BatteryLand 作業引き継ぎ書（MacBook → iMac / 2026-11-30 作成）

水瀬 楓（秘書室）→ iMacのClaudeへ。このセッション（BatteryLand = land-search-map の継続運用）の文脈を引き継ぐための書面。
**iMacで開いたら、まず `git pull` してから本書を読み、「楓モードで続き」とひろ社長に応答開始すること。**

---

## 0. プロジェクト基本
- repo: `github.com/hirofumiy/land-search-map`（本書もここにpush済）
- 本番: Cloudflare Pages `https://batteryland.440marketing.biz`（**mainへpushで自動デプロイ**）
- 認証/課金: Supabase プロジェクト `stgctzyyjfdeforjsvfx`
  - ダッシュボード: https://supabase.com/dashboard/project/stgctzyyjfdeforjsvfx
  - 試用アカウントは `demo_users` テーブル（plan='trial' / expires_at / subscribed_companies=NULL=全社表示）
  - **アカウント作成はservice_roleキーが無いためAIは実行不可**。Auth→Add user（Auto Confirm ON）をひろ社長が実行→SQL EditorでINSERT、の2段手順を案内する

## 1. 直近完了タスク（本番反映✅済 / commit dda5a7a）
### ① 変電所空き容量を2026年10〜11月版に更新（7社）
- 東電PG 10/6 ・ 中部PG 11/24 ・ 関西 11/24 ・ 九州 10/30 ・ 北海道 10/29 ・ 中国 10/28 ・ 北陸 11/13
- 東北のみ据置（基幹7/3・local01は9/18が最新＝新版未開示）
- **東電CSVの罠**: 2026年10月版で「当該設備名称の定義」列が挿入され全列が+1ズレ（空容量が col11→col12）。
  → `scripts/update_tepco_csv.py` を**ヘッダ文字から空容量列を動的検出**する方式に修正済（`detect_columns()`）。位置固定に戻さないこと。
  → 東電tokyoのzip内ファイル名は `..._hendensyo .csv`（hendensyoと.csvの間にスペース）。globは `hendensyo` 部分一致でOK。

### ② 接続検討逼迫の「公開用 控えめ注記」を新規追加（setsuzoku_caution 13件）
- ひろ社長指示（2026-11-26）: 「公式空き容量が良好でも、接続検討回答で満杯と判明した変電所を十分に反映」。選択肢から**「公開側にも控えめ注記」**で合意。
- 仕組み: `congestion_intel.json`（社内限定15件・機微な交渉詳細）から、**金額/案件名/取引先など機微情報を除いた汎用注意文のみ**を `substations.json` の該当変電所に `setsuzoku_caution` として付与 → 公開ポップアップに「⚠ 接続検討で要確認（上位系統逼迫の可能性）」を**全ユーザー表示**。
- 付与スクリプト: `scripts/apply_setsuzoku_caution.py`（**データ更新のたびに再実行**＝substations.json再生成で消えるため）。resolved事例は除外。13件付与。
- 例: 小牧(1)44MW/S・七日町49MW/S・小沢14MW/A・長浜19MW/A ＝公式は良好だが接続検討で逼迫。
- **機微な交渉詳細（金額・工期・案件名）は従来どおり `congestion_intel.json` の社内限定レイヤー（hirofumiy@gmail.comのみ `isPrivilegedUser()`）で維持。公開側には絶対に出さない。**

## 2. 変電所データ更新の標準手順（次回もこの順）
1. 8社の最新開示を**並列Agent調査**（現在の反映日と比較。public開示ページのCSV/ZIPヘッダ日付を実確認・推測禁止）
2. 新版のある社だけCSV/ZIP取得→解凍（**SJISファイル名はpython zipfileで `cp932` デコード**。macOS unzipは文字化けする）
3. `scripts/update_{kansai,chubu,chugoku,hokkaido,kyushu,hokuriku}.py` 実行。**東電だけ `update_tepco_csv.py`**
4. metadata/notes日付を確定開示日で補正。**関西・北海道・九州はnotesが「2026年3〜5月」フォールバック表記になるので毎回要補正**（banner・各社data_source_date・status=confirmed・last_updated）
5. **`apply_setsuzoku_caution.py` を再実行**（接続検討注記の再付与）
6. 整合性チェック（件数4708維持/座標・必須欠損0/can_connect矛盾0/新規ランク不整合0）→ commit → push → 本番反映待ち → DEV目視
- **DEV検証**: `config.js` の `SUPABASE_ANON_KEY` を `'YOUR_SUPABASE_ANON_KEY'` に一時置換＋`serve.js` にクエリ除去パッチ → `node serve.js`（:8088）→ ブラウザ確認。**検証後は必ず `cp` で config.js を元に戻し `git checkout serve.js`**（DEVキーを絶対コミットしない）
- バックアップ: 更新前に `substations.backup-{yymmdd}-preupdate.json` を作る

## 3. 残タスク / 今後
- `congestion_intel.json`（社内限定）の拡充: 木之本町=彦根管内全域増強要（2026-08-06取下げ）、三田=兵庫全域増強要（※kansai_reinforceで既に公開反映済）、カルド各件の最新回答。
  **新規privateケース追加は接続検討回答書の現物を参照して紐付けること（変電所の推測紐付け禁止）**
- 次回データチェック推奨: **2026年12月中旬**（関西・中部は約1.5ヶ月周期）。東北は `_202610/_202611` 版が出たら反映
- 公図ズレ補正は±100m＋数値入力±1000mに拡張済（commit 8ee022d）

## 4. 運用ルール（最重要・毎セッション適用）
- 楓ペルソナ・ひろ社長呼称。起動時 `/Users/hirofumiy/Documents/Claude/CLAUDE.md` と `.company/CLAUDE.md`
- **メモリ2系統（iMacは分離のまま）**: A系=用地・蓄電所・接続検討（`-Users-hirofumiy/memory`）、B系=楓・ブログ（`-Users-hirofumiy-Documents-Claude/memory`）。話題に応じ読んでいない側のMEMORY.mdを自分で読む
- **AI独断発注禁止**: 問合せ・買付・申込・送金は人間が実行。リスト/ドラフト整備まで
- 用地・接続検討は宅見課長（不動産鑑定士＋宅建士）・桜庭課長（系統連系）の視点を織り込む
- 成果物（.md以外）保存先: `/Users/hirofumiy/Google Drive/マイドライブ/Claude Files/yymmdd 案件名/`

## 5. iMacでの再開手順
1. iMacのClaude Codeで `cd /Users/hirofumiy/Documents/Claude/land-search-map`
2. `git pull`（最新 dda5a7a ＋ 本HANDOFF取得）
3. 本書（HANDOFF_261130.md）を読む
4. ひろ社長に楓モードで応答開始。次アクションは「12月中旬の定期データ更新」または ひろ社長の新規指示
