<script lang="ts">
  // どんな作品か: 紹介文・事実の一覧・公式サイト。カタログの作品ページと Library の作品ページで同じものを出す。
  import { ExternalLink } from '@lucide/svelte';
  import { introCredit, officialLinks, workFacts } from '../catalog/about';
  import type { CatalogEntry, CatalogWorkDetail, WorkIntro } from '../catalog/types';
  import ClampText from './ClampText.svelte';
  import { isSafeHttpUrl } from './release-view';

  let {
    detail,
    season,
  }: {
    detail: CatalogWorkDetail;
    /** アニメの項目を見せる期（無ければ放送中の期か、いちばん知られた期） */
    season?: CatalogEntry;
  } = $props();

  const intros = $derived(detail.intros ?? []);
  const facts = $derived(workFacts(detail, season));
  const links = $derived(officialLinks(detail, season));
</script>

{#snippet credit(intro: WorkIntro)}
  <p class="credit">
    {#if intro.url && isSafeHttpUrl(intro.url)}
      <a href={intro.url} target="_blank" rel="noopener noreferrer">{introCredit(intro)}<span class="sr-only">（新しいタブ）</span></a>
    {:else}
      {introCredit(intro)}
    {/if}
  </p>
{/snippet}

{#if intros.length > 0 || facts.length > 0}
  <section class="about" aria-label="どんな作品か">
    {#if intros[0]}
      <div>
        {#key intros[0].text}
          <ClampText text={intros[0].text} />
        {/key}
        {@render credit(intros[0])}
      </div>
    {/if}

    {#if facts.length > 0}
      <dl class="facts">
        {#each facts as fact (fact.label)}
          <div class="fact">
            <dt>{fact.label}</dt>
            <dd>
              {#each fact.items as item, i (item.text)}{#if i > 0}<span class="dot" aria-hidden="true">・</span>{/if}{#if item.href}<a
                    href={item.href}
                    target="_blank"
                    rel="noopener noreferrer">{item.text}<span class="sr-only">（新しいタブ）</span></a
                  >{:else}<span>{item.text}</span>{/if}{/each}
            </dd>
          </div>
        {/each}
      </dl>
    {/if}

    {#if links.length > 0}
      <div class="links">
        {#each links as link (link.text)}
          <a class="btn" href={link.href} target="_blank" rel="noopener noreferrer">
            <span>{link.text}</span><ExternalLink size={14} aria-hidden="true" /><span class="sr-only">（新しいタブ）</span>
          </a>
        {/each}
      </div>
    {/if}

    {#each intros.slice(1) as intro (intro.source)}
      <details class="fold">
        <summary>{intro.source === 'wikipedia' ? 'Wikipedia の説明' : '公式サイトの紹介'}</summary>
        <p class="more-text">{intro.text}</p>
        {@render credit(intro)}
      </details>
    {/each}
  </section>
{/if}

<style>
  .about {
    display: flex;
    flex-direction: column;
    gap: 1rem;
    min-width: 0;
  }
  .credit {
    margin: 0.25rem 0 0;
    font-size: 0.6875rem;
    color: var(--muted);
  }
  .credit a,
  .fact a {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  .facts {
    margin: 0;
    border-top: 1px solid var(--line);
  }
  .fact {
    display: grid;
    grid-template-columns: 5.5em minmax(0, 1fr);
    gap: 0.75rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--line);
    font-size: 0.8125rem;
  }
  .fact dt {
    color: var(--muted);
  }
  .fact dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  /* 名前の途中で折らない（1つが行より長い時だけ折る） */
  .fact dd > :is(a, span:not(.dot)) {
    display: inline-block;
  }
  .dot {
    color: var(--muted);
  }
  .links {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
  }
  .more-text {
    margin: 0;
    max-width: 44em;
    font-size: 0.8125rem;
    line-height: 1.8;
    white-space: pre-line;
    overflow-wrap: anywhere;
  }
</style>
