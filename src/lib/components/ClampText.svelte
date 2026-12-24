<script lang="ts">
  // 長い文を数行で切り、続きがある時だけ「続きを読む」を出す。
  import { ChevronDown } from '@lucide/svelte';

  let { text, lines = 4 }: { text: string; lines?: number } = $props();

  let open = $state(false);
  let box = $state<HTMLElement>();
  let height = $state(0);
  let width = $state(0); // 狭まって行が増えても切った高さは同じなので、幅でも測り直す
  const body = $derived(text.trim().replace(/\n\s*\n/g, '\n')); // 空行で行数を使わない
  const long = $derived(open || (width > 0 && height > 0 && !!box && box.scrollHeight > height + 1));
</script>

<div>
  <p class="text" class:closed={!open} style:--lines={lines} bind:this={box} bind:clientHeight={height} bind:clientWidth={width}>{body}</p>
  {#if long}
    <button type="button" class="btn btn-quiet more" aria-expanded={open} onclick={() => (open = !open)}>
      <span>{open ? '閉じる' : '続きを読む'}</span>
      <ChevronDown size={14} aria-hidden="true" class="more-mark" />
    </button>
  {/if}
</div>

<style>
  .text {
    margin: 0;
    max-width: 44em;
    font-size: 0.875rem;
    line-height: 1.8;
    white-space: pre-line;
    overflow-wrap: anywhere;
  }
  .closed {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: var(--lines);
    line-clamp: var(--lines);
    overflow: hidden;
  }
  .more {
    margin-left: -12px;
  }
  .more :global(.more-mark) {
    transition: transform 0.2s ease-out;
  }
  .more[aria-expanded='true'] :global(.more-mark) {
    transform: rotate(180deg);
  }
  @media (prefers-reduced-motion: reduce) {
    .more :global(.more-mark) {
      transition: none;
    }
  }
</style>
