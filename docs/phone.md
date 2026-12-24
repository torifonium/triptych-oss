# スマホから見る

スマホのブラウザで、Mac で動いている collector のアドレスを開く。画面も API も collector が出すので、スマホ側に入れるものは無い。

- スマホのデータ（作品・印・予定）はスマホのブラウザの中に置かれ、Mac のブラウザのデータとは別になる。自動ではそろわない。片方からもう片方へ移す時は書き出しと読み込みを使う（[backup.md](backup.md)）
- スマホで同期すると、スマホのブラウザが collector を通して各データ元に問い合わせる。カタログは Mac の collector にあるものを使う

## スマホから collector に届くようにする

collector は既定で `127.0.0.1`（その Mac の中だけ）で待つので、そのままではスマホから届かない。届かせる道は2つある。

- **同じ LAN**: Mac とスマホを同じ Wi-Fi などにつなぐ
- **Tailscale のような VPN**: Mac とスマホを同じ仮想の私設ネットワーク（Tailscale では tailnet と呼ぶ）に入れる。家の外からも届き、通信は暗号化される

どちらの道でも、`127.0.0.1` の外で待たせる時は、必ずトークン（`TRIPTYCH_TOKEN`。collector が API を使わせる相手を見分けるための合言葉の文字列）を付ける。トークンが無い間、API は Mac の中から（`localhost`・`*.localhost`・`127.0.0.1` で開いた画面と、端末からの呼び出し）しか使えず、ほかの機器には 403 を返す。

### 1. トークンを作る

推測されにくい長い文字列なら何でもよい。たとえば次のコマンドで作れる。

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

### 2. collector を外向きに起動する

`TRIPTYCH_HOST=0.0.0.0` は Mac のすべてのネットワークで待つ指定。1つのネットワークだけに絞りたい時は、そのネットワークでの Mac のアドレス（Tailscale ならアプリに出るアドレス）を入れる。

常駐させる（[always-on.md](always-on.md)）なら、`install` の時にアドレスとトークンを付ける。入れ直す時も同じものを付ける。

```bash
TRIPTYCH_HOST=0.0.0.0 TRIPTYCH_TOKEN='<1で作ったトークン>' scripts/launchd.sh install
```

常駐させないなら、collector をモジュールとして起動する。止めるまでターミナルを占有し、Mac を再起動したら自分で起動し直す。週1のカタログの更新も走らないので、設定画面の「差分更新を実行」を自分で押す（[catalog.md](catalog.md)）。常駐させている時は、同じポートを使うので先に `scripts/launchd.sh uninstall` で外す。

```bash
TRIPTYCH_HOST=0.0.0.0 TRIPTYCH_PORT=18000 TRIPTYCH_TOKEN='<1で作ったトークン>' .venv/bin/python -m backend.app
```

- macOS のファイアウォールを有効にしていると、Python への接続を受け入れるか聞かれることがある
- Mac のブラウザで開く時も、設定にトークンを入れる（下の 3 と同じ）

### 3. スマホで開く（Android の Chrome の例）

1. Chrome で `http://<Mac のアドレス>:18000` を開く
2. 下のタブの SETTINGS を開き、「collector 接続」の「Bearer トークン」に1で作ったトークンを入れて「保存」を押す。「接続先 URL」は空欄のままにする（空欄なら、開いているアドレスの collector につなぐ）
3. Chrome のメニュー（右上の︙）から「ホーム画面に追加」を選ぶ。https で開いている時は「アプリをインストール」も出る

## http で開いた時にできないこと

ブラウザは、`localhost` 以外の http のアドレスを安全な接続とみなさない。`http://<Mac のアドレス>:18000` で開いた時は次のことができない。

- Service Worker（画面をブラウザに保存しておく仕組み）が働かない。Mac が眠っている時や collector が止まっている時は、画面そのものが開けない
- アプリとしてのインストールができない。「ホーム画面に追加」で置かれるのは、Chrome のタブで開くショートカット
- データの永続化（容量が足りない時もブラウザがデータを消さないようにする約束）を頼めない。設定の「ストレージ」の欄も出ない。こまめに書き出しておく（[backup.md](backup.md)）
- トークンも中身も暗号化されずに流れる。Tailscale のように通信を暗号化する道か、信頼できる家の LAN の中だけで使う。公衆の Wi-Fi で `0.0.0.0` で待たせない

## https で開く

https で開ければ、上の制限は無くなる。triptych 自体は https を出さないので、https を受けて collector に渡す仕組みを手前に置く。

一つの手は Tailscale の Serve（tailnet の中だけに、Mac の中のサーバーを https で出す機能。インターネットに出す Funnel とは別）。Serve で `http://127.0.0.1:18000` を出せば、常駐させた collector をそのまま使える。設定は Tailscale の説明書に従う（このリポジトリには、その設定も手順の確認も入っていない）。

- Serve で出す時も、`install` の時に `TRIPTYCH_TOKEN` を付ける（collector は `127.0.0.1` に置いたままでよい）。トークン無しのままだと、画面は開くが API は 403 になる
- アドレスは Serve が出す https のアドレスになる。データは開くアドレスごとに別なので、http で使っていたデータは書き出して、https のアドレスで読み込む
