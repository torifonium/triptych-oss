# triptych

A personal, local-first PWA that treats a story's web novel, books, manga and anime as one work and tracks their release dates in one place. It runs on your own machine: your list stays in your browser, and a small local server fetches public data from Japanese sources (Shōsetsuka ni Narō, Kakuyomu, the National Diet Library, openBD and Niconico Live). Anime schedules are entered by hand in this public version, except for the runs of episodes on Niconico Live. The app and its docs are in Japanese.

小説・漫画・アニメを1つの「作品」として結び、Web 小説の更新と紙の本の発売日を集めて追いかける、個人用の PWA（ブラウザで開き、ホーム画面にも置けるウェブアプリ）。アニメの放送・配信の予定は、公開版では手で入れる（ニコニコ生放送の一挙放送だけは自動で集める）。

## できること

| 働き | 中身 |
|---|---|
| 作品と版 | 1つの作品に、Web 小説・文庫・漫画・アニメを「版（Edition）」として持たせる。作品の画面で、媒体ごとの進み具合と次の予定を見る |
| 印 | 版ごとに「見ている」（アニメ）・「読んでいる」（文庫・漫画・Web 小説）・「気になる」を付ける。印はカタログの作品からも1回押すだけで付く。「気になる」を付けた作品は、Home の段と Library の絞り込みでまとめて見られる |
| 同期 | 印の付いた版（と中断中の版）について、Web 小説の話数と更新日（小説家になろう・カクヨム）、文庫・漫画の新刊と近刊（国立国会図書館サーチ・openBD）を取り、新しく見つかった予定を Home に出す |
| 予定を手で入れる | 版の画面の予定の欄で、話・放送開始・配信開始・巻を日付と時刻つきで足す。アニメの予定はこれで入れる |
| カレンダー | 発売日・放送・配信の予定を週と月の升目で見る。Library の外のカタログの本の発売と、ニコニコ生放送のアニメの一挙放送を重ねることもできる。一挙放送は、ふだんは無料のものだけを出し、設定で有料のもの（ネットチケットやチャンネル会員が要るもの）も出せる。週表示は、今日からか、日曜・月曜に固定かを選べる |
| Library | 登録した作品の一覧。状態（印のほか、中断・完了など）と媒体で絞り込む。作品を手で作ることもできる |
| 検索 | 小説家になろう・カクヨム・国立国会図書館サーチを同時に引く。なろうやカクヨムの作品の URL、ISBN を入れると、その1作を直接引く |
| カタログ | 手元の DB に作る作品の一覧（なろう・カクヨムの上位の作品、国立国会図書館サーチの新刊と近刊）。作品を開くと、作者の紹介文（なろう・カクヨム）・作者・出版社・ジャンルと、本の巻ごとの発売日が出る（紹介などは、Library に入れたあとの作品の画面にも出る）。探して印を付ける |
| 見る地域 | 放送局の部品を自分で足した時だけ。設定で都道府県を選ぶと、その地域で見られる局と、テレビで押す番号が出る。はじめは東京都で、選んだ地域が次からの既定になる（[docs/syoboi.md](docs/syoboi.md)） |
| 画面の説明 | はじめて開いた画面の上に、短い説明が出る。「すべてスキップ」でまとめて飛ばせて、右上の「?」でいつでも見直せる |
| バックアップ | 自分のデータを JSON ファイルに書き出し、読み込んで戻す |
| 映画の割引 | 設定で持っている割引（イオンマークのカード払い、毎月 20 日・30 日のお客さま感謝デー）を選ぶと、Home に使える所と「1 回で何枚まで」を出す |

## 前提

- 各自の手元（自分の Mac など）で動かす。公開のサーバーは無い
- 作品・版・印・予定などのデータは、そのブラウザの中（IndexedDB）にだけ置く。手元のサーバー（collector）が持つのは、各データ元の応答のキャッシュとカタログだけ
- 自分のデータはどこにも送らない。ただし同期と検索では、作品の題名や ID を各データ元への問い合わせに使う
- 画面とデータを保つ部分は、Svelte の PWA。各データ元への問い合わせは collector（Python の FastAPI で書いた小さなサーバー）が引き受け、データ元ごとに間隔を空け、応答をキャッシュする（[docs/data-sources.md](docs/data-sources.md)）。collector はビルドした画面も同じアドレスで出す

## 必要なもの

| もの | 版・内容 |
|---|---|
| Node.js と npm | Node.js 20 系の 20.19 以降、22 系の 22.13 以降、24 以降のどれか（Vite 8 と、テストで使う vitest・jsdom の動作要件）。開発は Node.js 22 で行っている |
| Python 3 | 開発と確認は 3.14 で行っている。ほかの版では確かめていない |
| Git | リポジトリを取ってくるのに使う |
| macOS | 常駐（ログイン中ずっと動かす）の手順は macOS の launchd 用。ほかの OS での起動は確かめていない |
| ディスクの空き | カタログに数百 MB（目安） |

