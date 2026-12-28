<script lang="ts">
  // やることの一覧（ホームの帯・ベルの中）。「予約した」「消した」「買った」をその場で押せ、押した直後は元に戻せる
  import { ExternalLink, Gift, TriangleAlert } from '@lucide/svelte';
  import { deadlineText, reserveDeadline, taskHref, taskKey, taskLine, type DueTask } from '../watch/api';
  import { completeTask, undoLast, watchState } from '../watch/state.svelte';
  import { bonusText, priceText, saleText } from '../watch/tickets';
  import FirstEpisodeLines from './FirstEpisodeLines.svelte';
  import { todayJst } from '../dates';

  const today = todayJst();

  // showUndo: false on a second list on the same screen (the bell's もうすぐ), so 元に戻す shows once
  let { tasks, muted = false, showUndo = true }: { tasks: readonly DueTask[]; muted?: boolean; showUndo?: boolean } = $props();

  let busy = $state<string | null>(null);
  let error = $state('');

  async function run(fn: () => Promise<void>, key: string) {
    if (busy) return;
    busy = key;
    error = '';
    try {
      await fn();
    } catch {
      error = '押せませんでした。collector につながっているか確かめて、もう一度押してください';
    } finally {
      busy = null;
    }
  }

  const LABELS: Record<DueTask['kind'], { button: string; aria: string; done: string }> = {
    reserve: { button: '予約した', aria: 'の予約が済んだ', done: 'を予約済みにしました' },
    clear: { button: '消した', aria: 'の連続録画を消した', done: 'の連続録画を片付け済みにしました' },
    seat: { button: '予約した', aria: 'の座席の予約が済んだ', done: 'の座席を予約済みにしました' },
    ticket: { button: '買った', aria: 'の前売り券を買った', done: 'の前売り券を買ったことにしました' },
  };
</script>

<ul class="tasks" class:muted>
  {#each tasks as task (taskKey(task))}
    <li class="task">
      <div class="text">
        <a class="title" href={taskHref(task)}>{task.title}</a>
        {#if task.ticket}
          {@const bonus = bonusText(task.ticket)}
          <span class="line mono">前売り券 {[saleText(task.ticket, today), priceText(task.ticket)].filter(Boolean).join('・')}</span>
          {#if bonus}<span class="bonus"><Gift size={13} strokeWidth={2} aria-hidden="true" /><span>{bonus}</span></span>{/if}
          {#if !muted && task.ticket.page}
            <a class="official" href={task.ticket.page} target="_blank" rel="noopener noreferrer"
              >公式サイトで見る<ExternalLink size={11} aria-hidden="true" /><span class="sr-only">（新しいタブ）</span></a
            >
          {/if}
        {:else}
          <span class="line mono">{taskLine(task)}</span>
          {#if task.first}<FirstEpisodeLines first={task.first} />{/if}
        {/if}
        {#if !muted}
          {@const deadline = reserveDeadline(task, today)}
          <!-- 前売り券の販売は何か月も続くので、しめきりは1週間前から -->
          {#if deadline && (task.kind !== 'ticket' || (deadline.kind !== 'past' && (deadline.kind === 'today' || deadline.days <= 7)))}
            <!-- 黄は「今日がしめきり」だけ。過ぎたものは印と言葉で（色だけに頼らない） -->
            <span class="when" class:today={deadline.kind === 'today'} class:past={deadline.kind === 'past'}>
              {#if deadline.kind === 'past'}<TriangleAlert size={12} strokeWidth={2.25} aria-hidden="true" />{/if}
              {deadlineText(deadline)}
            </span>
          {/if}
        {/if}
      </div>
      <div class="buttons">
        <button
          type="button"
          class="btn"
          disabled={busy !== null}
          aria-label={`「${task.title}」${LABELS[task.kind].aria}`}
          onclick={() => run(() => completeTask(task), taskKey(task))}
        >
          {LABELS[task.kind].button}
        </button>
        {#if task.ticket}
          <button
            type="button"
            class="btn btn-quiet"
            disabled={busy !== null}
            aria-label={`「${task.title}」のこの前売り券を見送る`}
            onclick={() => run(() => completeTask(task, 'skipped'), taskKey(task))}
          >
            見送る
          </button>
        {/if}
      </div>
    </li>
  {/each}
</ul>
{#if showUndo && watchState.last}
  <p class="undo" role="status">
    <span>「{watchState.last.title}」{watchState.last.mark === 'skipped' ? 'の前売り券を見送りました' : LABELS[watchState.last.kind].done}</span>
    <button type="button" class="btn btn-quiet" disabled={busy !== null} onclick={() => run(undoLast, 'undo')}>元に戻す</button>
  </p>
{/if}
{#if error}<p class="err" role="alert">{error}</p>{/if}

<style>
  .tasks {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .task {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    padding: 0.5rem 0;
    border-bottom: 1px solid var(--line);
    /* 行が現れる時のふわっとした動き（UI Moments のチェックリストの立ち上がりを参考に） */
    animation: rise 0.28s cubic-bezier(0.22, 1, 0.36, 1) both;
  }
  .text {
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
    gap: 0.125rem;
  }
  .title {
    font-size: 0.875rem;
    line-height: 1.4;
    overflow-wrap: anywhere;
    color: inherit;
    text-decoration: none;
  }
  .title:focus-visible {
    outline: 2px solid var(--fg);
    outline-offset: 2px;
  }
  .line {
    font-size: 11px;
    color: var(--fg); /* 淡い黄の面でも読めるように（補足の灰色だと 3.5:1 まで落ちる） */
  }
  .muted .line {
    color: var(--muted);
  }
  .muted .title {
    color: var(--muted);
  }
  .buttons {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    flex-shrink: 0;
  }
  .buttons .btn-quiet {
    color: var(--fg); /* 淡い黄の面では補足の灰色が読みにくい */
    font-weight: 500;
  }
  @media (min-width: 48rem) {
    .buttons {
      flex-direction: row-reverse;
    }
  }
  /* 特典は買うかどうかの決め手なので、日付と値段より大きく */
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
  .muted .bonus {
    font-weight: 400;
    font-size: 12px;
    color: var(--muted);
  }
  .official {
    display: inline-flex;
    align-items: center;
    align-self: flex-start;
    gap: 0.25rem;
    min-height: 28px;
    font-size: 11px;
    color: inherit;
    text-underline-offset: 3px;
  }
  .when {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    align-self: flex-start;
    margin-top: 0.125rem;
    font-size: 12px;
    font-weight: 700;
    color: var(--fg);
  }
  .when.today {
    padding: 0 0.375rem;
    background: var(--hi);
    color: #0a0a0a;
  }
  .undo {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin: 0;
    font-size: 11px;
    color: var(--muted);
  }
  .err {
    margin: 0.25rem 0 0;
    font-size: 11px;
  }
  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(6px);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .task {
      animation: none;
    }
  }
</style>
