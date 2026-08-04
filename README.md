# merkari-checker

メルカリで「いいね」した商品が売り切れたら、スマホにポップアップ通知するシステムです。

## 仕組み

1. `watchlist.txt` に、監視したい商品の URL または商品ID を1行ずつ登録します(手動登録)。
2. GitHub Actions が定期的に(デフォルト30分ごと)各商品のステータスを
   [mercapi](https://pypi.org/project/mercapi/)(メルカリの非公式・ログイン不要APIラッパー)経由で取得します。
3. 前回チェック時「販売中」だった商品が「販売中以外(売り切れ・取引中など)」に変化したら、
   [ntfy.sh](https://ntfy.sh/) 経由でスマホに通知します。
4. 各商品の最新ステータスは `state.json` に保存され、Actions が自動でコミットします。

ログイン不要のため、メルカリのアカウント情報やCookieを保存する必要はありません。
その代わり「いいね一覧」の自動取得はできないので、商品は手動で `watchlist.txt` に追加してください。

## セットアップ

### 1. スマホに ntfy アプリを入れる

- [ntfy (iOS)](https://apps.apple.com/app/ntfy/id1625396347) / [ntfy (Android)](https://play.google.com/store/apps/details?id=io.heckel.ntfy)
  をインストールします。
- アプリ内で、他人に推測されにくい**自分だけのトピック名**を決めて購読します。
  (ntfy.sh は既定でトピック名を知っていれば誰でも購読・投稿できる公開サービスのため、
  推測されにくいランダムな文字列を推奨します。例: `mercari-a8f3k2m9-sold`)

### 2. GitHub リポジトリに Secret を登録

`Settings > Secrets and variables > Actions > New repository secret` から以下を追加します。

| Secret名 | 必須 | 内容 |
| --- | --- | --- |
| `NTFY_TOPIC` | ○ | 手順1で決めたトピック名 |
| `NTFY_SERVER` | - | 自前でntfyサーバーを立てている場合のURL。省略時は `https://ntfy.sh` |

### 3. 監視したい商品を登録

`watchlist.txt` に商品ページのURLを1行ずつ追加してコミット・プッシュします。

```
https://jp.mercari.com/item/m12345678901
https://jp.mercari.com/item/m98765432109
```

`push` トリガーが設定されているため、`watchlist.txt` を更新すると即座に1回チェックが走ります。

### 4. ブランチをデフォルトブランチにする

GitHub Actions の `schedule` トリガーは**デフォルトブランチ上のワークフロー定義でのみ**動作します。
このブランチ (`claude/mercari-liked-items-monitor-x8v91s`) を `main` にマージしてください。
マージ前でも `Actions` タブから `workflow_dispatch` で手動実行して動作確認は可能です。

## 手動実行・動作確認

`Actions` タブ → `メルカリ売り切れチェック` → `Run workflow` から手動実行できます。
実行ログに各商品の判定結果 (`[OK]` / `[SOLD]` / `[NEW]` / `[ERROR]`) が出力されます。

ローカルで試す場合:

```bash
pip install -r requirements.txt
export NTFY_TOPIC=your-secret-topic
python scripts/check_items.py
```

## チェック間隔の変更

`.github/workflows/check-items.yml` の `cron: "*/30 * * * *"` を変更してください。
メルカリ側への負荷やアクセス制限のリスクを避けるため、あまり高頻度(数分おきなど)にはしないことを推奨します。

## 既知の制約・注意点

- **非公式API依存**: `mercapi` はメルカリの内部APIを解析した非公式ライブラリです。メルカリ側の仕様変更で
  動かなくなる可能性があります。Actions の実行ログに `[ERROR]` が継続して出る場合はライブラリの
  アップデート状況を確認してください。
- **初回登録時は通知されません**: 商品を `watchlist.txt` に追加した直後の初回チェックは
  ステータスの基準値を記録するだけで、通知は送られません(次回以降のチェックで「販売中→それ以外」の
  変化を検知した時点で通知します)。
- **「売り切れ」の判定範囲**: メルカリのステータスが「販売中」以外(売り切れ・取引中など)になった時点で
  通知します。取引中(購入されたが未完了)の状態も含めて「買えなくなった」タイミングで知りたい、という
  想定です。
- **商品が削除された場合**: 出品者が商品を削除すると取得エラーになることがあり、その場合は通知ではなく
  実行ログにエラーとして記録されます。
- **通知が発火しない場合**: `state.json` に記録された `status` の値を確認してください。
  `scripts/check_items.py` の `ON_SALE_STATUS` 定数が実際の値と異なる場合は、そちらを実際の値に
  合わせて修正してください。
