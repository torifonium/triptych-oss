// 絶対見る・予約・通知の API（/api/watch）。古い collector（404）では空として扱う。

import { diffDaysYmd } from '../dates';
import type { FirstEpisode } from '../stations';
import { ApiError, apiDelete, apiGet, apiPatch, apiPost, apiPut } from '../api';
import type { DiscountUse, RelatedFilm, TestNotificationResult, Theater, TicketMark, WatchItem, WatchPage, WatchReminder, WatchSettings, WatchTicket } from './types';

const EMPTY: WatchPage = { items: [], settings: { macNotify: false, theaters: [], discounts: [], discountUses: [], notifier: false } };

/** 欠けた欄は null・空にそろえる（古い collector・形の崩れで画面を壊さない）。 */
export function normalizeWatchPage(raw: unknown): WatchPage {
  const body = raw as { items?: unknown; settings?: Partial<WatchSettings> } | null;
  const items = Array.isArray(body?.items) ? (body.items as Partial<WatchItem>[]) : [];
  return {
    items: items.filter((i) => typeof i?.entryId === 'string').map(normalizeItem),
    settings: normalizeSettings(body?.settings),
  };
}

const normalizeSettings = (s: Partial<WatchSettings> | undefined): WatchSettings => ({
  macNotify: s?.macNotify === true,
  theaters: Array.isArray(s?.theaters) ? s.theaters : [],
  discounts: Array.isArray(s?.discounts) ? s.discounts : [],
  discountUses: Array.isArray(s?.discountUses) ? s.discountUses : [],
  notifier: s?.notifier === true,
});

const normalizeItem = (i: Partial<WatchItem>): WatchItem => ({
  entryId: i.entryId as string,
  clusterId: i.clusterId ?? null,
  title: i.title ?? '',
  cover: i.cover ?? null,
  firstBroadcast: i.firstBroadcast ?? null,
  stations: Array.isArray(i.stations) ? i.stations : [],
  specials: Array.isArray(i.specials) ? i.specials : [],
  reserveFrom: i.reserveFrom ?? null,
  finalEpisode: i.finalEpisode ?? null,
  episodes: i.episodes ?? null,
  film: i.film === true || i.releaseDate != null,
  releaseDate: i.releaseDate ?? null,
  nextEpisode: i.nextEpisode ?? null,
  reservedAt: i.reservedAt ?? null,
  clearedAt: i.clearedAt ?? null,
  tickets: Array.isArray(i.tickets) ? (i.tickets as WatchTicket[]) : [],
  reminders: Array.isArray(i.reminders) ? (i.reminders as WatchReminder[]) : [],
});

export async function fetchWatch(): Promise<WatchPage> {
  try {
    return normalizeWatchPage(await apiGet<unknown>('/api/watch'));
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return EMPTY;
    throw err;
  }
}

const itemPath = (entryId: string) => `/api/watch/${encodeURIComponent(entryId)}`;

export async function addWatch(entryId: string): Promise<WatchItem> {
  return normalizeItem(await apiPut<Partial<WatchItem>>(itemPath(entryId)));
}

export function removeWatch(entryId: string): Promise<void> {
  return apiDelete(itemPath(entryId));
}

export async function patchWatch(entryId: string, patch: { reserved?: boolean; cleared?: boolean; ticket?: { id: string; mark: TicketMark | null } }): Promise<WatchItem> {
  return normalizeItem(await apiPatch<Partial<WatchItem>>(itemPath(entryId), patch));
}

export async function saveWatchSettings(patch: { macNotify?: boolean; theaters?: Theater[]; discounts?: string[]; discountUses?: DiscountUse[] }): Promise<WatchSettings> {
  return normalizeSettings(await apiPut<Partial<WatchSettings>>('/api/watch/settings', patch));
}

