<script lang="ts">
  // 紙の本はシリーズで1行。新しい巻と発売日を先に見せる（登録もシリーズ単位）。
  import type { BookSeries, Volume } from '../catalog/about';
  import type { CatalogEntry, OriginCovers } from '../catalog/types';
  import { entryCover } from './catalog-cover';
  import Cover from './Cover.svelte';

  let {
    series,
    covers,
    registered,
    busy,
    onadd,
  }: {
    series: BookSeries;
    covers: OriginCovers;
    registered: boolean;
    busy: boolean;
    onadd: (entry: CatalogEntry) => void;
  } = $props();

  const LIMIT = 3;
  const cover = $derived(entryCover(series.latest, covers));
  const facts = $derived([series.manga ? '漫画' : '小説', series.line, series.publisher].filter(Boolean).join(' · '));
</script>

{#snippet volumes(list: readonly Volume[])}
  <ul>
    {#each list as volume (volume.id)}
      <li class:coming={volume.coming}>
        {#if volume.url}
          <a class="name" href={volume.url} target="_blank" rel="noopener noreferrer"
            >{volume.name}<span class="sr-only">を国立国会図書館サーチで開く（新しいタブ）</span></a
          >
        {:else}
          <span class="name">{volume.name}</span>
        {/if}
        <span class="mono">{volume.date}</span>
        {#if volume.coming}<span class="soon">発売予定</span>{/if}
      </li>
    {/each}
  </ul>
{/snippet}

<div class="row">
  <Cover src={cover.url} title={cover.title} mediaType={cover.mediaType} size="s" />
  <div class="body">
    <p class="title">{series.title}</p>
    <p class="facts">{facts}</p>
    {@render volumes(series.volumes.slice(0, LIMIT))}
    {#if series.volumes.length > LIMIT}
      <details class="fold">
        <summary>前の {series.volumes.length - LIMIT} 冊</summary>
        {@render volumes(series.volumes.slice(LIMIT))}
      </details>
    {/if}
  </div>
  <button
    type="button"
    class="btn"
    class:btn-quiet={registered}
    disabled={registered || busy}
    aria-label={registered ? `${series.title} は登録済み` : `${series.title} を Library に追加`}
    onclick={() => onadd(series.latest)}
  >
    <span>{registered ? '登録済み' : '追加'}</span>
  </button>
</div>

<style>
  .row {
    display: flex;
    align-items: flex-start;
    gap: 0.75rem;
    padding: 0.75rem 0;
    border-bottom: 1px solid var(--line);
    min-width: 0;
  }
  .body {
    flex: 1;
    min-width: 0;
  }
  .title {
    margin: 0;
    font-size: 0.875rem;
    overflow-wrap: anywhere;
  }
  .facts {
    margin: 0.1rem 0 0.4rem;
    font-size: 0.6875rem;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  ul {
    margin: 0;
    padding: 0;
    list-style: none;
    font-size: 0.75rem;
  }
  li {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 0.75rem;
    color: var(--muted);
  }
  .coming {
    color: var(--fg);
    font-weight: 700;
  }
  .name {
    min-width: 3em;
    padding: 0.2rem 0; /* 指で押せる高さ（24px） */
    overflow-wrap: anywhere;
  }
  a.name {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .soon {
    font-size: 0.6875rem;
  }
</style>
