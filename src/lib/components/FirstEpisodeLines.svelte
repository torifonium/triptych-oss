<script lang="ts">
  // 第1話の日付・局・番号と、その前の特番。「あと何日」や予約の札のそばに出す
  import { formatReleaseDate } from '../dates';
  import type { FirstEpisode } from '../stations';
  import StationLine from './StationLine.svelte';

  let {
    first,
    compact = false,
  }: {
    first: FirstEpisode;
    /** 狭い欄：局は2つまで、特番は題名を省いて日時と局だけ */
    compact?: boolean;
  } = $props();
</script>

<span class="lines">
  <span class="line">
    <span class="head">第1話</span>
    <span class="mono when">{formatReleaseDate({ date: first.date, time: first.time ?? undefined })}</span>
    <StationLine stations={first.stations} lead={first} limit={compact ? 2 : undefined} />
  </span>
  {#each first.specials as special (`${special.label}|${special.stations[0].date}|${special.stations[0].time}`)}
    {@const lead = special.stations[0]}
    <span class="line">
      <span class="head">放送前特番</span>
      <span class="mono when">{formatReleaseDate({ date: lead.date, time: lead.time })}</span>
      <StationLine stations={special.stations} limit={compact ? 1 : undefined} />
      {#if !compact}<span class="what">{special.label}</span>{/if}
    </span>
  {/each}
</span>

<style>
  .lines {
    display: flex;
    flex-direction: column;
    gap: 0.125rem;
    min-width: 0;
    font-size: 11px;
    line-height: 1.6;
    color: var(--fg);
  }
  .line {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0 0.375rem;
    min-width: 0;
  }
  .head {
    font-weight: 600;
    white-space: nowrap;
  }
  .when {
    white-space: nowrap;
  }
  .what {
    flex-basis: 100%;
    color: var(--muted);
    overflow-wrap: anywhere;
  }
</style>
