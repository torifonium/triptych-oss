<script lang="ts">
  import { ExternalLink } from '@lucide/svelte';
  import type { Source } from '../db/schema';
  import { readPlaces, watchPlaces } from '../catalog/about';
  import type { CatalogEntry, OriginCovers } from '../catalog/types';
  import { entryCounts, entryStatusLabel, formatEntryPeriod, formatLabel, namesLine } from '../catalog/view';
  import { SOURCE_LABELS } from './labels';
  import { isSafeHttpUrl } from './release-view';
  import { entryCover } from './catalog-cover';
  import CatalogKindBadge from './CatalogKindBadge.svelte';
  import Cover from './Cover.svelte';
  import MonoTime from './MonoTime.svelte';
  import SeasonNotes from './SeasonNotes.svelte';

  let {
    entry,
    registered,
    busy,
    showKind = false,
    covers,
    onadd,
  }: {
    entry: CatalogEntry;
    registered: boolean;
    busy: boolean;
    /** 候補欄のように面が混ざる時だけ、種別の活字バッジを出す。 */
    showKind?: boolean;
    /** 表紙の無い本・Web 小説に出す原作の表紙（この作品の行だけ。候補欄では渡さない）。 */
    covers?: OriginCovers;
    onadd: (entry: CatalogEntry) => void;
  } = $props();

  const sourceLabel = $derived(SOURCE_LABELS[entry.source as Source] ?? entry.source);
  const period = $derived(formatEntryPeriod(entry));
  // 形式・状態は文字、期間と話数・巻数は等幅
  const meta = $derived([formatLabel(entry), entryStatusLabel(entry)].filter((v): v is string => !!v));
  const figures = $derived([period, ...entryCounts(entry)].filter((v): v is string => !!v));
  const cover = $derived(entryCover(entry, covers));
  const href = $derived(entry.url && isSafeHttpUrl(entry.url) ? entry.url : null);
  const people = $derived(entry.kind === 'anime' ? ['制作', namesLine(entry.studios)] : ['作者', namesLine(entry.creators)]);
  const places = $derived(entry.kind === 'anime' ? watchPlaces(entry) : readPlaces(entry));
</script>

<div class="row-hover flex items-start gap-3 py-3" style="border-bottom: 1px solid var(--line); min-width: 0;">
  <Cover src={cover.url} title={cover.title} mediaType={cover.mediaType} size="s" />
  <div class="body">
    <p class="title">{entry.title}</p>

    <p class="meta">
      {#if showKind}
        <CatalogKindBadge kind={entry.kind} />
      {/if}
      {#each meta as item}
        <span style="white-space: nowrap;">{item}</span>
      {/each}
      {#each figures as item}
        <MonoTime text={item} />
      {/each}
    </p>
    {#if people[1]}
      <p class="meta">{people[0]} {people[1]}</p>
    {/if}
    {#if places.length > 0 || href}
      <p class="meta">
        {#if places.length > 0}<span>{entry.kind === 'anime' ? '配信' : '読める所'}</span>{/if}
        {#each places as place (place.text)}
          {#if place.href}
            <a href={place.href} target="_blank" rel="noopener noreferrer">{place.text}<span class="sr-only">（新しいタブ）</span></a>
          {:else}
            <span>{place.text}</span>
          {/if}
        {/each}
        {#if href}
          <a {href} target="_blank" rel="noopener noreferrer" aria-label={`${entry.title} を ${sourceLabel} で開く（新しいタブ）`}
            >{sourceLabel}<ExternalLink size={11} aria-hidden="true" /></a
          >
        {/if}
      </p>
    {/if}
    {#if entry.kind === 'anime'}
      <SeasonNotes {entry} />
    {/if}
  </div>

  {#if registered}
    <button
      type="button"
      class="btn btn-quiet shrink-0"
      disabled
      aria-label={`${entry.title} は登録済み`}
    >
      <span>登録済み</span>
    </button>
  {:else}
    <button
      type="button"
      class="btn shrink-0"
      disabled={busy}
      aria-label={`${entry.title} を Library に追加`}
      onclick={() => onadd(entry)}
    >
      <span>追加</span>
    </button>
  {/if}
</div>

<style>
  .body {
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
    flex: 1;
    min-width: 0;
  }
  .title {
    margin: 0;
    font-size: 0.875rem;
    overflow-wrap: anywhere;
  }
  .meta {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.1rem 0.6rem;
    margin: 0;
    font-size: 0.6875rem;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
  .meta a {
    display: inline-flex;
    align-items: center;
    gap: 0.2rem;
    min-height: 24px;
    color: var(--fg);
    text-decoration: underline;
    text-underline-offset: 3px;
  }
</style>
