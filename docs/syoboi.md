# しょぼいカレンダーを自分で足したい人へ

[しょぼいカレンダー](https://cal.syoboi.jp/)は、アニメの放送局と配信サービスの番組表を集めた日本のサイト。triptych のもとの版は、アニメの版の放送局・配信サービスの番組と配信開始を取るのと、カタログにアニメの作品を入れるのに使っている。公開版には、しょぼいカレンダーを使う部品を入れていない。

## 公開版に入れていない理由

しょぼいカレンダーの [robots.txt](https://cal.syoboi.jp/robots.txt) は、名前を挙げていないクローラー（`User-agent: *`）に、次のことを求めている（2026-11 に読んだ時点）。

- 問い合わせは60秒に1回まで（`Crawl-delay: 60`）
- `/db` と `/json` で始まるパスは取らない（`Disallow`）。ほかに `/rss`・`/find`・`/chlist` なども同じ扱い

もとの版が使っている `db.php`・`json.php` は、このパスに当たる。2つの問い合わせ口は、しょぼいカレンダーのヘルプ（[db.php](https://docs.cal.syoboi.jp/spec/db.php/)・[json.php](https://docs.cal.syoboi.jp/spec/json.php/)）に使い方が書かれているが、robots.txt とどう両立させるかは書かれていない。誰でも使える公開版に、`Disallow` の所へ自動で問い合わせる部品を入れるのはやめた。

足すかどうかは、各自が robots.txt とヘルプを読んで決める。迷う時は、サイトに載っている連絡先から運営者に問い合わせる。

## 足す時の考え方

- **運営者に確かめる**: `Disallow` の所を自動で取ってよいかは、運営者に聞くのが確か
- **60秒に1回を守る**: 同期（collector）とカタログの収集が別々に問い合わせると、合わせて60秒に1回を超える。もとの版は、両方が同じ記録（最後に問い合わせた時刻）を見て間隔を保っている
- **キャッシュする**: もとの版は、結果を24時間、チャンネルの表を7日キャッシュする。手動の「今すぐ同期」でも取り直さない
- **要る分だけ問い合わせる**: 追っているアニメの版だけを引く。見終わった版は「完了」にすると問い合わせなくなる
- **カタログへの一括の取り込みはとくに慎重に**: 全作品を取る収集器は、問い合わせの回数が多い（もとの版で約82回・約80分）。作るなら運営者の了承を得てから

## 入れ所

しょぼいカレンダーの部品が入っているかどうかで、collector と画面の働きが切り替わる作りになっている。AniList と同じ作り（[anilist.md](anilist.md)）。

- `backend/features.py` の `syoboi_enabled()` は、`backend.adapters.syoboi` というモジュールが読み込めて、環境変数 `TRIPTYCH_SYOBOI` が `0` でない時だけ「使える」と答える
- 使える時、`backend/app.py` は `backend/api/syoboi.py` の `router`（FastAPI の `APIRouter`）を登録し、`GET /api/health` の `features.syoboi` を `true` にする
- 画面は起動した時と、設定で接続先やトークンを変えた時に `/api/health` を読み、`features.syoboi` が `true` なら、同期でアニメの版ごとに問い合わせ、設定に同期の切り替え「しょぼかる」と出典を出す（`src/lib/features.ts`）

足すのは次のファイル。

| ファイル | 役目 |
|---|---|
| `backend/adapters/syoboi.py` | しょぼいカレンダーへの問い合わせと、応答をこのアプリの形（`backend/dto.py` の型）に直す部分。間隔の制御とキャッシュもここで持つ |
| `backend/api/syoboi.py` | 画面から呼ばれる API の入り口（`router`）。パスは前置き（prefix）を付けず、下の表のとおりのフルのパスで持つ |
| `backend/catalog/harvest/syoboi.py`（任意） | カタログの収集器。ほかの収集器（`backend/catalog/harvest/narou.py` など）と同じ形の `harvest(conn, client, *, clock, limit=None, log=print, recent=False)` を持つ。`backend/adapters/syoboi.py` とこのファイルの両方があれば、カタログ（`backend/catalog/__main__.py`）が取るデータ元に `syoboi` が加わる |

画面が呼ぶ API と、返す形:

| API | 返す形（`backend/dto.py`） | 呼ぶ所 |
|---|---|---|
| `GET /api/syoboi/title?tid=<TID>` または `?title=<題名>` | `SyoboiTitleDTO` | 同期（`src/lib/sync/engine.ts` の `syncSyoboi`） |

`SyoboiTitleDTO` の中身:

| 項目 | 中身 |
|---|---|
| `status` | `ok`（取れた）・`queued`（60秒の間隔待ち。画面はその回は飛ばし、次の同期で取る）・`not_found`（見つからない） |
| `tid` | しょぼいカレンダーの作品の番号（TID）。画面は版に覚えておき、次から `tid` で引く |
| `title` | 作品の題名 |
| `programs` | 今日以降の番組（`BroadcastDTO`: 局名・配信かどうか・日付・時刻・通算話数）。日付は朝5時区切り、時刻は `25:30` のように書く。全国の局の番組を1局につき3件ほど返す。画面は1局3件まで覚え、見る地域の局と番号を次の話に添える |
| `streamStarts` | 配信サービスごとの配信開始（`ReleaseDTO`、`kind` は `stream-start`） |
| `startedStreams` | `streamStarts` のうち、もう配信が始まっているものの `externalId` |

しょぼいカレンダーに届かない時は、`backend/errors.py` の `record_adapter_error` で記録すると `/api/health` の `errors` に出る。画面は、失敗した API を同期のエラーとして設定画面に出す。

足した後で一時的に切る時は、collector を `TRIPTYCH_SYOBOI=0` で起動する。常駐させているなら `install` の時に付ける（[always-on.md](always-on.md)）。

## 足すと使える働き

- 同期で、アニメの版ごとに、放送局と配信サービスの今日以降の番組と配信開始を取る。見る地域の局名・押す番号・時刻が、次の話に添えて出る
- 設定（SETTINGS）の「放送」で、見る地域（都道府県）を選べる。はじめは東京都。選んだ地域は collector に残り、次からの既定になる。局名は番号の表（`backend/catalog/stations.py`）と同じ書き方で返す。表に無い局名は、番号なしで出る
- 設定の同期の切り替え「しょぼかる」と、出典のしょぼいカレンダー
- 収集器も足せば、カタログにアニメの作品が入る。カタログで小説・漫画と1つの作品に結ぶのは AniList の作品どうしの関係が軸なので、AniList が無いとアニメの行は結ばれない。収集器が行の `extra` に `staff`・`cast`・`songs`・`subtitles` を入れれば、作品の画面に監督・声優・主題歌・各話の題名も出る（形は `src/lib/catalog/about.ts` の `seasonNotes` が読む形）
