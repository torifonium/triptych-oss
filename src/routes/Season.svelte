<script lang="ts">
  import { ArrowLeft, BellRing, Bookmark, CalendarClock, Check, Clapperboard, ExternalLink, Gift, Play, TriangleAlert } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import { mainStaff, mainVoices, peopleOf } from '../lib/catalog/about';
  import { BUILD_COMMAND, describeWorkLoadError, fetchCatalogWork, fetchFilms, fetchSeason, type WorkLoadFailure } from '../lib/catalog/api';
  import {
    UNDECIDED,
    broadcastLine,
    groupByStart,
    manualDate,
    seasonFor,
    seasonLabel,
    sortByPopularity,
    sourceMaterialLabel,
    splitVideos,
    seasonEditions,
  } from '../lib/catalog/season';
  import { genreLabels } from '../lib/catalog/genres';
  import type { SeasonItem, SeasonVideo } from '../lib/catalog/types';
  import { MEDIA_TYPE_LABELS } from '../lib/components/labels';
  import ClampText from '../lib/components/ClampText.svelte';
  import Cover from '../lib/components/Cover.svelte';
  import FilmTickets from '../lib/components/FilmTickets.svelte';
  import FirstEpisodeLines from '../lib/components/FirstEpisodeLines.svelte';
  import MarkButtons from '../lib/components/MarkButtons.svelte';
  import { todayJst } from '../lib/dates';
  import { listEditions } from '../lib/db/store';
  import {
    clearEditions,
    editionsRecords,
    faceEditions,
    faceMark,
    markFace,
    markLabel,
    type Mark,
    type MediaFace,
  } from '../lib/marks';
  import type { Edition } from '../lib/db/schema';
  import { replaceQuery, route } from '../lib/router.svelte';
  import WatchToggle from '../lib/components/WatchToggle.svelte';
  import { addWatch, fetchWatch, removeWatch, reserveStatus } from '../lib/watch/api';
  import { loadWatchState } from '../lib/watch/state.svelte';
  import { stationState } from '../lib/stations.svelte';
  import type { TicketMark, WatchItem } from '../lib/watch/types';

  // films: 期で分けず、これから公開されるアニメ映画の全部（前売り券つき）
  const when = $derived<'next' | 'after' | 'films'>(route.query.when === 'after' || route.query.when === 'films' ? route.query.when : 'next');
  const sort = $derived<'start' | 'popular'>(route.query.sort === 'popular' ? 'popular' : 'start');
  const ref = $derived(seasonFor(todayJst(), when === 'after' ? 'after' : 'next'));

  let page = $state<{ items: SeasonItem[]; collectedAt: string | null; notAuto: number } | null>(null);
  let loading = $state(true);
  let failure = $state<WorkLoadFailure | null>(null);
  let editions = $state<Edition[]>([]);
  // 再生中の映像（押すまで YouTube は読み込まない）。キーは `${entryId}/${videoId}`
  let playing = $state<Record<string, boolean>>({});
  let busyId = $state<string | null>(null);
  let message = $state('');

  // 絶対見るだけに絞る（チェックリストとして使う）。ページの中だけの切り替え
  let onlyWatch = $state(false);
  let onlyInterested = $state(false);
  const today = todayJst();
  let onlyBonus = $state(false);
  const hasBonus = (item: SeasonItem) => (item.tickets ?? []).some((t) => t.hasBonus);
  const bonusCount = $derived(page ? page.items.filter(hasBonus).length : 0);
  const shown = $derived(
    page ? page.items.filter((i) => (!onlyWatch || watchItems.has(i.entryId)) && (!onlyInterested || markOf(i) === 'plan') && (when !== 'films' || !onlyBonus || hasBonus(i))) : [],
  );
  const watchCount = $derived(page ? page.items.filter((i) => watchItems.has(i.entryId)).length : 0);
  const interestedCount = $derived(page ? page.items.filter((i) => markOf(i) === 'plan').length : 0);
  const openCount = $derived(
    page
      ? page.items.filter((i) => watchItems.has(i.entryId) && reserveStatus(i.reserveFrom ?? null, firstOf(i), today, watchItems.get(i.entryId) ?? null)?.kind === 'open').length
      : 0,
  );
  const groups = $derived(sort === 'popular' ? [{ heading: '', items: sortByPopularity(shown) }] : groupByStart(shown));

  /** 予約のしめきりにする初回：AniList の次の放送、無ければ日の精度の開始日。 */
  function firstOf(item: SeasonItem): { date: string; time: string | null } | null {
    if (item.broadcast?.date) return { date: item.broadcast.date, time: item.broadcast.time };
    return item.startPrecision === 'day' && item.startDate ? { date: item.startDate, time: null } : null;
  }

  function setQuery(patch: { when?: string; sort?: string }) {
    replaceQuery({ when, sort, ...patch })
  }

  let seq = 0;
  $effect(() => {
    const target = ref;
    const films = when === 'films';
    const mine = ++seq;
    loading = true;
    failure = null;
    page = null;
    (films ? fetchFilms().then((p) => ({ items: p.items, collectedAt: p.ticketsAt, notAuto: 0 })) : fetchSeason(target))
      .then((p) => {
        if (mine === seq) page = p;
      })
      .catch((err: unknown) => {
        if (mine !== seq) return;
        const f = describeWorkLoadError(err);
        failure = f.kind === 'not-built' ? f : { ...f, title: films ? '公開予定の映画を取得できませんでした' : '来期のアニメを取得できませんでした', message: f.kind === 'not-found' ? 'collector が古い可能性があります。' : f.message };
      })
      .finally(() => {
        if (mine === seq) loading = false;
      });
  });

  async function loadMarks() {
    try {
      editions = await listEditions();
    } catch {
      editions = []; // 印が出ないだけ
    }
  }
  onMount(loadMarks);

  // 絶対見る（collector）。読めなくても来期のページは使える
  type Watched = { reservedAt: string | null; marks: Record<string, TicketMark | null> };
  const watchedOf = (item: WatchItem): Watched => ({
    reservedAt: item.reservedAt ?? null,
    marks: Object.fromEntries((item.tickets ?? []).map((t) => [t.id, t.mark])),
  });
  let watchItems = $state<Map<string, Watched>>(new Map());
  let watchBusyId = $state<string | null>(null);
  onMount(async () => {
    try {
      watchItems = new Map((await fetchWatch()).items.map((i) => [i.entryId, watchedOf(i)]));
    } catch {
      // 切り替えは押した時にエラーを出す
    }
  });

  async function toggleWatch(item: SeasonItem, next: boolean) {
    if (watchBusyId) return;
    watchBusyId = item.entryId;
    message = '';
    try {
      const map = new Map(watchItems);
      if (next) map.set(item.entryId, watchedOf(await addWatch(item.entryId)));
      else {
        await removeWatch(item.entryId);
        map.delete(item.entryId);
      }
      watchItems = map;
      void loadWatchState(); // ベルと横のお気に入りにもすぐ出す
      message = next
        ? item.format === 'MOVIE'
          ? `「${item.title}」を絶対見るにしました。特典つきの前売り券の発売と、座席を予約できる日を、ホームとベルと Mac の通知で知らせます`
          : `「${item.title}」を絶対見るにしました。予約できる日と、最終話のあとの連続録画の片付けを、ホームとベルと Mac の通知で知らせます`
        : `「${item.title}」の絶対見るを外しました`;
    } catch {
      message = '絶対見るを切り替えられませんでした。collector につながっているか確かめて、もう一度押してください';
    } finally {
      watchBusyId = null;
    }
  }

  function markOf(item: SeasonItem): Mark | null {
    return faceMark(seasonEditions(item.entryId, editions));
  }

  async function changeMark(item: SeasonItem, next: Mark | null) {
    if (!item.clusterId || busyId) return;
    busyId = item.entryId;
    message = '';
    const media = MEDIA_TYPE_LABELS.anime;
    try {
      const detail = await fetchCatalogWork(item.clusterId);
      const entry = detail.entries.find((e) => e.id === item.entryId);
      if (!entry) throw new Error('season entry not in the work');
      const face: MediaFace = { mediaType: 'anime', entries: [entry] }; // 作品の代表の期ではなく、このカードの期
      if (next === null) {
        const ids = faceEditions(face, await listEditions()).map((e) => e.id);
        const records = await editionsRecords(ids);
        if (records.length > 0 && !confirm(`${media}を Library から外します。${records.join('・')}も消えます。`)) return;
        await clearEditions(ids);
        message = `「${item.title}」の印を外しました`;
      } else {
        await markFace(detail, face, next);
        message = `「${item.title}」を「${markLabel(next, 'anime')}」にしました`;
      }
      await loadMarks();
    } catch {
      message = '印を付けられませんでした。もう一度押してください';
    } finally {
      busyId = null;
    }
  }

  // 押したボタンが iframe に替わるので、キーボードの位置を iframe に移す（body に落とさない）
  const focusOnMount = (el: HTMLElement) => el.focus();

  /** 「監督 ○○ · シリーズ構成 ○○」と「声優 ○○・○○」（分かっている作品だけ） */
  function people(item: SeasonItem): string[] {
    const staff = mainStaff(item.staff ?? []).slice(0, 3).map(([role, names]) => `${role} ${peopleOf(names).join('、')}`);
    const voices = mainVoices(item.cast ?? []);
    return [staff.join(' · '), voices.length > 0 ? `声優 ${voices.join('・')}` : ''].filter(Boolean);
  }

  const videoName = (v: SeasonVideo) => v.title ?? (v.kind === 'PV' ? 'PV' : v.kind);