/** 絶対見るの作品と entryIds（Library の AniList の行）の作品の、これから公開される映画。古い collector では空。 */
export async function fetchRelatedFilms(entryIds: readonly string[]): Promise<RelatedFilm[]> {
  try {
    // shortcut: 1回 200 件まで（URL の長さ）、お気に入りが 200 作品を超えたら分けて聞く
    const query = entryIds.slice(0, 200).map((id) => `entry=${encodeURIComponent(id)}`).join('&');
    return await apiGet<RelatedFilm[]>(`/api/watch/films${query ? `?${query}` : ''}`);
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 405)) return [];
    throw err;
  }
}

export function sendTestNotification(): Promise<TestNotificationResult> {
  return apiPost<TestNotificationResult>('/api/watch/test-notification');
}

// ---------------------------------------------------------------------------
// 知らせの数え方（ベル・ホームの帯・カレンダーで同じ答えを使う）
// ---------------------------------------------------------------------------

export interface DueTask {
  entryId: string;
  title: string;
  cover: string | null;
  clusterId: string | null;
  kind: WatchReminder['kind'];
  state: 'due' | 'upcoming';
  from: string;
  fromTime: string | null;
  until: WatchReminder['until'];
  /** 前売り券の知らせだけ */
  ticket: WatchTicket | null;
  /** 座席の予約の知らせだけ */
  theater: string | null;
  quiet: boolean;
  /** 録画の予約の知らせだけ：第1話の局と、その前の特番 */
  first: FirstEpisode | null;
}

/** 第1話の日時・局と、これからある放送前の特番。 */
export function firstEpisode(item: Pick<WatchItem, 'firstBroadcast' | 'stations' | 'specials'>): FirstEpisode | null {
  return item.firstBroadcast && { ...item.firstBroadcast, stations: item.stations, specials: item.specials };
}

export const taskKey = (t: Pick<DueTask, 'entryId' | 'kind' | 'ticket' | 'theater'>) => `${t.entryId}|${t.kind}|${t.ticket?.id ?? t.theater ?? ''}`;

/** done でない知らせを平らにする。due が先、同じ中では from の順（API の並びを保つ）。 */
export function pendingTasks(items: readonly WatchItem[]): DueTask[] {
  const out: DueTask[] = [];
  for (const item of items) {
    for (const r of item.reminders) {
      if (r.state === 'done') continue;
      out.push({
        entryId: item.entryId,
        title: item.title,
        cover: item.cover,
        clusterId: item.clusterId,
        kind: r.kind,
        state: r.state,
        from: r.from,
        fromTime: r.fromTime ?? null,
        until: r.until ?? null,
        ticket: item.tickets.find((t) => t.id === r.ticketId) ?? null,
        theater: r.theater ?? null,
        quiet: r.quiet === true,
        first: r.kind === 'reserve' ? firstEpisode(item) : null,
      });
    }
  }
  return out.sort((a, b) => (a.state === b.state ? a.from.localeCompare(b.from) : a.state === 'due' ? -1 : 1));
}

export const dueTasks = (items: readonly WatchItem[]) => pendingTasks(items).filter((t) => t.state === 'due' && !t.quiet);
export const dueCount = (items: readonly WatchItem[]) => dueTasks(items).length;

/** 近い upcoming は何日先までベルに出すか。 */
export const UPCOMING_DAYS = 14;

// 「12/27〜1/3 24:00」の元になる書き方
export function md(ymd: string): string {
  return `${Number(ymd.slice(5, 7))}/${Number(ymd.slice(8, 10))}`;
}

/** 「予約 12/27〜1/3 24:00」。初回が分からなければ null。 */
export function reserveSpan(from: string | null, first: { date: string; time: string | null } | null): string | null {
  if (!from || !first) return null;
  return `予約 ${md(from)}〜${md(first.date)}${first.time ? ` ${first.time}` : ''}`;
}

