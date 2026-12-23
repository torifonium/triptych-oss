<script lang="ts">
  // 別の作品になっている外伝・スピンオフなど。押すとカタログのその作品へ。
  import { RELATION_LABELS } from '../catalog/about';
  import type { RelatedWork } from '../catalog/types';
  import { summaryMediaType } from './catalog-cover';
  import Cover from './Cover.svelte';
  import MonoTime from './MonoTime.svelte';

  let { works }: { works: readonly RelatedWork[] } = $props();

  const LIMIT = 6;
</script>

{#snippet list(items: readonly RelatedWork[])}
  <ul>
    {#each items as work (work.id)}
      <li>
        <a href={`#/catalog/${encodeURIComponent(work.id)}`} class="row-hover">
          <Cover src={work.cover} title={work.title} mediaType={summaryMediaType(work.kinds, work.origin)} size="s" />
          <span class="text">
            <span class="title">{work.title}</span>
            <span class="meta">{RELATION_LABELS[work.relation]}{#if work.firstYear}<MonoTime text={String(work.firstYear)} />{/if}</span>
          </span>
        </a>
      </li>
    {/each}
  </ul>
{/snippet}

{#if works.length > 0}
  <section>
    <div class="shou" style="margin-bottom: 0;">
      <h2>関連作品</h2>
      <span class="no" aria-hidden="true">RELATED</span>
    </div>
    {@render list(works.slice(0, LIMIT))}
    {#if works.length > LIMIT}
      <details class="fold">
        <summary>ほか {works.length - LIMIT} 件</summary>
        {@render list(works.slice(LIMIT))}
      </details>
    {/if}
  </section>
{/if}

<style>
  section {
    min-width: 0;
  }
  ul {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    border-bottom: 1px solid var(--line);
  }
  a {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.6rem 0;
  }
  a:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: -2px;
  }
  .text {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    min-width: 0;
  }
  .title {
    font-size: 0.875rem;
    overflow-wrap: anywhere;
  }
  .meta {
    display: flex;
    gap: 0.6rem;
    font-size: 0.6875rem;
    color: var(--muted);
  }
  @media (min-width: 64rem) {
    ul {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      column-gap: 2.5rem;
    }
  }
</style>
