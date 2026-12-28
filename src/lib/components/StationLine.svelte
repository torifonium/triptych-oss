<script lang="ts">
  // 局名と番号の並び（「TOKYO MX [9ch]」）。録画の予約で探せるよう、番号は枠で見せる
  import type { StationAiring } from '../catalog/types';
  import { otherTime } from '../stations';

  let {
    stations,
    lead = stations[0],
    limit = 4,
  }: {
    stations: readonly StationAiring[];
    /** 近くに出している日時。これと違う局にだけ日時を添える */
    lead?: { date: string; time?: string | null };
    limit?: number;
  } = $props();
</script>

{#if stations.length > 0}
  <span class="stations">
    <!-- 近くの日時は、先行配信やほかの地域のもの -->
    {#if stations[0] !== lead && otherTime(stations[0], lead)}<span class="tv">テレビ</span>{/if}
    {#each stations.slice(0, limit) as s, i (`${s.name}|${s.date}|${s.time}|${i}`)}
      {@const time = otherTime(s, lead)}
      <span class="station">
        <span>{s.name}</span>
        {#if s.number}<span class="number mono">{s.number}</span>{/if}
        {#if time}<span class="mono">{time}</span>{/if}
      </span>
    {/each}
    {#if stations.length > limit}<span class="station"><span>ほか{stations.length - limit}局</span></span>{/if}
  </span>
{/if}

<style>
  .stations {
    display: flex;
    flex-wrap: wrap;
    gap: 0.125rem 0.625rem;
    min-width: 0;
    font-size: 11px;
    line-height: 1.6;
    color: var(--fg);
  }
  .tv {
    font-weight: 600;
  }
  /* 局名は切らない（予約で探す手がかり）。入らなければ、添えた日時が次の行へ */
  .station {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0 0.25rem;
    min-width: 0;
  }
  .station > span {
    white-space: nowrap;
  }
  .number {
    padding: 0 4px;
    border: 1px solid var(--fg);
    font-size: 10px;
    font-weight: 600;
    line-height: 1.5;
  }
</style>
