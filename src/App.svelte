<script lang="ts">
  import { onMount } from 'svelte'
  import {
    BookOpen,
    CalendarDays,
    CircleQuestionMark,
    House,
    Library as LibraryIcon,
    Search as SearchIcon,
    Settings as SettingsIcon,
    type LucideIcon,
  } from '@lucide/svelte'
  import { route, initRouter, navigate } from './lib/router.svelte'
  import Home from './routes/Home.svelte'
  import Library from './routes/Library.svelte'
  import WorkDetail from './routes/WorkDetail.svelte'
  import Calendar from './routes/Calendar.svelte'
  import Settings from './routes/Settings.svelte'
  import Search from './routes/Search.svelte'
  import Catalog from './routes/Catalog.svelte'
  import Season from './routes/Season.svelte'
  import CatalogDetail from './routes/CatalogDetail.svelte'
  import { maybeAutoSync, type SyncErrors } from './lib/sync/engine'
  import { beginSync, completeSync, failSync, restoreSync, syncStatus } from './lib/sync/status.svelte'
  import { autoSyncPlan, isAutoSyncDue, preferences, startRedirect, type AutoSyncMode } from './lib/preferences'
  import { setTimeNotation } from './lib/dates'
  import { subscribeFeatures, waitForFeatures, type Features } from './lib/features'
  import { GUIDE_IDS, guideFor, type GuideId } from './lib/guide'
  import { loadWatchState, watchState } from './lib/watch/state.svelte'
  import { loadStations } from './lib/stations.svelte'
  import { keepCovers } from './lib/cover-cache'
  import { liveQuery } from 'dexie'
  import { db, type Edition, type Release } from './lib/db/schema'
  import { listEditions, listReleases } from './lib/db/store'
  import { fillWorksFromCatalog } from './lib/catalog/origin-backfill'
  import { onAirCount } from './lib/components/home-view'
  import OnAirLamp from './lib/components/OnAirLamp.svelte'
  import GuidePanel from './lib/components/GuidePanel.svelte'
  import FavoritesRail from './lib/components/FavoritesRail.svelte'
  import WatchBell from './lib/components/WatchBell.svelte'
  import { initStoragePersistence, shouldPromptAddToHomeScreen } from './lib/pwa'

  // ハッシュの無い起動（ホーム画面のアイコンなど）だけ、設定の「起動時に開く画面」へ
  initRouter(startRedirect(window.location.hash, preferences.get('startScreen')))

  // ベルに入るのは「絶対見る」の知らせだけ。AniList を使わない公開版には付けられる作品が無いので出さない
  let features = $state<Features>({ anilist: true, syoboi: true })
  $effect(() => subscribeFeatures((f) => (features = f)))

  // 画面の説明: はじめて開いた画面で出し、閉じる・飛ばすともう出さない。「?」ではいつでも開ける
  const guide = $derived(guideFor(route, features))
  let guidesSeen = $state(preferences.get('guidesSeen'))
  let guideReopened = $state<GuideId | null>(null)
  const guideOpen = $derived(guideReopened === guide.id || !guidesSeen.includes(guide.id))
  $effect(() => {
    void guide.id
    guideReopened = null
  })

  function closeGuide(ids: readonly GuideId[]) {
    guideReopened = null
    guidesSeen = [...new Set([...guidesSeen, ...ids])]
    preferences.set('guidesSeen', guidesSeen)
  }

  function toggleGuide() {
    if (guideOpen) return closeGuide([guide.id])
    guideReopened = guide.id
    window.scrollTo(0, 0)
  }

  const A2HS_DISMISSED_KEY = 'triptych:a2hs-dismissed'
  let showA2HSBanner = $state(false)

  function dismissA2HSBanner() {
    showA2HSBanner = false
    try {
      localStorage.setItem(A2HS_DISMISSED_KEY, '1')
    } catch {
      // localStorage不可の環境ではバナーを閉じるのみ（記憶はできない）
    }
  }

  onMount(async () => {
    try {
      const storageMeta = await initStoragePersistence()
      const dismissed = localStorage.getItem(A2HS_DISMISSED_KEY) === '1'
      showA2HSBanner = !dismissed && shouldPromptAddToHomeScreen(storageMeta)
    } catch {
      // ストレージ判定に失敗してもアプリ本体は継続動作させる
    }

    // 同期（時間がかかる）を待たずに走らせる。Work の origin・catalogId と、表紙の無い文庫・漫画にだけ書く（同期はアニメの表紙だけ。表紙は空の時だけトランザクションで入れる）
    void backfillOrigins()
    void loadStations()
    await restoreLastSync()
    // 自動同期の前に collector の機能（AniList の有無）を知る。まだ起動中なら待ち、つながったら「やること」も読み直す。つながらなくても有効のまま進む
    if (await waitForFeatures()) {
      void loadWatchState()
      void loadStations()
    }
    if (autoSyncPlan(preferences.get('autoSync')).onLaunch) await autoSync()
    launched = true
  })

  // 作品の控え（カタログの作品 ID・原作の媒体）を今のカタログに合わせ、表紙の無い文庫・漫画を原作側の表紙で埋める（アニメの絵を代わりにしない）。開いている画面には次に開いた時から効く
  async function backfillOrigins() {
    try {
      await fillWorksFromCatalog()
    } catch {
      // 表紙の手がかりだけなので、読めなくても本体は動かす
    }
  }

  // 自動同期を最後に試みた時刻。全ソース失敗で最終同期が進まなくても、1時間ごとより頻繁には試さない
  let lastAutoAttempt: number | null = null

  /** only: 足したばかりの Edition。無ければ全部（前回から1時間以内なら飛ばす）。 */
  async function autoSync(only?: string[]) {
    if (syncStatus.running) return
    if (!only) lastAutoAttempt = Date.now()
    beginSync()
    try {
      const result = await maybeAutoSync({ only })
      // 全ソース失敗・スロットルでスキップした時も、result.lastSyncAt は前回の同期時刻のまま返る
      let lastSyncAt = result.lastSyncAt
      if (!lastSyncAt) {
        const metaEntry = await db.meta.get('sync')
        lastSyncAt = (metaEntry?.value as { lastSyncAt?: string } | undefined)?.lastSyncAt
      }
      if (lastSyncAt) {
        completeSync(lastSyncAt, result.errors)
      } else {
        failSync(result.errors)
      }
    } catch {
      failSync({})
    }
  }

  // 足した作品の予定は、次の同期を待たずにその場で取りに行く（起動時の同期が終わってから。手動のみの時は行かない）。
  // 足す場所は検索・カタログ・作品の画面などに分かれているので、できた Edition をここで見つける。読み込んだ控えの Edition は作った日時が古いので入らない
  let launched = $state(false)
  let added = $state<string[]>([])
  onMount(() => {
    const openedAt = new Date().toISOString()
    const seen = new Set<string>()
    const sub = liveQuery(() => listEditions()).subscribe((editions) => {
      const fresh = editions.filter((e) => e.createdAt >= openedAt && !seen.has(e.id)).map((e) => e.id)
      if (fresh.length === 0) return
      fresh.forEach((id) => seen.add(id))
      added = [...added, ...fresh]
    })
    return () => sub.unsubscribe()
  })
  $effect(() => {
    if (!launched || syncStatus.running || added.length === 0 || autoSyncMode === 'manual') return
    const only = $state.snapshot(added)
    added = []
    void autoSync(only)
  })

  /** 前回の同期の時刻とエラーを出す（つながるのを待つ間と、手動のみの時）。 */
  async function restoreLastSync() {
    try {
      const value = (await db.meta.get('sync'))?.value as { lastSyncAt?: string; lastSyncErrors?: SyncErrors } | undefined
      restoreSync(value?.lastSyncAt ?? null, value?.lastSyncErrors ?? {})
    } catch {
      // 表示だけなので、読めなくても本体は動かす
    }
  }

  // 「1時間ごと」: 開いている間（画面が見えている時）だけ、1分ごとに期限を見て同期する。設定の変更はその場で効かせる
  const AUTO_SYNC_CHECK_MS = 60_000
  let autoSyncMode = $state<AutoSyncMode>(preferences.get('autoSync'))
  // 描き直しのきっかけに使う（{#key} で画面を作り直す）
  const initialTimeNotation = preferences.get('timeNotation')
  setTimeNotation(initialTimeNotation)
  let timeNotation = $state(initialTimeNotation)
  onMount(() =>
    preferences.subscribe((prefs) => {
      autoSyncMode = prefs.autoSync
      // 深夜の時刻の書き方は dates.ts の表示だけに効く。変わったら画面を描き直す
      if (prefs.timeNotation !== timeNotation) {
        setTimeNotation(prefs.timeNotation)
        timeNotation = prefs.timeNotation
      }
    }),
  )

  $effect(() => {
    const { repeatMs } = autoSyncPlan(autoSyncMode)
    if (repeatMs === null) return
    const check = () => {
      if (document.visibilityState === 'hidden') return
      const now = Date.now()
      if (!isAutoSyncDue(syncStatus.lastSyncAt, now, repeatMs)) return
      if (lastAutoAttempt !== null && now - lastAutoAttempt < repeatMs) return
      void autoSync()
    }
    const id = setInterval(check, AUTO_SYNC_CHECK_MS)
    document.addEventListener('visibilitychange', check)
    return () => {
      clearInterval(id)
      document.removeEventListener('visibilitychange', check)
    }
  })

  // つながらずに終わった同期は、つながったらやり直す（オフラインで足した作品の予定もここで入る）。手動のみの時は行かない
  const RECONNECT_CHECK_MS = 5 * 60_000
  const unreached = $derived(Object.values(syncStatus.errors).some((e) => e?.unreachable))
  $effect(() => {
    if (!unreached || autoSyncMode === 'manual') return
    const retry = () => void autoSync()
    // online が来ない回線（Wi-Fi はつながっていてインターネットに出られない）もあるので、時計でも見る
    const id = setInterval(retry, RECONNECT_CHECK_MS)
    window.addEventListener('online', retry)
    return () => {
      clearInterval(id)
      window.removeEventListener('online', retry)
    }
  })

  // 追っている作品の表紙を、つながっている間に取っておく（オフラインでも出すため）。同期と「絶対見る」の読み込みのたびに足りない分だけ
  let keeping = false
  $effect(() => {
    const urls = [...headerEditions.map((e) => e.coverUrl), ...watchState.items.map((i) => i.cover)]
    if (keeping || unreached || urls.length === 0) return
    keeping = true
    void keepCovers(urls)
      .catch(() => {}) // 保存できないブラウザでは今までどおり
      .finally(() => (keeping = false))
  })

  // ヘッダーの ON AIR n。同期の前後と画面の移動で読み直し、放送日の切り替わり（朝5時）は時計で拾う
  let headerReleases = $state<Release[]>([])
  let headerEditions = $state<Edition[]>([])
  let clock = $state(new Date())
  const onAir = $derived(onAirCount(headerReleases, new Map(headerEditions.map((e) => [e.id, e])), clock))

  async function loadOnAir() {
    try {
      const [releases, editions] = await Promise.all([listReleases(), listEditions()])
      headerReleases = releases
      headerEditions = editions
      clock = new Date()
    } catch {
      // ヘッダーの表示だけなので、読めなくても本体は動かす
    }
  }

  $effect(() => {
    void route.name
    void route.params.id
    void syncStatus.running
    void loadOnAir()
  })

  $effect(() => {
    const id = setInterval(() => (clock = new Date()), 60_000)
    return () => clearInterval(id)
  })

  // Work 詳細は Library の作品なので LIBRARY を今いる所として示す
  const navName = $derived(route.name === 'work' ? 'library' : route.name === 'season' ? 'catalog' : route.name);

  const navItems: { label: string; path: string; name: typeof route.name; icon: LucideIcon }[] = [
    { label: 'HOME', path: '#/', name: 'home', icon: House },
    { label: '検索', path: '#/search', name: 'search', icon: SearchIcon },
    { label: 'LIBRARY', path: '#/library', name: 'library', icon: LibraryIcon },
    { label: 'CATALOG', path: '#/catalog', name: 'catalog', icon: BookOpen },
    { label: 'CALENDAR', path: '#/calendar', name: 'calendar', icon: CalendarDays },
    { label: 'SETTINGS', path: '#/settings', name: 'settings', icon: SettingsIcon },
  ]