export function taskLine(t: Pick<DueTask, 'kind' | 'until' | 'from'> & { fromTime?: string | null; theater?: string | null }): string {
  if (t.kind === 'clear') return '連続録画を消す';
  if (t.kind === 'seat') {
    const opens = t.until ? `・${md(t.until.date)} 公開` : '';
    return `${t.theater ? `${t.theater}の` : ''}座席の予約 ${md(t.from)}${t.fromTime ? ` ${t.fromTime.replace(/^0/, '')}` : ''} から（目安）${opens}`;
  }
  const span = reserveSpan(t.from, t.until ?? null);
  return span ? span.replace('予約 ', '予約する ') : '予約する';
}

/** 予約のしめきり（初回の放送日）まで。clear・初回不明は null。 */
export type Deadline = { kind: 'days'; days: number } | { kind: 'today' } | { kind: 'past' };

export function reserveDeadline(t: Pick<DueTask, 'kind' | 'until'>, today: string): Deadline | null {
  if ((t.kind !== 'reserve' && t.kind !== 'ticket') || !t.until) return null;
  const days = diffDaysYmd(t.until.date, today);
  return days < 0 ? { kind: 'past' } : days === 0 ? { kind: 'today' } : { kind: 'days', days };
}

export function deadlineText(d: Deadline): string {
  return d.kind === 'past' ? '初回放送を過ぎました' : d.kind === 'today' ? '今日がしめきり' : `しめきりまで あと ${d.days} 日`;
}

/** 数量限定の特典はしめきりより先に無くなるので、並びでは「あと3日」として扱う。 */
const LIMITED_RANK_DAYS = 3;

/** しめきりの近い順（初回を過ぎたもの・今日のものが先、片付けは後）。 */
export function byDeadline(tasks: readonly DueTask[], today: string): DueTask[] {
  const rank = (t: DueTask) => {
    const d = reserveDeadline(t, today);
    const days = d === null ? 10_000 : d.kind === 'past' ? -1 : d.kind === 'today' ? 0 : d.days;
    return t.ticket?.limited ? Math.min(days, LIMITED_RANK_DAYS) : days;
  };
  return [...tasks].sort((a, b) => rank(a) - rank(b) || a.from.localeCompare(b.from));
}

/** 来期のカードの予約の札。null は出さない。 */
export type ReserveStatus =
  | { kind: 'plan'; text: string } // まだ予約できない（目安）
  | { kind: 'open'; text: string; today: boolean } // 予約できる
  | { kind: 'done'; text: string } // 予約済み
  | { kind: 'past'; text: string } // 初回を過ぎた
  | { kind: 'unknown'; text: string }; // 絶対見るで初回が不明

export function reserveStatus(
  from: string | null,
  first: { date: string; time: string | null } | null,
  today: string,
  watch: { reservedAt: string | null } | null,
): ReserveStatus | null {
  if (watch?.reservedAt) return { kind: 'done', text: '予約済み' };
  if (!from || !first) return watch ? { kind: 'unknown', text: '予約日未定（初回の日がまだ分かりません）' } : null;
  const until = `${md(first.date)}${first.time ? ` ${first.time}` : ''}`;
  const left = diffDaysYmd(first.date, today);
  if (left < 0) return watch ? { kind: 'past', text: '初回放送を過ぎました' } : null;
  if (diffDaysYmd(from, today) > 0) return { kind: 'plan', text: `予約の目安 ${md(from)}〜${until}` };
  return { kind: 'open', text: left === 0 ? `予約できます・今日がしめきり（${until}）` : `予約できます・しめきり ${until}（あと ${left} 日）`, today: left === 0 };
}

/** ベルに出す、もうすぐの知らせ（upcoming のうち from が today から UPCOMING_DAYS 日以内）。 */
export function nearTasks(items: readonly WatchItem[], today: string): DueTask[] {
  return pendingTasks(items).filter((t) => t.state === 'upcoming' && diffDaysYmd(t.from, today) <= UPCOMING_DAYS);
}

export function taskHref(t: Pick<DueTask, 'clusterId'>): string {
  return t.clusterId ? `#/catalog/${encodeURIComponent(t.clusterId)}` : '#/season';
}
