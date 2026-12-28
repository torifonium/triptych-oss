<script lang="ts">
  // 見る地域（都道府県）。選ぶとその場で collector に残り、次からの既定になる
  import { onMount } from 'svelte';
  import { loadStations, saveArea, stationState } from '../stations.svelte';

  const info = $derived(stationState.info);
  const covered = $derived(info.areas.find((a) => a.name === info.area)?.covered ?? true);
  let busy = $state(false);
  let note = $state('');

  onMount(() => void loadStations());

  async function choose(e: Event) {
    const select = e.currentTarget as HTMLSelectElement;
    busy = true;
    note = '';
    try {
      await saveArea(select.value);
      note = `${stationState.info.area}の局に切り替えました。`;
    } catch {
      select.value = info.area;
      note = '切り替えられませんでした。collector につながっているか確かめてください。';
    } finally {
      busy = false;
    }
  }
</script>

{#if info.area}
  <label class="item">
    <span class="type-label">見る地域</span>
    <select class="input" value={info.area} disabled={busy} onchange={choose}>
      {#each info.areas as area (area.name)}<option value={area.name}>{area.name}</option>{/each}
    </select>
  </label>
  {#if note}<p class="note" role="status">{note}</p>{/if}
  <ul class="local" aria-label={`${info.area}の地上波の局と番号`}>
    {#each info.local as name (name)}
      <li><span class="number mono">{info.numbers[name]}</span>{name}</li>
    {/each}
  </ul>
  <p class="note">この地域で見られる局と番号を出し、録画の予約の期間も、この地域での第1話に合わせます。BS と CS はどの地域でも同じです。選んだ地域は、次に開いた時も、同じ collector につないだほかの端末でも使います。</p>
  {#if !covered}
    <p class="note strong">{info.area}の民放の番組は、番組表にほとんど載っていません。出るのは主に NHK・BS・CS です。</p>
  {/if}
{:else}
  <p class="note" role="status">地域の一覧を読み込めませんでした。collector につながっているか確かめてください。</p>
{/if}

<style>
  .item {
    display: flex;
    flex-direction: column;
    gap: 0.375rem;
  }
  .input {
    width: 100%;
    max-width: 16rem;
    min-height: 46px;
    padding: 0.25rem 0.5rem;
    font-size: 1rem;
    border: 1px solid var(--line);
    border-radius: 0;
    background: var(--bg);
    color: var(--fg);
  }
  .input:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  .local {
    display: flex;
    flex-wrap: wrap;
    gap: 0.375rem 0.875rem;
    margin: 0.75rem 0;
    padding: 0;
    list-style: none;
    font-size: 12px;
    line-height: 1.6;
  }
  .local li {
    display: inline-flex;
    align-items: baseline;
    gap: 0.375rem;
    white-space: nowrap;
  }
  .number {
    padding: 0 4px;
    border: 1px solid var(--fg);
    font-size: 11px;
    font-weight: 600;
    line-height: 1.5;
  }
  .note {
    margin: 0;
    font-size: 0.6875rem;
    line-height: 1.5;
    color: var(--muted);
  }
  .strong {
    margin-top: 0.375rem;
    font-weight: 600;
    color: var(--fg);
  }
</style>
