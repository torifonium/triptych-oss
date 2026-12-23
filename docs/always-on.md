# Mac で常駐させる

`scripts/launchd.sh` は、collector を macOS の launchd（ログイン中のプログラムを起動・見張りする仕組み）に LaunchAgent として登録する。Mac にログインしている間、collector が 18000 番のポートでいつも動き、落ちても launchd が起こし直す（間は10秒空ける）。あわせて、カタログの差分の更新を毎週月曜 5:30（Mac の時刻）に走らせる（[catalog.md](catalog.md)）。開くのは http://triptych.localhost:18000。アプリとして入れる手順は [app.md](app.md)。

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

## 環境変数を渡す

`install` の時に付けた環境変数を、plist に書いて常駐の collector に渡す。付けずに入れ直すと、付けなかった分は渡らなくなる（既定に戻る）。

| 名前 | 既定 | 効き目 |
|---|---|---|
| `TRIPTYCH_HOST` | `127.0.0.1` | 待ち受けるアドレス。`127.0.0.1` と `localhost` のほかにする時は、`TRIPTYCH_TOKEN` が無いと `install` が止まる |
| `TRIPTYCH_PORT` | `18000` | 待ち受けるポート |
| `TRIPTYCH_TOKEN` | 無し | Bearer トークン（[phone.md](phone.md)）。週1の更新も、このトークンを付けて呼ぶ |
| `TRIPTYCH_CATALOG_DB` | `backend/catalog.db` | カタログの SQLite ファイル（[catalog.md](catalog.md)） |
| `TRIPTYCH_ANILIST`・`TRIPTYCH_SYOBOI` | 無し | `0` でその部品を切る。部品を自分で足した時だけ意味がある（[anilist.md](anilist.md)、[syoboi.md](syoboi.md)） |

```bash
TRIPTYCH_PORT=18001 scripts/launchd.sh install
```

- トークンが plist に入るので、2つの plist は自分だけが読める権限（600）で作る
- 週1の更新は、`TRIPTYCH_HOST` が `0.0.0.0` の時は `127.0.0.1` を、1つのアドレスの時はそのアドレスを呼ぶ
- トークンは週1の更新の plist では環境変数に置き、`curl` には標準入力から渡す。コマンドの引数には出さない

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

週1の更新は、collector の API（`POST /api/catalog/jobs/recent`）を `curl` で呼ぶだけで、更新そのものは collector が走らせる。カタログを書き換えるのは collector なので、`TRIPTYCH_CATALOG_DB` は collector に渡っていれば効く。collector が起動しきっていない時は、10秒おきに6回まで呼び直す。

- その時刻に Mac がスリープしていたら、起きた時に1回走る。電源が切れていた回の分は走らない
- collector が止まっていると、その週の更新は走らない。`status` の「最後の呼び出し」と `weekly.log` で確かめる

## 気をつけること

- 常駐させている間は、同じポートで `npm run api` を起動しない（ポートが使用中で失敗する）
- `scripts/launchd.sh` が登録する名前（ラベル）は `dev.torifo.triptych` と `dev.torifo.triptych.weekly`。同じ Mac に triptych を2つ常駐させることはできない
