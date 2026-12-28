// PC の右に常に出す「お気に入り」: 絶対見るの作品と、見ている・読んでいるの作品の、次の予定までの日数。純関数で vitest 固定。

import { anilistEntryIds } from '../calendar/reminders';
import { episodeBadge, releaseEpisodeBadge } from '../components/episode';
import { displayReleaseLabel } from '../components/labels';
import { compareReleases } from '../components/release-view';
import { addDaysYmd, diffDaysYmd } from '../dates';
import type { Edition, Release, Work } from '../db/schema';
import type { FirstEpisode } from '../stations';
import type { StationAiring } from '../catalog/types';
import { firstEpisode, md, reserveDeadline } from './api';
import type { WatchItem } from './types';

export interface Favorite {
  id: string;
  title: string;
  cover: string | null;
  href: string;
  /** 次の予定（「予約開始」「第11話／全12話」など） */
  label: string;
  /** 「最終話」「あと1話」 */
  note: string | null;
  /** 次の予定の日。分からなければ null */
  when: string | null;
  days: number | null;
  /** 予約のしめきりが今日 */
  deadlineToday: boolean;
  /** これから始まる作品の第1話（日付・局・放送前の特番） */
  first: FirstEpisode | null;
  /** 次の話を見る地域で放送する局 */
  stations: StationAiring[];
}

/** 「1/5 24:00」 */
export const at = (date: string, time?: string | null) => `${md(date)}${time ? ` ${time}` : ''}`;

type Next = Pick<Favorite, 'label' | 'when' | 'days'> & Partial<Pick<Favorite, 'note' | 'deadlineToday' | 'first' | 'stations'>>;

/** 映画：前売り券の発売（特典つきだけ）・座席の予約開始・公開のうち、いちばん近いもの。 */
function nextOfFilm(item: WatchItem, today: string): Next {
  if (item.releaseDate && item.releaseDate < today) return { label: '映画・公開中', when: `${at(item.releaseDate)}〜`, days: null };
  const told = item.reminders.filter((r) => !r.quiet && r.state !== 'done');
  const coming = told
    .filter((r) => r.state === 'upcoming')
    .map((r) => ({ label: r.kind === 'ticket' ? '前売り券の発売' : '座席の予約開始', date: r.from, time: r.fromTime?.replace(/^0/, '') }));
  if (item.releaseDate) coming.push({ label: '映画の公開', date: item.releaseDate, time: undefined });
  const next = coming.sort((a, b) => a.date.localeCompare(b.date))[0];
  const open = told.filter((r) => r.state === 'due').map((r) => r.kind);
  const note = open.includes('seat') ? '座席の予約受付中' : open.includes('ticket') ? '前売り券 発売中' : next?.label === '前売り券の発売' ? '特典つき' : null;
  if (!next) return { label: '公開日はまだ未定', note, when: null, days: null };
  return { label: next.label, note, when: at(next.date, next.time), days: diffDaysYmd(next.date, today) };
}

function nextOfWatch(item: WatchItem, today: string): Next | null {
  const clear = item.reminders.find((r) => r.kind === 'clear');
  if (clear?.state === 'due') return { label: '連続録画を消す', when: null, days: 0 };
  if (clear?.state === 'done') return null;

  const reserve = item.reminders.find((r) => r.kind === 'reserve');
  if (reserve?.state === 'upcoming') return { label: '予約開始', when: at(reserve.from), days: diffDaysYmd(reserve.from, today) };
  // 初回を過ぎた後は次の話を出す（予約し忘れはベルとホームが知らせる）
  const deadline = reserve?.state === 'due' && reserve.until ? reserveDeadline({ kind: 'reserve', until: reserve.until }, today) : null;
  if (deadline && deadline.kind !== 'past') {
    return {
      label: '予約のしめきり',
      when: at(reserve!.until!.date, reserve!.until!.time),
      days: deadline.kind === 'today' ? 0 : deadline.days,
      deadlineToday: deadline.kind === 'today',
    };
  }

  const next = item.nextEpisode;
  if (next) {
    // 収集は週1なので、過ぎていたら同じ曜日で先へ送る
    const weeks = Math.max(0, Math.ceil(diffDaysYmd(today, next.date) / 7));
    const episode = next.episode + weeks;
    if (item.episodes && episode > item.episodes) return null;
    const date = addDaysYmd(next.date, weeks * 7);
    const badge = episodeBadge(episode, item.episodes);
    return { label: badge?.text ?? '次の放送', note: badge?.note ?? null, when: at(date, next.time), days: diffDaysYmd(date, today) };
  }
  const first = item.firstBroadcast;
  if (first && first.date >= today) return { label: '初回の放送', when: at(first.date, first.time), days: diffDaysYmd(first.date, today) };
  return first ? null : { label: '放送日はまだ未定', when: null, days: null };
}

/** today は放送日（朝5時区切り）、date は日付（0時区切り。本・Web・映画はこちらで数える）。日数の少ない順、未定は最後。 */
export function favorites(
  watch: readonly WatchItem[],
  editions: readonly Edition[],
  releases: readonly Release[],
  works: readonly Work[],
  today: string,
  date = today,
  stationsOf: (release: Release, edition: Edition) => StationAiring[] = () => [],
): Favorite[] {
  const out: Favorite[] = [];
  const add = (base: Pick<Favorite, 'id' | 'title' | 'cover' | 'href'>, next: Next | null) => {
    if (next) out.push({ note: null, deadlineToday: false, first: null, stations: [], ...base, ...next });
  };

  for (const item of watch) {
    const href = item.clusterId ? `#/catalog/${encodeURIComponent(item.clusterId)}` : '#/season';
    const next = item.film ? nextOfFilm(item, date) : nextOfWatch(item, today);
    const first = firstEpisode(item);
    add({ id: item.entryId, title: item.title, cover: item.cover, href }, next && first && first.date >= today ? { ...next, first } : next);
  }

  const watched = new Set(watch.map((item) => item.entryId));
  const titles = new Map(works.map((work) => [work.id, work.title]));
  const coming = releases.filter((r) => (r.precision ?? 'day') === 'day' && r.date >= today).sort(compareReleases);
  for (const edition of editions) {
    if (edition.status !== 'active' || anilistEntryIds(edition).some((id) => watched.has(id))) continue;
    const base = {
      id: edition.id,
      title: titles.get(edition.workId) ?? edition.title,
      cover: edition.coverUrl ?? null,
      href: `#/work/${encodeURIComponent(edition.workId)}?edition=${encodeURIComponent(edition.id)}`,
    };
    const day = edition.mediaType === 'anime' ? today : date;
    const release = coming.find((r) => r.editionId === edition.id && r.date >= day);
    if (release) {
      const badge = releaseEpisodeBadge(release, edition);
      add(base, {
        label: badge?.text ?? displayReleaseLabel(release),
        note: badge?.note ?? null,
        when: at(release.date, release.time),
        days: diffDaysYmd(release.date, day),
        stations: stationsOf(release, edition),
      });
    } else if (edition.mediaType === 'anime' && !releases.some((r) => r.editionId === edition.id)) {
      // 印を付けた直後と、取りに行けなかった時。押した反応だけ先に見せる
      add(base, { label: '日付は次の更新で入ります', when: null, days: null });
    }
  }
  return out.sort((a, b) => (a.days ?? 9999) - (b.days ?? 9999));
}
