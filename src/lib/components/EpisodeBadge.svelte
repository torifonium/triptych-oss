<script lang="ts">
  // 話数の札。最終話・あと少しは枠で目立たせるが、言葉でも言う（色だけに頼らない）
  import type { EpisodeBadge } from './episode';

  let { badge }: { badge: EpisodeBadge | null } = $props();
</script>

{#if badge}
  <span class="ep mono">
    <span class="ep-text">{badge.text}</span>
    {#if badge.note}<span class="ep-note" class:last={badge.note === '最終話'}>{badge.note}</span>{/if}
  </span>
{/if}

<style>
  .ep {
    display: inline-flex;
    align-items: center;
    gap: 0.375rem;
    flex-shrink: 0;
    white-space: nowrap;
    font-size: 11px;
    line-height: 1.35;
    color: var(--muted);
  }
  .ep-note {
    padding: 0 4px;
    border: 1px solid var(--fg);
    font-size: 10px;
    color: var(--fg);
  }
  .ep-note.last {
    background: var(--fg);
    color: var(--bg);
  }
</style>
