# 起動と更新

triptych は2つの部分で動く。

- **画面**: Svelte で書いた PWA。作品・版・印・予定はブラウザの IndexedDB（ブラウザの中のデータベース）にだけ置く
- **collector**: Python（FastAPI）の小さなサーバー。各データ元への問い合わせ、応答のキャッシュ、カタログを受け持つ。ビルドした画面（`dist/`）も同じアドレスで出すので、collector のアドレスを1つ開けば画面と API の両方に届く

## 必要なもの

| もの | 版・内容 |
|---|---|
| Node.js と npm | Node.js 20 系の 20.19 以降、22 系の 22.13 以降、24 以降のどれか（Vite 8 と、テストで使う vitest・jsdom の動作要件）。開発は Node.js 22 で行っている |
| Python 3 | 開発と確認は 3.14 で行っている。ほかの版では確かめていない |
| Git | リポジトリの取得と更新に使う |
| macOS | 常駐の手順（[always-on.md](always-on.md)）は macOS の launchd 用。ほかの OS での起動は確かめていない |
| ディスクの空き | カタログに数百 MB（目安） |

## 入れる

```bash
git clone https://github.com/torifonium/triptych-oss.git
```

```bash
cd triptych-oss
```

collector 用の venv（このフォルダーの `.venv/` に置く、専用の Python の環境）を作り、`requirements.txt` の部品（FastAPI・uvicorn・httpx・pydantic と、テスト用の pytest）を入れる。

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

画面の部品を入れる。

```bash
npm ci
```

## 起動する

画面をビルドする。`dist/` に出る。

```bash
npm run build
```

collector を起動する。`127.0.0.1:18000` で待ち、止めるまでターミナルを占有する（止めるのは Ctrl+C）。

```bash
npm run api
```

ブラウザで http://triptych.localhost:18000 を開く。Mac の Chrome でアプリとして入れる手順と、このアドレスの決め方は [app.md](app.md)。

- collector は起動した時に `dist/` があれば画面を出す。`dist/` を作る前に起動していたら、collector を起動し直す
- `dist/` がすでにある時は、`npm run build` し直すだけで新しい画面が出る（collector の起動し直しは要らない）。開いている画面は、次に読み込んだ時かタブに戻った時に新しい版へ入れ替わる
- 開くアドレスごとにデータは別になる。`http://triptych.localhost:18000` と `http://localhost:18000` も別のデータを持つので、いつも同じアドレスで開く

## 画面を直しながら動かす（開発）

画面の開発用サーバー（Vite）と collector を別々に起動する。Vite は `/api` へのリクエストを `http://127.0.0.1:18000` の collector へ転送する（`vite.config.ts`）。

ターミナル1:

```bash
npm run api
```

ターミナル2:

```bash
npm run dev
```

ブラウザで http://localhost:5173 を開く。ソースを保存すると画面に反映される。

## 待ち受けるアドレスを変えて起動する

`npm run api` はアドレスとポートが `127.0.0.1:18000` に決まっている。環境変数で変えたい時は、collector をモジュールとして起動する（既定は `127.0.0.1:8787`）。

```bash
TRIPTYCH_PORT=18000 .venv/bin/python -m backend.app
```

`127.0.0.1` の外（LAN など）から届くようにする時は、必ず `TRIPTYCH_TOKEN` も付ける（[phone.md](phone.md)）。

## 環境変数

| 名前 | 既定 | 効き目 |
|---|---|---|
| `TRIPTYCH_TOKEN` | 無し | 付けると、`/api/` で始まるリクエストは `Authorization: Bearer <値>` が一致しない限り 401 になる。付けない間は、その Mac の中から（`localhost`・`*.localhost`・`127.0.0.1`）だけ使え、ほかの機器やほかのサイトのページからは 403 になる。画面そのもの（`/`）はトークン無しで開ける。画面の側は、設定（SETTINGS）の「collector 接続」の「Bearer トークン」に同じ値を入れる |
| `TRIPTYCH_HOST` | `127.0.0.1` | 待ち受けるアドレス。`python -m backend.app` と `scripts/launchd.sh install` で効く（`npm run api` では効かない） |
| `TRIPTYCH_PORT` | `8787`（`python -m backend.app`）／`18000`（`scripts/launchd.sh`） | 待ち受けるポート。`python -m backend.app` と `scripts/launchd.sh install` で効く |
| `TRIPTYCH_CATALOG_DB` | `backend/catalog.db` | カタログの SQLite ファイルの場所。collector とカタログを作るコマンドの両方に同じ値を渡す |
| `TRIPTYCH_ANILIST` | 無し | `0` で AniList を使う部分を切る。公開版には AniList の部品が無いので、付けなくても切れている（[anilist.md](anilist.md)） |
| `TRIPTYCH_SYOBOI` | 無し | `0` でしょぼいカレンダーを使う部分を切る。公開版には部品が無いので、付けなくても切れている（[syoboi.md](syoboi.md)） |

`scripts/launchd.sh install` で常駐させる時は、install の時に付けた `TRIPTYCH_HOST`・`TRIPTYCH_PORT`・`TRIPTYCH_TOKEN`・`TRIPTYCH_CATALOG_DB`・`TRIPTYCH_ANILIST`・`TRIPTYCH_SYOBOI` が常駐の collector に渡る（[always-on.md](always-on.md)）。

collector が今どの働きを使えるかは `GET /api/health` の `features` に出る（公開版では `"anilist": false` と `"syoboi": false`）。同じ応答の `errors` には、データ元ごとの直近のエラーが出る。

