<script lang="ts">
  // 映画の前売り券の一覧（映画のカード・「この作品の映画」）。特典つきを先に、特典の中身を太く出す
  import { Check, ExternalLink, Gift, Ticket } from '@lucide/svelte';
  import { todayJst } from '../dates';
  import { bonusText, priceText, saleText } from '../watch/tickets';
  import type { FilmTicket, TicketMark } from '../watch/types';

  let { tickets, marks = {}, compact = false }: { tickets: readonly FilmTicket[]; marks?: Record<string, TicketMark | null>; compact?: boolean } = $props();

  const today = todayJst();
  const shown = $derived(compact ? tickets.slice(0, 1) : tickets);
</script>

<ul class="tickets" class:compact data-testid="film-tickets">
  {#each shown as ticket (ticket.id)}
    {@const bonus = bonusText(ticket)}
    <li class:passed={marks[ticket.id] === 'skipped'}>
      {#if bonus}
        <p class="bonus"><Gift size={13} strokeWidth={2} aria-hidden="true" /><span>{bonus}</span></p>
      {/if}
      <p class="sale">
        {#if !bonus}<Ticket size={12} aria-hidden="true" />{/if}
        <!-- 特典の無い券は、名前が種類の見分けになる -->
        {#if !bonus}<span>{ticket.name}</span>{/if}
        <span class="mono">{bonus ? '前売り券 ' : ''}{[saleText(ticket, today), priceText(ticket)].filter(Boolean).join('・')}</span>
        {#if marks[ticket.id] === 'bought'}<span class="mark"><Check size={11} strokeWidth={2.5} aria-hidden="true" />買った</span>
        {:else if marks[ticket.id] === 'skipped'}<span>見送り</span>{/if}
        {#if !compact && ticket.page}
          <a href={ticket.page} target="_blank" rel="noopener noreferrer" aria-label={`${ticket.name}を公式サイトで見る（新しいタブ）`}
            >公式<ExternalLink size={10} aria-hidden="true" /></a
          >
        {/if}
      </p>
    </li>
  {/each}
  {#if tickets.length > shown.length}<li class="more">ほか {tickets.length - shown.length} 種類</li>{/if}
</ul>

<style>
  .tickets {
    margin: 0;
    padding: 0.4rem 0 0.4rem 0.6rem;
    border-left: 3px solid var(--fg);
    list-style: none;
  }
  .compact {
    padding: 0;
    border: 0;
  }
  li + li {
    margin-top: 0.4rem;
  }
  p {
    margin: 0;
  }
  .bonus {
    display: flex;
    align-items: flex-start;
    gap: 0.3rem;
    font-size: 13px;
    font-weight: 700;
    line-height: 1.45;
    overflow-wrap: anywhere;
  }
  .bonus :global(svg) {
    flex-shrink: 0;
    margin-top: 3px;
  }
  .sale,
  .more {
    font-size: 11px;
    line-height: 1.6;
    color: var(--muted);
  }
  .sale {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 0.4rem;
  }
  .sale a {
    display: inline-flex;
    align-items: center;
    gap: 0.15rem;
    min-height: 24px;
    padding: 0 0.25rem;
    color: inherit;
    text-underline-offset: 3px;
  }
  .mark {
    display: inline-flex;
    align-items: center;
    gap: 0.15rem;
    padding: 0 0.3rem;
    border: 1px solid var(--fg);
    color: var(--fg);
    font-weight: 700;
  }
  .compact .bonus {
    font-size: 11px;
  }
  .passed {
    opacity: 0.6;
  }
</style>
