# AniList を自分で足したい人へ

AniList は、アニメと漫画・小説の作品の情報を集めた海外のデータベースで、非商用なら無料で使える API（GraphQL）を出している。triptych のもとの版は、アニメの検索・次の話・表紙・アニメ化の検知と、カタログの作品の結び付けに AniList を使っている。公開版には、AniList を使う部品を入れていない。

## 公開版に入れていない理由

[AniList の API の利用規約](https://docs.anilist.co/guide/terms-of-use) には、次の決まりがある（2026-11 に読んだ時点）。

- API からデータを溜め込むこと・大量に集めることを固く禁じている（学校の課題のような教育目的の場合は緩めに扱うとしている）
- API をバックアップやデータの保管場所として使うことを固く禁じている
- 同じ性質で、AniList と競合し補い合わないサービスの中で API を使うことを禁じている。アニメ・漫画のリストやトラッカーのサービスがこれに当たるとはっきり書いてあり、利用者のデータだけでなく作品のデータにも及ぶ
- ほかに、商用の条件（月の収益が150ドルを超えるなら商用のライセンスが要る）と、名前の決まり（アプリ名に AniList を入れるなら非公式だと示す）がある

triptych は、作品を追いかけるトラッカーにあたる。もとの版は、カタログを作るために AniList の作品を一括で取っていた。どちらも上の決まりに触れるおそれがあるので、誰でも使える公開版には入れていない。

AniList を足すかどうかは、各自が規約を読んで決める。自分の使い方が当たるか分からない時は、規約のページにある連絡先から AniList に問い合わせる。

## 足す時の考え方

- **そのつどの照会だけにする**: 検索した時、同期する時など、自分が追っている作品に要る分だけをその場で問い合わせる。カタログに AniList を一括で取り込む仕組み（`backend/catalog/harvest/` の収集器）は作らない
- **溜め込まない**: 応答のキャッシュは短い時間にとどめる。AniList のデータを別の DB に貯めない
- **回数を抑える**: AniList の説明書にある回数の上限を確かめ、それより少なく問い合わせる。上限に当たった時は、応答が示す時間だけ待つ
- **規約を読み直す**: 規約は変わる。足した後も、ときどき読み直す

## 入れ所

AniList の部品が入っているかどうかで、collector と画面の働きが切り替わる作りになっている。

- `backend/features.py` の `anilist_enabled()` は、`backend.adapters.anilist` というモジュールが読み込めて、環境変数 `TRIPTYCH_ANILIST` が `0` でない時だけ「使える」と答える
- 使える時、`backend/app.py` は `backend/api/anilist.py` の `router`（FastAPI の `APIRouter`）を登録し、`GET /api/health` の `features.anilist` を `true` にする
- 画面は起動した時と、設定で接続先やトークンを変えた時に `/api/health` を読み、`features.anilist` が `true` なら AniList の検索・同期・アニメ化の検知と、その設定と出典を出す（`src/lib/features.ts`）

足すのは次の2つのファイル。

| ファイル | 役目 |
|---|---|
| `backend/adapters/anilist.py` | AniList への問い合わせと、応答をこのアプリの形（`backend/dto.py` の型）に直す部分。間隔の制御とキャッシュもここで持つ |
| `backend/api/anilist.py` | 画面と検索から呼ばれる API の入り口（`router`）。パスは前置き（prefix）を付けず、下の表のとおりのフルのパスで持つ。検索（`backend/api/search.py`）は、このモジュールの `get_adapter()` が返すアダプターの `search`（題名で探す）と `media`（ID で1作を引く）を呼ぶ |

画面が呼ぶ API と、返す形:

| API | 返す形（`backend/dto.py`） | 呼ぶ所 |
|---|---|---|
| `GET /api/anilist/media/{id}` | `MediaDetailDTO`（次の話・放送の状態・表紙など） | 同期（`src/lib/sync/engine.ts`） |
| `GET /api/anilist/relations/{id}` | `RelationsDTO`（続編・原作・アニメ化などの関係） | アニメ化の検知（`src/lib/sync/detect.ts`） |
| `GET /api/anilist/resolve-source?title=&kind=novel\|manga` | `SearchResult` の一覧（題名から原作の作品を探す） | アニメ化の検知 |
| `GET /api/anilist/detect?title=` | `DetectionCandidateDTO` の一覧（題名が合うアニメの候補） | アニメ化の検知 |
| `GET /api/search/anilist-origins/{id}` | アニメの原作の候補の一覧（形は `Search.svelte` が読む形に合わせる） | 検索（`src/routes/Search.svelte`） |

`?refresh=1` を受けたら、キャッシュを使わずに取り直す（画面は手動の同期でこれを付ける）。AniList に届かない時は、`backend/errors.py` の `record_adapter_error` で記録すると `/api/health` の `errors` に出る。画面は、失敗した API を同期のエラーとして設定画面に出す。

カタログ（`backend/catalog/__main__.py`）は、`backend.catalog.harvest.anilist` があれば AniList を取るデータ元に加える。上の「そのつどの照会だけにする」のとおり、このファイルは作らない。

足した後で一時的に切る時は、collector を `TRIPTYCH_ANILIST=0` で起動する。

## 足すと使える働き

- 検索でアニメを引く。AniList の作品の URL を入れて1作を直接引く。アニメから原作の候補を出す
- 同期で、アニメの次の話・放送開始日・放送の状態・表紙を取る。しょぼいカレンダーも足していれば（[syoboi.md](syoboi.md)）、放送が終わった期にはしょぼいカレンダーへの問い合わせを省く
- アニメ化の検知（追っているアニメの続編、原作から辿るアニメ化、題名が合うアニメ）
- 設定の、AniList の同期の切り替え、検知の欄、出典の AniList

カタログの表紙・作品の結び付き・放送中の絞り込み・人気順と、作品の画面のスタッフ・声優・公式サイト・関連作品・Wikipedia の説明、Home の「今期の放送中」は、カタログに AniList を一括で取り込むことが前提の働きなので、そのつどの照会だけでは戻らない。
