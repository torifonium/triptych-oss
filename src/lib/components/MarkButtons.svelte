<script lang="ts">
  // 1つの媒体の印。押された方をもう一度押すと外す（null）。DB は触らず onchange で親に返す
  import { Check } from '@lucide/svelte';
  import type { MediaType } from '../db/schema';
  import { MEDIA_TYPE_LABELS } from './labels';
  import { MARKS, markLabel, type Mark } from '../marks';

  let {
    mark,
    mediaType,
    busy = false,
    onchange,
  }: {
    mark: Mark | null;
    /** 言葉が媒体で変わる（アニメは見ている、ほかは読んでいる） */
    mediaType: MediaType;
    /** 保存中は押せない */
    busy?: boolean;
    onchange: (next: Mark | null) => void;
  } = $props();
</script>

<div class="mark-row" role="group" aria-label={`${MEDIA_TYPE_LABELS[mediaType]}の印`} aria-busy={busy}>
  {#each MARKS as m (m)}
    {@const pressed = mark === m}
    {@const label = markLabel(m, mediaType)}
    <!-- 選べる札（.btn-chip）。押された方は塗り＋チェック -->
    <button
      type="button"
      class="btn btn-chip"
      aria-pressed={pressed}
      disabled={busy}
      title={pressed ? `もう一度押すと「${label}」を外す` : undefined}
      onclick={() => onchange(pressed ? null : m)}
    >
      {#if pressed}<Check size={14} aria-hidden="true" />{/if}
      <span>{label}</span>
    </button>
  {/each}
</div>

<style>
  .mark-row {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.5rem;
  }
</style>