</script>

{#snippet strip(item: SeasonItem, videos: SeasonVideo[])}
  <ul class="strip">
    {#each videos as v (v.id)}
      {@const key = `${item.entryId}/${v.id}`}
      <li class="clip" class:on={playing[key]}>
        {#if playing[key]}
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${encodeURIComponent(v.id)}?autoplay=1`}
            title={videoName(v)}
            allow="autoplay; encrypted-media; picture-in-picture"
            allowfullscreen
            use:focusOnMount
          ></iframe>
        {:else}
          <button type="button" class="thumb" aria-label={videoName(v)} onclick={() => (playing[key] = true)}>
            <img src={`https://i.ytimg.com/vi/${encodeURIComponent(v.id)}/mqdefault.jpg`} alt="" loading="lazy" decoding="async" onerror={(e) => ((e.currentTarget as HTMLImageElement).style.visibility = 'hidden')} />
            <span class="play" aria-hidden="true"><Play size={18} fill="currentColor" /></span>
          </button>
        {/if}
        <p class="clip-name">{videoName(v)}</p>
      </li>
    {/each}
  </ul>
{/snippet}

<section class="page flex flex-col gap-3">
  <a href="#/catalog" class="type-label inline-flex items-center gap-1 self-start" style="padding: 0.25rem 0;" aria-label="カタログへ戻る"
    ><ArrowLeft size={12} aria-hidden="true" />カタログ</a
  >
  <h1 class="page-title" style="margin-bottom: 0.4rem;">
    {#if when === 'films'}公開予定の映画{:else}来期のアニメ<span class="type-label" style="margin-left: 0.8em;">{seasonLabel(ref)}</span>{/if}
  </h1>

  <div class="controls">
    <div class="chips" role="group" aria-label="期">
      <button type="button" class="btn btn-chip" aria-pressed={when === 'next'} onclick={() => setQuery({ when: 'next' })}><span>来期</span></button>
      <button type="button" class="btn btn-chip" aria-pressed={when === 'after'} onclick={() => setQuery({ when: 'after' })}><span>再来期</span></button>
      <button type="button" class="btn btn-chip" aria-pressed={when === 'films'} onclick={() => setQuery({ when: 'films' })}><Clapperboard size={14} aria-hidden="true" /><span>映画</span></button>
    </div>
    <div class="chips" role="group" aria-label="並び">
      <button type="button" class="btn btn-chip" aria-pressed={sort === 'start'} onclick={() => setQuery({ sort: 'start' })}><span>{when === 'films' ? '公開順' : '放送開始順'}</span></button>
      <button type="button" class="btn btn-chip" aria-pressed={sort === 'popular'} onclick={() => setQuery({ sort: 'popular' })}><span>人気順</span></button>
    </div>
    <div class="chips" role="group" aria-label="絞り込み">
      <button type="button" class="btn btn-chip" aria-pressed={onlyWatch} onclick={() => (onlyWatch = !onlyWatch)}>
        <BellRing size={14} aria-hidden="true" /><span>絶対見るだけ（{watchCount}）</span>
      </button>
      <button type="button" class="btn btn-chip" aria-pressed={onlyInterested} onclick={() => (onlyInterested = !onlyInterested)}>
        <Bookmark size={14} aria-hidden="true" /><span>気になるだけ（{interestedCount}）</span>
      </button>
      {#if when === 'films'}
        <button type="button" class="btn btn-chip" aria-pressed={onlyBonus} onclick={() => (onlyBonus = !onlyBonus)}>
          <Gift size={14} aria-hidden="true" /><span>前売り特典あり（{bonusCount}）</span>
        </button>
      {/if}
    </div>
  </div>
  {#if openCount > 0}
    <p class="text-xs" role="status"><CalendarClock size={13} aria-hidden="true" style="display: inline; vertical-align: -2px;" /> 絶対見るのうち {openCount} 作品が、いま予約できます</p>
  {/if}

  {#if failure}
    <div class="flex flex-col gap-2 p-3" style="border: 1px solid var(--fg);" role="status" data-testid={`season-${failure.kind}`}>
      <p class="text-sm font-bold">{failure.title}</p>
      <p class="text-xs" style="color: var(--muted);">{failure.message}</p>
      {#if failure.kind === 'not-built'}
        <code class="block px-2 py-1.5 text-xs" style="border: 1px solid var(--line); overflow-x: auto; white-space: nowrap; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;">{BUILD_COMMAND}</code>
      {/if}
    </div>
  {:else if loading || !page}
    <p class="text-center text-xs" style="color: var(--muted);" role="status">読み込み中…</p>
  {:else}
    {#if page.notAuto > 0}
      <div class="banner" role="note">
        <TriangleAlert size={16} aria-hidden="true" />
        <p class="text-xs">
          {page.notAuto} 作品は公式サイトから自動で PV を集められません。各作品の札を見て、必要なら公式サイトで確かめてください
        </p>
      </div>
    {/if}
    <p class="text-[11px]" style="color: var(--muted);" aria-live="polite">
      <span class="mono">{page.items.length}</span> 作品{#if page.collectedAt}
        · {when === 'films' ? '前売り券を見た日' : 'PV 収集'} <span class="mono">{manualDate(page.collectedAt)}</span>{/if}
      {#if when !== 'films' && page.items.some((i) => i.stations?.length)}
        · 局と番号は{stationState.info.area || '見る地域'}のもの（<a class="link" href="#/settings?at=tv">地域を変える</a>）{/if}
    </p>
    <p class="sr-only" role="status">{message}</p>
    {#if message}<p class="text-[11px]" style="color: var(--muted);" aria-hidden="true">{message}</p>{/if}

    {#if page.items.length === 0}
      <p class="py-6 text-center text-xs" style="color: var(--muted);">{when === 'films' ? '公開予定の映画' : 'この期のアニメ'}はまだカタログにありません</p>
    {:else if shown.length === 0}
      <p class="py-6 text-center text-xs" style="color: var(--muted);">{onlyWatch ? '絶対見るの作品はまだありません。カードの「絶対見る」を押すと、ここに集まります' : onlyInterested ? '気になるの作品はまだありません。カードの「気になる」を押すと、ここに集まります' : '特典つきの前売り券が出ている映画は、いまはありません'}</p>
    {/if}

    {#each groups as group (group.heading)}
      <div class="group">
        {#if group.heading}
          <h2 class="day" class:undecided={group.heading === UNDECIDED}>{group.heading}</h2>
        {/if}
        <div class="cards">
          {#each group.items as item (item.entryId)}
            {@const vids = splitVideos(item.videos)}
            {@const line = broadcastLine(item)}
            {@const first = firstOf(item)}
            {@const reserve = item.format === 'MOVIE' ? null : reserveStatus(item.reserveFrom ?? null, first, today, watchItems.get(item.entryId) ?? null)}
            {@const source = sourceMaterialLabel(item.sourceMaterial)}
            {@const genres = genreLabels(item.genres ?? [], item.tags ?? [], 5)}
            <article class="card">
              <div class="head">
                <Cover src={item.cover} title={item.title} mediaType="anime" size="s" />
                <div class="info">
                  <h3 class="text-sm font-medium" style="overflow-wrap: anywhere;">{item.title}</h3>
                  {#if reserve}
                    <!-- 予約の札。黄は「今日がしめきり」だけ、ほかは印と言葉で状態を出す -->
                    <p class="reserve {reserve.kind}" class:today={reserve.kind === 'open' && reserve.today} data-testid="reserve-line">
                      {#if reserve.kind === 'done'}<Check size={12} strokeWidth={2.5} aria-hidden="true" />
                      {:else if reserve.kind === 'past'}<TriangleAlert size={12} strokeWidth={2.25} aria-hidden="true" />
                      {:else}<CalendarClock size={12} aria-hidden="true" />{/if}
                      <span>{reserve.text}</span>
                    </p>
                  {/if}
                  {#if item.format !== 'MOVIE' && first}
                    <FirstEpisodeLines first={{ ...first, stations: item.stations ?? [], specials: item.specials ?? [] }} />
                  {:else if line}<p class="text-[11px] mono">{line}</p>{/if}
                  <p class="text-[11px]" style="color: var(--muted);">
                    {[item.studios.join('・'), source && `原作 ${source}`].filter(Boolean).join(' · ')}
                  </p>
                  {#if genres.length > 0}<p class="text-[11px]" style="color: var(--muted);">{genres.join('・')}</p>{/if}
                  {#if item.streaming.length > 0}
                    <p class="text-[11px]" style="color: var(--muted);">配信 {item.streaming.join('・')}</p>
                  {/if}
                  <p class="links text-[11px]">
                    {#if item.officialSite}
                      <a href={item.officialSite} target="_blank" rel="noopener noreferrer" class="link"
                        >公式サイト<ExternalLink size={11} aria-hidden="true" /><span class="sr-only">（新しいタブ）</span></a
                      >
                    {/if}
                    {#if item.x}
                      <a href={item.x} target="_blank" rel="noopener noreferrer" class="link"
                        >X（Twitter）<ExternalLink size={11} aria-hidden="true" /><span class="sr-only">（新しいタブ）</span></a
                      >
                    {/if}
                    {#if item.clusterId}
                      <a href={`#/catalog/${encodeURIComponent(item.clusterId)}`} class="link">作品の画面</a>
                    {/if}
                  </p>
                </div>
              </div>

              {#if item.intro}<ClampText text={item.intro} lines={3} />{/if}
              {#each people(item) as line (line)}
                <p class="text-[11px]" style="color: var(--muted); overflow-wrap: anywhere;">{line}</p>
              {/each}

              <div class="actions">
                {#if item.clusterId}
                  <div class="marks">
                    <MarkButtons mark={markOf(item)} mediaType="anime" busy={busyId === item.entryId} onchange={(next) => changeMark(item, next)} />
                  </div>
                {/if}
                <WatchToggle pressed={watchItems.has(item.entryId)} busy={watchBusyId === item.entryId} onchange={(next) => toggleWatch(item, next)} />
              </div>

              {#if item.tickets && item.tickets.length > 0}
                <FilmTickets tickets={item.tickets} marks={watchItems.get(item.entryId)?.marks} />
              {/if}

              {#if when !== 'films' && item.site && item.site.status !== 'ok'}
                <p class="notice text-[11px]">
                  自動では集められないサイト{#if manualDate(item.site.manualAt)}（手で集めた日 {manualDate(item.site.manualAt)}）{/if}
                </p>
              {/if}

              {#if vids.current.length > 0}
                {@render strip(item, vids.current)}
              {/if}
              {#if vids.earlier.length > 0}
                <details class="fold">
                  <summary>前の期・別作品の映像 {vids.earlier.length} 本</summary>
                  {@render strip(item, vids.earlier)}
                </details>
              {/if}
            </article>
          {/each}
        </div>
      </div>
    {/each}
  {/if}
</section>

<style>
  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 1.25rem;
  }
  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }
  .banner {
    display: flex;
    gap: 0.5rem;
    align-items: flex-start;
    padding: 0.75rem;
    border: 1px solid var(--fg);
    background: var(--hi-soft);
  }
  .banner :global(svg) {
    flex-shrink: 0;
    margin-top: 1px;
  }
  .day {
    margin: 0.5rem 0 0;
    padding-bottom: 0.3rem;
    font-size: 0.95rem;
    font-weight: 700;
    border-bottom: 1px solid var(--fg);
  }
  .day.undecided {
    color: var(--muted);
  }
  .cards {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
  }
  .card {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
    min-width: 0;
    padding: 0.8rem 0;
    border-bottom: 1px solid var(--line);
  }
  .head {
    display: flex;
    align-items: flex-start; /* 表紙を右の文の高さまで伸ばさない */
    gap: 0.75rem;
    min-width: 0;
  }
  .info {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    flex: 1;
    min-width: 0;
  }
  .actions {
    display: flex;
    gap: 0.5rem;
    align-items: stretch;
  }
  .marks {
    flex: 2 1 0;
    min-width: 0;
  }
  .links {
    display: flex;
    flex-wrap: wrap;
    gap: 0.25rem 1rem;
    margin-top: auto;
  }
  .link {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    min-height: 32px;
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .notice {
    padding: 0.35rem 0.6rem;
    border: 1px dashed var(--fg);
  }
  .strip {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.6rem 0.5rem;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .clip {
    min-width: 0;
  }
  .clip.on {
    grid-column: 1 / -1;
  }
  .clip-name {
    margin: 0.2rem 0 0;
    font-size: 11px;
    line-height: 1.4;
    color: var(--muted);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
    overflow-wrap: anywhere;
  }
  .thumb,
  .clip iframe {
    display: block;
    width: 100%;
    aspect-ratio: 16 / 9;
    border: 1px solid var(--line);
  }
  .clip iframe {
    background: #000;
  }
  .thumb {
    position: relative;
    overflow: hidden;
    padding: 0;
    cursor: pointer;
    background: var(--cover-ph);
  }
  .thumb img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    transition: transform 0.35s cubic-bezier(0.22, 1, 0.36, 1);
  }
  /* 再生ボタン: 押せる所を丸の札で示し、触れると弾むように大きくなる（UI Moments の Play の動きを参考に） */
  .play {
    position: absolute;
    inset: 0;
    margin: auto;
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    border-radius: 50%;
    background: var(--bg);
    color: var(--fg);
    border: 1px solid var(--fg);
    transition: transform 0.28s cubic-bezier(0.34, 1.56, 0.64, 1);
  }
  .thumb:hover .play,
  .thumb:focus-visible .play {
    transform: scale(1.12);
  }
  .thumb:hover img {
    transform: scale(1.04);
  }
  .thumb:active .play {
    transform: scale(0.94);
  }
  .thumb:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  @media (prefers-reduced-motion: reduce) {
    .thumb img,
    .play {
      transition: none;
    }
    .thumb:hover img,
    .thumb:hover .play,
    .thumb:focus-visible .play,
    .thumb:active .play {
      transform: none;
    }
  }
  @media (min-width: 64rem) {
    .cards {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0 2rem;
    }
    .strip {
      grid-template-columns: repeat(3, minmax(0, 1fr));
    }
  }
  .reserve {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    align-self: flex-start;
    font-size: 11px;
    line-height: 1.5;
  }
  .reserve.plan,
  .reserve.unknown {
    color: var(--muted);
  }
  .reserve.open,
  .reserve.past,
  .reserve.done {
    padding: 0 0.375rem;
    border: 1px solid var(--fg);
    font-weight: 700;
  }
  .reserve.open.today {
    background: var(--hi);
    border-color: var(--hi);
    color: #0a0a0a;
  }
</style>
