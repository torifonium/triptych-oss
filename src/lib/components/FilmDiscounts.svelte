<script lang="ts">
  // 持っている映画の割引。週 1 回までの割引は今週使ったかを数え、1 回でまとめて買う枚数を目立たせる
  import { formatReleaseDate } from '../dates';
  import { saveWatchSettings } from '../watch/api';
  import { addUse, chosenDiscounts, discountCount, discountWeek, removeThisWeek, type Discount } from '../watch/discounts';
  import { watchState } from '../watch/state.svelte';
  import type { DiscountUse } from '../watch/types';

  let { today }: { today: string } = $props();

  const settings = $derived(watchState.settings);
  const chosen = $derived(settings ? chosenDiscounts(settings.discounts) : []);
  const day = (ymd: string) => formatReleaseDate({ date: ymd });
  /** 押せる枚数（多い順。2 なら [2, 1]） */
  const counts = (d: Discount) => Array.from({ length: d.perUse }, (_, i) => d.perUse - i);

  let busy = $state(false);
  let error = $state('');

  async function save(uses: DiscountUse[]) {
    busy = true;
    error = '';
    try {
      watchState.settings = await saveWatchSettings({ discountUses: uses });
    } catch {
      error = '残せませんでした。少し待ってから、もう一度押してください';
    } finally {
      busy = false;
    }
  }
</script>

{#if settings && chosen.length > 0}
  <div class="discounts" data-testid="film-discounts">
    {#each chosen as d (d.id)}
      <div class="discount">
        <p class="head"><span class="name">{d.name}</span><span class="rule">{d.where}・<span class="nw">{discountCount(d)}</span>{d.who ? `（${d.who}）` : ''}</span></p>
        {#if d.weekly}
          {@const week = discountWeek(settings.discountUses, d.id, today)}
          {#key week.used?.boughtOn ?? 'open'}
            <div class="row">
              {#if week.used}
                <p class="state used" role="status">
                  {#if week.used.tickets < d.perUse}
                    今週（月〜日）は {week.used.tickets} 枚で使った（{day(week.used.boughtOn)}）。残りの {d.perUse - week.used.tickets} 枚分は、この週はもう割引にならない。次は {day(week.nextFrom)}から
                  {:else}
                    今週（月〜日）は使った（{day(week.used.boughtOn)}に {week.used.tickets} 枚）。次は {day(week.nextFrom)}から
                  {/if}
                </p>
                <div class="actions">
                  <button type="button" class="btn btn-quiet" disabled={busy} onclick={() => save(removeThisWeek(settings.discountUses, d.id, today))}>
                    <span>取り消す</span>
                  </button>
                </div>
              {:else}
                <p class="state" role="status">
                  <strong>今週（月〜日）はまだ使える。</strong>
                  {#if d.perUse > 1}<span class="nw">{d.perUse} 枚なら</span><span class="nw">1 回でまとめて買う</span><span class="nw">（1 枚ずつ買うと、</span><span class="nw">2 枚目は来週）</span>{/if}
                </p>
                <div class="actions">
                  {#each counts(d) as n, i (n)}
                    <button type="button" class={i === 0 ? 'btn' : 'btn btn-quiet'} disabled={busy} onclick={() => save(addUse(settings.discountUses, d.id, today, n))}>
                      <span>{i === 0 ? `${n} 枚買った` : `${n} 枚だけ買った`}</span>
                    </button>
                  {/each}
                </div>
              {/if}
            </div>
          {/key}
        {/if}
      </div>
    {/each}
    {#if error}<p class="err" role="alert">{error}</p>{/if}
  </div>
{/if}

<style>
  .discounts {
    display: flex;
    flex-direction: column;
    padding: 0 1rem;
    border: 1px solid var(--fg);
  }
  .discount {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    padding: 0.625rem 0;
  }
  .discount + .discount {
    border-top: 1px solid var(--line);
  }
  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.25rem 0.75rem;
    margin: 0;
  }
  .name {
    font-weight: 600;
  }
  .rule {
    font-size: 12px;
    color: var(--muted);
  }
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.25rem 0.75rem;
    /* 状態が変わった時のふわっとした動き（やることの行と同じ） */
    animation: rise 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
  }
  .state {
    margin: 0;
    font-size: 14px;
    line-height: 1.5;
  }
  .state.used {
    color: var(--muted);
  }
  .nw {
    white-space: nowrap; /* 語の途中で折らない */
  }
  .actions {
    display: flex;
    gap: 0.5rem;
  }
  .err {
    margin: 0 0 0.625rem;
    font-size: 12px;
  }
  @media (max-width: 40rem) {
    .actions {
      flex-direction: column;
      width: 100%;
    }
  }
  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(6px);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .row {
      animation: none;
    }
  }
</style>