## 最短の起動手順

リポジトリを取ってくる。

```bash
git clone https://github.com/torifonium/triptych-oss.git
```

```bash
cd triptych-oss
```

collector 用の Python の環境（venv：このフォルダーだけで使う Python の置き場）を作り、必要なものを入れる。

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.txt
```

画面に必要なものを入れて、ビルドする（`dist/` ができる）。

```bash
npm ci
```

```bash
npm run build
```

collector を起動する。止めるまでターミナルを占有する。

```bash
npm run api
```

ブラウザで http://triptych.localhost:18000 を開く。Chrome なら、Dock から開けるアプリとして入れられる（[docs/app.md](docs/app.md)）。

カタログはこの時点では空なので、別のターミナルで作る（初回は目安で1時間半。国立国会図書館サーチが混んでいると6時間近くかかる。途中で止めても同じコマンドで続きから進む）。

```bash
.venv/bin/python -m backend.catalog build
```

カタログが無くても、Library・検索・同期は使える。

## 公開版でできないこと

公開版には、アニメのデータを取る2つのデータ元を使う部分を入れていない。

| データ元 | 入れていない理由 |
|---|---|
| AniList（アニメ・漫画の作品データベース） | API の利用規約が、データの一括収集と、リストやトラッカーとして競合するサービスでの利用を禁じている（[docs/anilist.md](docs/anilist.md)） |
| しょぼいカレンダー（アニメの放送・配信の予定を集めたサイト） | このアプリが使う問い合わせ口（`db.php`・`json.php`）を、サイトの robots.txt が「取らないでほしい所」にしている（[docs/syoboi.md](docs/syoboi.md)） |

そのため次の働きが無い。

| できないこと | 代わりにできること |
|---|---|
| 検索やカタログからアニメを入れる | 作品の画面の「Edition を追加」で、アニメの版を手で作る |
| アニメの次の話・放送開始日・放送状態・放送局と配信サービスの予定の自動取得 | 版の画面の予定の欄で、話や放送開始を手で足す |
| AniList から取っていた表紙 | 版の画面で表紙の URL を手で入れる |
| アニメ化の検知（原作がアニメになる発表を見つけて知らせる働き） | 無い |
| カタログで小説・漫画・アニメを1つの作品に結ぶ働き。結び付けの軸が AniList の作品どうしの関係なので、公開版のカタログで結ばれるのは、本のシリーズと、題名と作者が合う近刊などに限られる | 検索とカタログの「既存作品に追加」、作品の画面の「Edition を追加」で、手で1つの作品にまとめる |
| カタログのアニメ・表紙・放送中の絞り込み、Home の「今期の放送中」 | 無い |
| 作品の画面の監督・声優・主題歌・各話の題名・公式サイト・関連作品と、Wikipedia の説明。どれもアニメのデータ元から取るか、AniList の作品に結び付けて取る | 無い（なろう・カクヨムの作者の紹介文と、本の情報は出る） |
| 「絶対見る」の作品の録画予約と後始末の知らせ、映画の前売り券（特典つき）と座席の予約開始の知らせ、来期のアニメと映画の一覧。どれもアニメの作品と放送のデータで動く | 無い |

## 手順書

| 手順書 | 中身 |
|---|---|
| [docs/setup.md](docs/setup.md) | 詳しい起動手順、環境変数、ポート、更新のしかた |
| [docs/catalog.md](docs/catalog.md) | カタログの作り方、差分の更新、週1の自動更新 |
| [docs/always-on.md](docs/always-on.md) | Mac にログインしている間ずっと動かす（launchd） |
| [docs/app.md](docs/app.md) | Mac でアプリとして使う（PWA のインストール）、アドレスの決め方、前のアドレスからの移し方 |
| [docs/phone.md](docs/phone.md) | スマホから見る |
| [docs/data-sources.md](docs/data-sources.md) | 各データ元の規約と、このアプリが守っていること・各自が守ること |
| [docs/backup.md](docs/backup.md) | データの書き出しと読み込み |
| [docs/anilist.md](docs/anilist.md) | AniList を自分で足したい人へ |
| [docs/syoboi.md](docs/syoboi.md) | しょぼいカレンダーを自分で足したい人へ |

## ライセンス

MIT（[LICENSE](LICENSE)）。各データ元から取ったデータには、それぞれの規約が別にかかる（[docs/data-sources.md](docs/data-sources.md)）。
