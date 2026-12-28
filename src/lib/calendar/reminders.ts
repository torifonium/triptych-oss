// カレンダーに出す予約・録画の知らせ。絶対見るの作品は /api/watch から、印だけの作品は Library の放送開始の7日前に小さく。純関数で vitest 固定。

import { addDaysYmd } from '../dates';
import type { Edition, Release, Work } from '../db/schema';
import { editionMark } from '../marks';
import { bonusText } from '../watch/tickets';
import { firstStations, NO_STATIONS, type FirstEpisode, type StationInfo } from '../stations';
import { firstEpisode } from '../watch/api';
import type { WatchItem } from '../watch/types';

export type CalendarReminderKind = 'reserve-open' | 'reserve-last' | 'clear' | 'reserve-soft' | 'ticket' | 'ticket-last' | 'seat' | 'film';

export interface CalendarReminder {
  id: string;
  date: string;
  /** 初回・予約しめきりの時刻など（放送日の書き方）。 */
  time: string | null;
  kind: CalendarReminderKind;
  label: string;
  title: string;
  cover: string | null;
  href: string;
  /** 印だけの作品の予約開始、済んだ知らせ。薄く出す。 */
  muted: boolean;
  /** 録画の予約の知らせだけ：第1話の局 */
  first?: FirstEpisode | null;
}

const LABELS: Record<CalendarReminderKind, string> = {
  'reserve-open': '予約開始',
  'reserve-last': '初回・予約しめきり',
  clear: '連続録画を消す',
  'reserve-soft': '予約開始',
  ticket: '前売り券 発売',
  'ticket-last': '前売り券 最終日',
  seat: '座席の予約開始（目安）',
  film: '映画の公開',
};

const hrefOf = (clusterId: string | null) => (clusterId ? `#/catalog/${encodeURIComponent(clusterId)}` : '#/season');

/** 絶対見るの作品: 予約開始（reserveFrom）・初回（予約しめきり）・連続録画を消す日（clear の from）。 */
export function watchCalendarReminders(items: readonly WatchItem[]): CalendarReminder[] {
  const out: CalendarReminder[] = [];
  for (const item of items) {
    const base = { title: item.title, cover: item.cover, href: hrefOf(item.clusterId) };
    const reserve = item.reminders.find((r) => r.kind === 'reserve');
    const clear = item.reminders.find((r) => r.kind === 'clear');
    const reserved = reserve?.state === 'done';
    if (item.reserveFrom) {
      out.push({ ...base, id: `${item.entryId}|open`, date: item.reserveFrom, time: null, kind: 'reserve-open', label: LABELS['reserve-open'], muted: reserved, first: firstEpisode(item) });
    }
    if (item.firstBroadcast) {
      out.push({
        ...base,
        id: `${item.entryId}|last`,
        date: item.firstBroadcast.date,
        time: item.firstBroadcast.time,
        kind: 'reserve-last',
        label: LABELS['reserve-last'],
        muted: reserved,
        first: firstEpisode(item),
      });
    }
    if (clear) {
      out.push({ ...base, id: `${item.entryId}|clear`, date: clear.from, time: null, kind: 'clear', label: LABELS.clear, muted: clear.state === 'done' });
    }
    // 映画：前売り券の発売日（特典の中身つき）・書かれた最終日・座席の予約開始・公開日
    for (const ticket of item.tickets) {
      const reminder = item.reminders.find((r) => r.ticketId === ticket.id);
      const muted = !reminder || reminder.state === 'done' || reminder.quiet === true;
      const bonus = bonusText(ticket);
      const row = { ...base, title: bonus ? `${item.title}　${bonus}` : item.title, muted };
      if (ticket.saleFrom) out.push({ ...row, id: `${ticket.id}|sale`, date: ticket.saleFrom, time: ticket.saleFromTime, kind: 'ticket', label: LABELS.ticket });
      if (ticket.saleUntil && !muted) out.push({ ...row, id: `${ticket.id}|last`, date: ticket.saleUntil, time: null, kind: 'ticket-last', label: LABELS['ticket-last'] });
    }
    for (const seat of item.reminders.filter((r) => r.kind === 'seat'))
      out.push({ ...base, title: seat.theater ? `${item.title}　${seat.theater}` : item.title, id: `${item.entryId}|seat|${seat.theater ?? ''}`, date: seat.from, time: seat.fromTime ?? null, kind: 'seat', label: LABELS.seat, muted: seat.state === 'done' });
    if (item.releaseDate) out.push({ ...base, id: `${item.entryId}|film`, date: item.releaseDate, time: null, kind: 'film', label: LABELS.film, muted: false });
  }
  return out;
}

/** Edition の AniList の entryId（'anilist:<id>'）。 */
export function anilistEntryIds(edition: Pick<Edition, 'sourceRefs'>): string[] {
  return edition.sourceRefs.filter((r) => r.source === 'anilist' && r.externalId).map((r) => `anilist:${r.externalId}`);
}

/** 印（見ている・気になる）の付いたアニメのうち、絶対見るでないものの、未来の放送開始の7日前に小さく「予約開始」だけ。 */
export function markedReserveReminders(
  releases: readonly Release[],
  editions: ReadonlyMap<string, Edition>,
  works: ReadonlyMap<string, Pick<Work, 'title'>>,
  watchedEntryIds: ReadonlySet<string>,
  today: string,
  info: StationInfo = NO_STATIONS,
): CalendarReminder[] {
  const out: CalendarReminder[] = [];
  for (const release of releases) {
    if (release.kind !== 'season-start' || (release.precision ?? 'day') !== 'day' || release.date <= today) continue;
    const edition = editions.get(release.editionId);
    // 映画は録画の予約が無い（format は同期で入る）
    if (!edition || edition.mediaType !== 'anime' || edition.syncHints?.format === 'MOVIE' || !editionMark(edition.status)) continue;
    if (anilistEntryIds(edition).some((id) => watchedEntryIds.has(id))) continue;
    // 見る地域の第1話が分かれば、そこから数える（AniList の日は先行配信やほかの地域のことがある）
    const stations = info.area ? firstStations(edition, info) : [];
    out.push({
      id: `${release.id}|soft`,
      date: addDaysYmd(stations[0]?.date ?? release.date, -7),
      first: stations.length > 0 ? { date: stations[0].date, time: stations[0].time, stations, specials: [] } : null,
      time: null,
      kind: 'reserve-soft',
      label: LABELS['reserve-soft'],
      title: works.get(edition.workId)?.title ?? edition.title,
      cover: edition.coverUrl ?? null,
      href: `#/work/${encodeURIComponent(edition.workId)}?edition=${encodeURIComponent(edition.id)}`,
      muted: true,
    });
  }
  return out;
}

export function remindersByDate(list: readonly CalendarReminder[]): Map<string, CalendarReminder[]> {
  const map = new Map<string, CalendarReminder[]>();
  for (const r of list) map.set(r.date, [...(map.get(r.date) ?? []), r]);
  return map;
}
