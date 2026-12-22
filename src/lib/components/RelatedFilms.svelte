<script lang="ts">
  // 絶対見る・見ている作品の、これから公開される映画。その場で「絶対見る」にできる（無ければ何も出さない）
  import { liveQuery } from 'dexie';
  import { anilistEntryIds } from '../calendar/reminders';
  import { dayHeading } from '../catalog/season';
  import { listEditions } from '../db/store';
  import { addWatch, fetchRelatedFilms } from '../watch/api';
  import { loadWatchState, watchState } from '../watch/state.svelte';
  import type { RelatedFilm } from '../watch/types';
  import Cover from './Cover.svelte';
  import FilmTickets from './FilmTickets.svelte';
  import WatchToggle from './WatchToggle.svelte';

  /** 同じ画面に2つ出る（横の一覧とホーム）ので、見出しの id を分ける */
  let { id }: { id: string } = $props();

  let films = $state.raw<RelatedFilm[]>([]);
  let mine = $state.raw<string[]>([]);
  let busyId = $state<string | null>(null);
  let error = $state('');

  $effect(() => {
    const sub = liveQuery(listEditions).subscribe({
      next: (editions) => (mine = [...new Set(editions.filter((e) => e.status === 'active').flatMap(anilistEntryIds))].sort()),
      error: () => {}, // Library が読めなくても、絶対見るの作品の映画は出せる
    });
    return () => sub.unsubscribe();
  });

  // 作品が増えた時・絶対見るが変わった時に聞き直す
  const asked = $derived(JSON.stringify([mine, watchState.items.map((i) => i.entryId).sort()]));
  $effect(() => {
    void asked;
    let current = true;
    fetchRelatedFilms(mine)
      .then((found) => current && (films = found))
      .catch(() => {}); // つながらない時は前の一覧のまま
    return () => (current = false);
  });

  async function watch(film: RelatedFilm) {
    if (busyId) return;
    busyId = film.entryId;
    error = '';
    try {
      await addWatch(film.entryId);
      await loadWatchState();
    } catch {
      error = '絶対見るにできませんでした。collector につながっているか確かめて、もう一度押してください';
    } finally {
      busyId = null;
    }
  }

  function opens(film: RelatedFilm): string {
    if (!film.releaseDate) return '公開日は未定';
    if (film.releasePrecision === 'day') return `${dayHeading(film.releaseDate)} 公開`;
    const year = film.releaseDate.slice(0, 4);
    return film.releasePrecision === 'month' ? `${year}年${Number(film.releaseDate.slice(5, 7))}月 公開` : `${year}年 公開`;
  }
</script>

{#if films.length > 0}
  <section class="related" aria-labelledby={id}>
    <div class="shou"><h2 {id}>この作品の映画</h2><span class="no mono">{films.length}</span></div>
    <ul>
      {#each films as film (film.entryId)}
        <li>
          <Cover src={film.cover} title={film.title} size="xs" />
          <div class="body">
            <a class="title" href={film.clusterId ? `#/catalog/${encodeURIComponent(film.clusterId)}` : '#/season?when=films'}>{film.title}</a>
            <span class="opens mono">{opens(film)}</span>
            {#if film.tickets.length > 0}<FilmTickets tickets={film.tickets} compact />{/if}
            <div class="act"><WatchToggle pressed={false} busy={busyId === film.entryId} onchange={() => watch(film)} /></div>
          </div>
        </li>
      {/each}
    </ul>
    {#if error}<p class="opens" role="alert">{error}</p>{/if}
  </section>
{/if}

<style>
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: flex-start;
    gap: 0.625rem;
    padding: 0.625rem 0.25rem;
    border-bottom: 1px solid var(--line);
  }
  .body {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 0.2rem;
    min-width: 0;
  }
  .title {
    font-size: 12px;
    font-weight: 500;
    line-height: 1.4;
    color: inherit;
    text-decoration: none;
    overflow-wrap: anywhere;
  }
  .title:hover {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .title:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  .opens {
    margin: 0;
    font-size: 11px;
    color: var(--muted);
  }
  .act {
    display: flex;
    max-width: 10rem;
    margin-top: 0.25rem;
  }
</style>
