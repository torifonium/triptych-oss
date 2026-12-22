// 絶対見るの作品と知らせの、画面で共有する状態（ベル・ホームの帯が同じ答えを使う）。

import { fetchWatch, patchWatch, type DueTask } from './api';
import type { TicketMark, WatchItem, WatchSettings } from './types';

type TaskRef = Pick<DueTask, 'entryId' | 'title' | 'kind' | 'ticket'>;

export const watchState = $state<{
  items: WatchItem[];
  settings: WatchSettings | null;
  failed: boolean;
  /** 直前に「済み」にした知らせ（元に戻せる）。 */
  last: (TaskRef & { mark: TicketMark }) | null;
}>({ items: [], settings: null, failed: false, last: null });

export async function loadWatchState(): Promise<void> {
  try {
    const page = await fetchWatch();
    watchState.items = page.items;
    watchState.settings = page.settings;
    watchState.failed = false;
  } catch {
    watchState.failed = true;
  }
}

function replace(item: WatchItem) {
  watchState.items = watchState.items.some((i) => i.entryId === item.entryId)
    ? watchState.items.map((i) => (i.entryId === item.entryId ? item : i))
    : [...watchState.items, item];
}

const patchOf = (task: TaskRef, done: boolean, mark: TicketMark) =>
  task.ticket ? { ticket: { id: task.ticket.id, mark: done ? mark : null } } : task.kind === 'clear' ? { cleared: done } : { reserved: done };

/** 「予約した」「消した」「買った」「見送る」。押せなかった時は例外を返す（呼ぶ側が文を出す）。 */
export async function completeTask(task: TaskRef, mark: TicketMark = 'bought'): Promise<void> {
  replace(await patchWatch(task.entryId, patchOf(task, true, mark)));
  watchState.last = { entryId: task.entryId, title: task.title, kind: task.kind, ticket: task.ticket, mark };
}

export async function undoLast(): Promise<void> {
  const last = watchState.last;
  if (!last) return;
  replace(await patchWatch(last.entryId, patchOf(last, false, last.mark)));
  watchState.last = null;
}