</script>

<div class="app-shell flex min-h-svh flex-col" style="background: var(--bg); color: var(--fg);">
  <header class="app-header sticky top-0 z-50" style="border-bottom: 1px solid var(--fg); background: var(--bg);">
    <div class="app-header-inner flex items-center gap-2.5 px-4 py-3">
      <a href="#/" class="brand" aria-label="triptych ホーム">
        <span aria-hidden="true" style="width: 15px; height: 15px; background: var(--fg); display: inline-block;"></span>
        <span class="text-sm font-bold" style="letter-spacing: 0.18em;">triptych</span>
      </a>
      <!-- PC 幅だけの上部タブ（スマホは下のタブ） -->
      <nav class="top-nav" aria-label="メインナビゲーション">
        {#each navItems as item (item.path)}
          {@const active = navName === item.name}
          <button
            type="button"
            class="top-nav-item"
            class:active
            aria-current={active ? 'page' : undefined}
            onclick={() => navigate(item.path)}
          >
            <item.icon size={15} strokeWidth={active ? 2.25 : 1.75} aria-hidden="true" />
            <span class="hi-underline" class:active>{item.label}</span>
          </button>
        {/each}
      </nav>
      <div class="header-tools">
        {#if onAir > 0}
          <a href="#/" class="onair-link" aria-label={`今日放送・配信のある作品 ${onAir}`}>
            <OnAirLamp label={`ON AIR ${onAir}`} />
          </a>
        {/if}
        {#if features.anilist}<WatchBell />{/if}
        <button
          type="button"
          class="help btn btn-icon btn-quiet"
          aria-label="この画面の説明"
          title="この画面の説明"
          aria-expanded={guideOpen}
          aria-controls="screen-guide"
          onclick={toggleGuide}
        >
          <CircleQuestionMark size={18} strokeWidth={1.75} aria-hidden="true" />
        </button>
      </div>
    </div>
  </header>

  {#if showA2HSBanner}
    <div
      class="a2hs flex items-center gap-3 px-4 py-2 text-xs"
      style="border-bottom: 1px solid var(--line); background: var(--hi-soft); color: var(--fg);"
    >
      <span class="flex-1">
        ホーム画面に追加すると、データが消えにくくなります（共有ボタン→「ホーム画面に追加」）
      </span>
      <button
        type="button"
        class="shrink-0 text-[10px] tracking-wide underline"
        style="color: var(--muted);"
        onclick={dismissA2HSBanner}
      >
        閉じる
      </button>
    </div>
  {/if}

  <div class="app-body">
  <main class="app-main flex-1 overflow-y-auto">
    {#if guideOpen}
      {#key guide.id}
        <GuidePanel
          {guide}
          canSkip={GUIDE_IDS.some((id) => id !== guide.id && !guidesSeen.includes(id))}
          onclose={() => closeGuide([guide.id])}
          onskip={() => closeGuide(GUIDE_IDS)}
        />
      {/key}
    {/if}
    {#key timeNotation}
    {#if route.name === 'home'}
      <Home />
    {:else if route.name === 'library'}
      <Library />
    {:else if route.name === 'work'}
      <WorkDetail id={route.params.id ?? ''} />
    {:else if route.name === 'calendar'}
      <Calendar />
    {:else if route.name === 'settings'}
      <Settings />
    {:else if route.name === 'search'}
      <Search />
    {:else if route.name === 'catalog'}
      {#if route.params.id}
        <CatalogDetail id={route.params.id} />
      {:else}
        <Catalog />
      {/if}
    {:else if route.name === 'season'}
      <Season />
    {/if}
    {/key}
  </main>
  <div class="side"><FavoritesRail now={clock} /></div>
  </div>

  <nav
    class="bottom-nav fixed bottom-0 left-0 right-0"
    style="border-top: 1px solid var(--line); background: var(--bg); padding-bottom: env(safe-area-inset-bottom);"
    aria-label="メインナビゲーション"
  >
    {#each navItems as item (item.path)}
      {@const active = navName === item.name}
      <button
        type="button"
        class="bottom-nav-item"
        class:active
        aria-current={active ? 'page' : undefined}
        onclick={() => navigate(item.path)}
      >
        <item.icon size={18} strokeWidth={active ? 2.25 : 1.75} aria-hidden="true" />
        <span class="hi-underline" class:active>{item.label}</span>
      </button>
    {/each}
  </nav>
</div>

<style>
  /* スマホは 480px の1列＋下のタブ。PC（64rem 以上）は全幅＋上部タブ */
  .app-shell,
  .bottom-nav {
    max-width: 480px;
    margin: 0 auto;
  }
  .app-main {
    padding-bottom: calc(4.5rem + env(safe-area-inset-bottom));
  }
  .app-body {
    flex: 1;
    min-width: 0;
  }
  .side {
    display: none;
  }
  .brand {
    display: inline-flex;
    align-items: center;
    gap: 0.625rem;
    color: inherit;
    text-decoration: none;
  }
  .top-nav {
    display: none;
  }
  .header-tools {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    margin-left: auto;
  }
  .help {
    margin-block: -13px; /* 46px のボタンでもヘッダーを太らせない（ベルと同じ） */
    color: var(--fg);
  }
  .onair-link {
    display: inline-flex;
    align-items: center;
    padding: 0.25rem 0;
  }

  @media (min-width: 64rem) {
    .app-shell {
      max-width: none;
    }
    .bottom-nav,
    .a2hs {
      display: none;
    }
    /* main をスクロール枠にしない（詳細画面の左の表紙列の sticky がページのスクロールに付いてくるように） */
    .app-main {
      overflow: visible;
      padding-bottom: 3rem;
    }
    .app-header-inner {
      max-width: 1200px;
      margin: 0 auto;
      padding: 1rem 3rem;
      gap: 2.5rem;
    }
    .top-nav {
      display: flex;
      align-items: center;
      gap: 1.75rem;
    }
    .top-nav-item {
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      padding: 0.25rem 0;
      font-size: 0.75rem;
      font-weight: 500;
      letter-spacing: 0.06em;
      color: var(--muted);
      transition: color 0.2s ease;
    }
    .top-nav-item:hover,
    .top-nav-item.active {
      color: var(--fg);
    }
    .top-nav-item:focus-visible {
      outline: 2px solid var(--fg);
      outline-offset: 4px;
    }
  }
  /* 横に余裕のある幅（80rem 以上）は右にお気に入りを常に出す。ヘッダーも同じ幅にそろえる */
  @media (min-width: 80rem) {
    .app-body,
    .app-header-inner {
      width: 100%;
      max-width: calc(1200px + 18rem);
      margin: 0 auto;
    }
    .app-header-inner {
      padding-right: 1.5rem;
    }
    .app-body {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 18rem;
    }
    .side {
      display: block;
      position: sticky;
      top: 4rem;
      align-self: start;
      max-height: calc(100svh - 4rem);
      overflow-y: auto;
      scrollbar-width: thin;
      padding: 2.5rem 1.5rem 2rem 0;
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .top-nav-item {
      transition: none;
    }
  }
</style>
