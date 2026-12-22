<script lang="ts">
  // ヘッダーの通知のベル。バッジは「今やること」の数。押すと一覧（やること→もうすぐ）が開く
  import { Bell } from '@lucide/svelte';
  import { onMount, tick } from 'svelte';
  import { todayJst } from '../dates';
  import { route } from '../router.svelte';
  import { dueTasks, nearTasks } from '../watch/api';
  import { loadWatchState, watchState } from '../watch/state.svelte';
  import WatchTaskList from './WatchTaskList.svelte';

  let open = $state(false);
  let ringing = $state(false);
  let button = $state<HTMLButtonElement>();
  let panel = $state<HTMLDivElement>();

  const due = $derived(dueTasks(watchState.items));
  const near = $derived(nearTasks(watchState.items, todayJst()));
  const count = $derived(due.length);

  // 画面を移った時と、画面に戻った時に読み直す（移ったらパネルは閉じる）
  $effect(() => {
    void route.name;
    void route.params.id;
    open = false;
    void loadWatchState();
  });
  onMount(() => {
    const onVisible = () => {
      if (document.visibilityState === 'visible') void loadWatchState();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  });

  // 数が増えた時だけベルを揺らす（最初の読み込みでは鳴らさない）
  let prev: number | null = null;
  $effect(() => {
    if (prev !== null && count > prev) ringing = true;
    prev = count;
  });

  async function toggle() {
    open = !open;
    if (open) {
      await tick();
      panel?.focus();
    }
  }

  function close(returnFocus: boolean) {
    open = false;
    if (returnFocus) button?.focus();
  }

  function onKeydown(e: KeyboardEvent) {
    if (open && e.key === 'Escape') close(true);
  }

  function onDocPointer(e: PointerEvent) {
    if (open && e.target instanceof Node && !button?.contains(e.target) && !panel?.contains(e.target)) open = false;
  }
</script>

<svelte:window onkeydown={onKeydown} onpointerdown={onDocPointer} />

<div class="bell-wrap">
  <button
    bind:this={button}
    type="button"
    class="bell btn btn-icon btn-quiet"
    class:ringing
    aria-label={count > 0 ? `通知（今やること ${count} 件）` : '通知'}
    aria-expanded={open}
    aria-controls="watch-panel"
    onclick={toggle}
    onanimationend={() => (ringing = false)}
  >
    <Bell size={18} strokeWidth={1.75} aria-hidden="true" />
    {#if count > 0}
      {#key count}<span class="badge mono" aria-hidden="true">{count}</span>{/key}
    {/if}
  </button>
  {#if open}
    <div id="watch-panel" bind:this={panel} class="panel" role="region" aria-label="予約と録画の知らせ" tabindex="-1">
      <h2 class="head">やること</h2>
      {#if due.length > 0}
        <WatchTaskList tasks={due} />
      {:else}
        <p class="none">いま、やることはありません</p>
      {/if}
      {#if near.length > 0}
        <h2 class="head sub">もうすぐ</h2>
        <WatchTaskList tasks={near} muted showUndo={false} />
      {/if}
      {#if watchState.failed}
        <p class="none">collector につながらず、読み込めませんでした</p>
      {/if}
    </div>
  {/if}
</div>

<style>
  .bell-wrap {
    position: relative;
    display: inline-flex;
    /* 46px のボタンでもヘッダーを太らせない */
    margin-block: -13px;
  }
  .bell {
    position: relative;
    color: var(--fg);
  }
  .bell.ringing :global(svg) {
    transform-origin: 50% 10%;
    animation: swing 0.7s cubic-bezier(0.34, 1.56, 0.64, 1) 1;
  }
  .badge {
    position: absolute;
    top: 4px;
    right: 2px;
    min-width: 16px;
    padding: 0 4px;
    /* 黄は「今やること」の件数にだけ使う（ライトでも黒い文字で読める） */
    background: var(--hi);
    color: #0a0a0a;
    outline: 1px solid var(--fg);
    font-size: 10px;
    font-weight: 700;
    line-height: 16px;
    text-align: center;
    animation: pop 0.32s cubic-bezier(0.34, 1.56, 0.64, 1) both;
  }
  .panel {
    position: absolute;
    top: calc(100% + 0.5rem);
    right: 0;
    z-index: 60;
    width: min(22rem, calc(100vw - 2rem));
    max-height: min(70svh, 28rem);
    overflow-y: auto;
    padding: 0.75rem 1rem 1rem;
    border: 1px solid var(--fg);
    background: var(--bg);
    color: var(--fg);
    transform-origin: top right;
    animation: drop 0.18s cubic-bezier(0.22, 1, 0.36, 1) both;
  }
  .panel:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  .head {
    margin: 0 0 0.25rem;
    font-size: 0.75rem;
    font-weight: 700;
    letter-spacing: 0.06em;
  }
  .head.sub {
    margin-top: 1rem;
    color: var(--muted);
  }
  .none {
    margin: 0.25rem 0;
    font-size: 11px;
    color: var(--muted);
  }
  @keyframes swing {
    20% {
      transform: rotate(-20deg);
    }
    45% {
      transform: rotate(14deg);
    }
    70% {
      transform: rotate(-7deg);
    }
  }
  @keyframes pop {
    from {
      transform: scale(0.4);
      opacity: 0;
    }
  }
  @keyframes drop {
    from {
      opacity: 0;
      transform: translateY(-6px) scale(0.98);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .bell.ringing :global(svg),
    .badge,
    .panel {
      animation: none;
    }
  }
</style>
