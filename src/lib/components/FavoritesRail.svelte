<script lang="ts">
  // PC の右に常に出す「お気に入り」。絶対見る＋見ている・読んでいるの、次の予定まであと何日か。行を押すと作品の画面へ
  import { liveQuery } from 'dexie';
  import { todayJst } from '../dates';
  import type { Edition, Release, Work } from '../db/schema';
  import { listEditions, listReleases, listWorks } from '../db/store';
  import { subscribeFeatures } from '../features';
  import { at, countdownHead, favorites } from '../watch/favorites';
  import { watchState } from '../watch/state.svelte';
  import { episodeStations } from '../stations';
  import { stationState } from '../stations.svelte';
  import Cover from './Cover.svelte';
  import FirstEpisodeLines from './FirstEpisodeLines.svelte';
  import StationLine from './StationLine.svelte';
  import { broadcastDayJst } from './onair';
  import RelatedFilms from './RelatedFilms.svelte';

  /** 1分ごとに進む時計（日数は0時に進む） */
  let { now }: { now: Date } = $props();

  // 印や同期の変更がその場で出るよう、Library は変わるたびに読み直す
  let library = $state.raw<[Edition[], Release[], Work[]]>([[], [], []]);
  $effect(() => {
    const sub = liveQuery(() => Promise.all([listEditions(), listReleases(), listWorks()])).subscribe({
      next: (rows) => (library = rows),
      error: () => {}, // 読めなくても、絶対見るの作品は出せる
    });
    return () => sub.unsubscribe();
  });

  let anilist = $state(true);
  $effect(() => subscribeFeatures((f) => (anilist = f.anilist)));
  const rows = $derived(
    favorites(watchState.items, ...library, broadcastDayJst(now), todayJst(now), (release, edition) => episodeStations(release, edition, stationState.info)),
  );
</script>

<aside class="rail" aria-labelledby="favorites-head">
  <div class="shou"><h2 id="favorites-head">お気に入り</h2><span class="no mono">{rows.length}</span></div>
  {#if rows.length === 0}
    <p class="empty">{anilist ? '来期のアニメで「絶対見る」を押すか、' : ''}作品に「見ている」「読んでいる」を付けると、次の予定まであと何日かがここに出ます</p>
  {:else}
    <ul>
      {#each rows as row (row.id)}
        <li>
          <a class="row row-hover" href={row.href}>
            <Cover src={row.cover} title={row.title} size="xs" />
            <span class="body">
              <span class="title">{row.title}</span>
              <span class="next" class:soon={row.days !== null && row.days <= 3}>
                <span>{countdownHead(row)}</span>
                {#if row.days === 0}<span class="days" class:deadline={row.deadlineToday}>今日</span>
                {:else if row.days !== null}<span class="days">あと<span class="mono n">{row.days}</span>日</span>{/if}
                {#if row.when && !(row.first && row.when === at(row.first.date, row.first.time))}<span class="mono when">{row.when}</span>{/if}
                {#if row.note}<span class="note">{row.note}</span>{/if}
              </span>
            </span>
            {#if row.first}<span class="air"><FirstEpisodeLines first={row.first} compact /></span>
            {:else if row.stations.length > 0}<span class="air"><StationLine stations={row.stations} limit={2} /></span>{/if}
          </a>
        </li>
      {/each}
    </ul>
  {/if}
  <div class="films"><RelatedFilms id="related-films-rail" /></div>
</aside>

<style>
  .rail {
    min-width: 0;
  }
  .films {
    margin-top: 1.5rem;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 0.25rem 0.625rem;
    padding: 0.5rem 0.25rem;
    border-bottom: 1px solid var(--line);
    color: inherit;
    text-decoration: none;
  }
  .row:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: -2px;
  }
  .body {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
  }
  .title {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: 12px;
    font-weight: 500;
    line-height: 1.4;
    overflow-wrap: anywhere;
  }
  /* 局名と番号は、欄の幅いっぱいに（表紙の右では切れる） */
  .air {
    flex-basis: 100%;
    min-width: 0;
  }
  .next,
  .empty {
    font-size: 11px;
    line-height: 1.5;
    color: var(--muted);
  }
  /* 「予約開始まで あと2日 12/31」。何までの日数かを数字のすぐ前に置く */
  .next {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0 0.375rem;
  }
  .note {
    padding: 0 4px;
    border: 1px solid var(--fg);
    font-size: 10px;
    color: var(--fg);
    white-space: nowrap;
  }
  .days,
  .when {
    white-space: nowrap;
  }
  .when {
    font-weight: 400;
    color: var(--muted);
  }
  .n {
    margin: 0 0.125rem;
    font-size: 1.125rem;
  }
  /* 3日以内は太く。黄は「今日がしめきり」だけ（ベル・やることと同じ決まり） */
  .soon {
    font-weight: 700;
    color: var(--fg);
  }
  .deadline {
    padding: 0 0.375rem;
    background: var(--hi);
    color: #0a0a0a;
  }
</style>
