<script lang="ts">
  // 「絶対見る」の入り切り。押すと予約・録画の知らせが強くなる。印（見ている・気になる）とは別
  import { Bell, BellRing } from '@lucide/svelte';

  let {
    pressed,
    busy = false,
    onchange,
  }: { pressed: boolean; busy?: boolean; onchange: (next: boolean) => void } = $props();
</script>

<!-- 押された所は塗り＋鳴るベル（UI Moments の Bell Toggle の揺れを参考に）。色だけでなく「絶対見る」の札と印で伝える -->
<button
  type="button"
  class="btn btn-chip watch-toggle"
  aria-pressed={pressed}
  disabled={busy}
  title={pressed ? 'もう一度押すと「絶対見る」を外す' : '予約と録画の消し忘れを強く知らせる'}
  onclick={() => onchange(!pressed)}
>
  {#if pressed}
    <span class="ring" aria-hidden="true"><BellRing size={14} /></span>
  {:else}
    <Bell size={14} aria-hidden="true" />
  {/if}
  <span>絶対見る</span>
</button>

<style>
  .watch-toggle {
    flex: 1 1 0;
    min-width: 0;
  }
  .ring {
    display: inline-flex;
    transform-origin: 50% 10%;
    animation: ring 0.7s cubic-bezier(0.34, 1.56, 0.64, 1) 1;
  }
  @keyframes ring {
    0% {
      transform: rotate(0);
    }
    20% {
      transform: rotate(-22deg);
    }
    45% {
      transform: rotate(16deg);
    }
    70% {
      transform: rotate(-8deg);
    }
    100% {
      transform: rotate(0);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .ring {
      animation: none;
    }
  }
</style>