```bash
curl http://127.0.0.1:18000/api/health
```

`TRIPTYCH_TOKEN` を付けて起動した時は、`/api/health` にもトークンが要る（`curl -H 'Authorization: Bearer <トークン>' …`）。

## ポート

| 起動のしかた | 待ち受け | 変え方 |
|---|---|---|
| `npm run api` | `127.0.0.1:18000` | `package.json` の `api` を書き換えるか、`python -m backend.app` を使う |
| `.venv/bin/python -m backend.app` | `127.0.0.1:8787` | `TRIPTYCH_HOST`・`TRIPTYCH_PORT` |
| `scripts/launchd.sh install`（常駐） | `127.0.0.1:18000` | install の時の `TRIPTYCH_HOST`・`TRIPTYCH_PORT` |
| `npm run dev`（画面の開発用） | `localhost:5173` | `/api` は `127.0.0.1:18000` へ転送する |

同じポートで2つ起動すると、後から起動した方が失敗する。常駐させている時は `npm run api` を使わない。

## 作られるファイル

| 場所 | 中身 |
|---|---|
| `dist/` | ビルドした画面 |
| `backend/cache.db` | 各データ元の応答のキャッシュ（SQLite） |
| `backend/catalog.db` | カタログ（SQLite）。作り方は [catalog.md](catalog.md) |
| `local/` | カタログの更新のログ（`catalog-build-recent-<日時>.log`）、更新を1つずつに絞るためのロックファイル、カタログの書き出し |
| `~/Library/Logs/triptych/` | 常駐させた時の collector と週1の更新のログ（[always-on.md](always-on.md)） |

自分の作品・版・印・予定は、どれにも入らない。ブラウザの中にだけある（[backup.md](backup.md)）。

## 更新のしかた

既定のポートは 8000 から 18000 に変わった。8000 で使っていた人は、更新のあとに `npm run api` か `scripts/launchd.sh install` で起動すると、新しいアドレスが空の状態で開く。データは前のアドレスに残っているので、次のどちらかにする。

- 新しいアドレスへ移す：[app.md](app.md) の「前のアドレスから移す」
- 8000 のまま使う：常駐は `TRIPTYCH_PORT=8000 scripts/launchd.sh install`、常駐させないなら `TRIPTYCH_PORT=8000 .venv/bin/python -m backend.app`

新しい版を取ってくる。

```bash
git pull
```

`package-lock.json` の変更が上書きされると言われて止まる時は、前に `npm install` がこのファイルを書き換えている。元に戻してから、もう一度 `git pull` する。

```bash
git checkout package-lock.json
```

Python と画面の部品を入れ直す。

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
npm ci
```

画面をビルドし直す。

```bash
npm run build
```

`backend/` が変わった時は collector を起動し直す。`npm run api` で動かしているなら Ctrl+C で止めてもう一度起動する。常駐させているなら次のコマンド。

```bash
scripts/launchd.sh restart
```

カタログの結び付けや検索索引の作り方が変わった時は、`link` を1回走らせると反映される（収集はし直さない。目安15秒）。

```bash
.venv/bin/python -m backend.catalog link
```

2026-12-24 の版から、作品の画面に作者の紹介文（なろう・カクヨム）を出す。それより前に作ったカタログには紹介文が無い。差分の更新（`build --recent`。最後に `link` も走る）か次の週1の更新で、なろうの全部と、カクヨムの各ジャンルの上位100に入る。カクヨムの残りにも入れるなら `build --fresh` を走らせる（[catalog.md](catalog.md)）。

2026-12-25 の版で変わったこと:

- トークン（`TRIPTYCH_TOKEN`）を付けていない間は、その Mac の中からしか API を使えない。スマホなどほかの機器から、トークンを付けずに使っていた時は、同期の結果に「トークンが要ります（403）」と出るので、[phone.md](phone.md) のとおりに付けて起動し直す
- CATALOG タブの「人気」の並びと、作品の題名の整え方が変わった。前に作ったカタログには、上の `link` を1回走らせると入る
- API の一覧のページ（`/docs`・`/openapi.json`）は出なくなった。triptych をほかのページの枠（iframe）の中に出すこともできない

2026-12-26 の版で変わったこと:

- カレンダーに「配信」の段が増え、ニコニコ生放送のアニメの一挙放送が出る。次の週1の更新で入る。すぐ入れるなら `.venv/bin/python -m backend.catalog build --source nicolive` を走らせる
- 出るのは無料の番組だけ。ネットチケットやチャンネル会員が要る番組も出すなら、設定（SETTINGS）の「有料の一挙配信も出す」をオンにする

## テスト

画面のテスト（vitest）:

```bash
npm run test
```

画面の型検査:

```bash
npm run check
```

collector のテスト（pytest）:

```bash
.venv/bin/pytest
```

## collector が止まっている時

- 一度開いたブラウザでは、Service Worker（画面をブラウザに保存しておき、サーバーに届かなくても開けるようにする仕組み）が画面を出す。Library の閲覧と手での編集（状態・進み具合・作品や版の追加）は続けられる。データはブラウザの中にあるため。Service Worker は https か localhost で開いた時だけ働く
- 同期・検索・カタログは失敗する。失敗は設定（SETTINGS）の「同期」と、操作した場所のエラーに出る
- 常駐させているなら `scripts/launchd.sh status` で状態を、`scripts/launchd.sh logs` で理由を見る（[always-on.md](always-on.md)）
