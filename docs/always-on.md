# Mac で常駐させる

`scripts/launchd.sh` は、collector を macOS の launchd（ログイン中のプログラムを起動・見張りする仕組み）に LaunchAgent として登録する。Mac にログインしている間、collector が http://localhost:8000 でいつも動き、落ちても launchd が起こし直す（間は10秒空ける）。あわせて、カタログの差分の更新を毎週月曜 5:30（Mac の時刻）に走らせる（[catalog.md](catalog.md)）。

## はじめに要るもの

- `.venv` に必要なものが入っていること（[setup.md](setup.md)）
- `npm run build` で `dist/` ができていること

どちらかが無いと、`install` は理由を出して止まる。

## 登録して起動する

```bash
scripts/launchd.sh install
```

- `~/Library/LaunchAgents/` に設定ファイル（plist）を2つ作る。1つは collector の常駐、1つは週1の更新
- plist は、このリポジトリの今の場所から作る。リポジトリのフォルダーを動かした時は、もう一度 `install` する
- `install` は入れ直しにも使える。登録済みでも外してから入れ直す
- ポートを変える時は `install` の時に `TRIPTYCH_PORT` を付ける。付けずに入れ直すと 8000 に戻る

```bash
TRIPTYCH_PORT=8001 scripts/launchd.sh install
```

## コマンド

| コマンド | すること |
|---|---|
| `scripts/launchd.sh install` | collector の常駐と週1の更新を登録して起動する（入れ直しにも使う） |
| `scripts/launchd.sh restart` | collector を起動し直す。`backend/` を変えた後や `git pull` の後に使う |
| `scripts/launchd.sh status` | collector が動いているか、週1の更新を最後に呼んだのはいつか |
| `scripts/launchd.sh logs` | collector のログの末尾50行。`logs 200` のように行数も渡せる |
| `scripts/launchd.sh weekly-run` | 週1の更新を今すぐ1回走らせる |
| `scripts/launchd.sh uninstall` | 両方を止めて、plist を消す |

画面だけを変えた時は `npm run build` だけで反映される（collector の起動し直しは要らない）。

## ログ

| 場所 | 中身 |
|---|---|
| `~/Library/Logs/triptych/collector.log` | collector の出力 |
| `~/Library/Logs/triptych/weekly.log` | 週1の更新を呼んだ時刻と、API の答え（HTTP の状態コード） |
| `local/catalog-build-recent-<日時>.log` | 週1の更新・設定画面の「差分更新を実行」の中身 |

## 週1の更新のしくみ

週1の更新は、collector の API（`POST /api/catalog/jobs/recent`）を `curl` で呼ぶだけで、更新そのものは collector が走らせる。collector が起動しきっていない時は、10秒おきに6回まで呼び直す。

- その時刻に Mac がスリープしていたら、起きた時に1回走る。電源が切れていた回の分は走らない
- collector が止まっていると、その週の更新は走らない。`status` の「最後の呼び出し」と `weekly.log` で確かめる

## 常駐させた collector で効かないもの

常駐の collector は `127.0.0.1` だけで待ち、`TRIPTYCH_PORT` のほかの環境変数（`TRIPTYCH_HOST`・`TRIPTYCH_TOKEN`・`TRIPTYCH_CATALOG_DB` など）を受け取らない。

- 同じ Mac のブラウザからは開けるが、スマホなど別の機器からは届かない。別の機器から見る方法は [phone.md](phone.md)
- カタログは既定の `backend/catalog.db` を使う

常駐させている間は、同じポートで `npm run api` を起動しない（ポートが使用中で失敗する）。
