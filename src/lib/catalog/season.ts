// 来期ページの純関数（日ごとのまとめ・期の決め方・表示の文字）。
import type { Edition } from '../db/schema';
import { currentSeason, type AnimeSeason } from '../components/home-view';
import type { SeasonItem, SeasonVideo } from './types';

export interface SeasonRef {
  year: number;
  season: AnimeSeason;
}

const ORDER: AnimeSeason[] = ['WINTER', 'SPRING', 'SUMMER', 'FALL'];
const SEASON_JA: Record<AnimeSeason, string> = { WINTER: '冬', SPRING: '春', SUMMER: '夏', FALL: '秋' };
const WEEKDAYS = ['日', '月', '火', '水', '木', '金', '土'];

function shift(ref: SeasonRef, n: number): SeasonRef {
  const at = ORDER.indexOf(ref.season) + n;
  return { year: ref.year + Math.floor(at / 4), season: ORDER[((at % 4) + 4) % 4] };
}

/** 今日（JST の YYYY-MM-DD）から、来期（when=next）か再来期（after）。12月なら翌年の冬。 */
export function seasonFor(today: string, when: 'next' | 'after'): SeasonRef {
  return shift(currentSeason(today), when === 'next' ? 1 : 2);
}

export function seasonLabel(ref: SeasonRef): string {
  return `${ref.year}年 ${SEASON_JA[ref.season]}`;
}

function weekday(ymd: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(ymd);
  return m ? WEEKDAYS[new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay()] : null;
}

/** 「1/9（金）」。日まで分からない（年月だけ）時は null。 */
export function dayHeading(ymd: string): string | null {
  const m = /^\d{4}-(\d{2})-(\d{2})$/.exec(ymd);
  return m ? `${+m[1]}/${+m[2]}（${weekday(ymd)}）` : null;
}

export const UNDECIDED = '時期未定';

function dayOf(item: SeasonItem): string | null {
  const date = item.broadcast?.date ?? (item.startPrecision === 'day' ? item.startDate : null);
  return date && /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : null;
}

const byPopularity = (a: SeasonItem, b: SeasonItem) => (b.popularity ?? 0) - (a.popularity ?? 0);

/** 放送開始の日ごとにまとめる（古い日が先、同じ日は人気順）。日の分からない作品は「時期未定」を最後に。 */
export function groupByStart(items: readonly SeasonItem[]): { heading: string; items: SeasonItem[] }[] {
  const days = new Map<string, SeasonItem[]>();
  const undecided: SeasonItem[] = [];
  for (const item of items) {
    const day = dayOf(item);
    if (!day) undecided.push(item);
    else days.set(day, [...(days.get(day) ?? []), item]);
  }
  const groups = [...days.keys()].sort().map((d) => ({ heading: dayHeading(d)!, items: days.get(d)!.sort(byPopularity) }));
  if (undecided.length > 0) groups.push({ heading: UNDECIDED, items: undecided.sort(byPopularity) });
  return groups;
}

export function sortByPopularity(items: readonly SeasonItem[]): SeasonItem[] {
  return [...items].sort(byPopularity);
}

/** 「1/9（金）23:30〜」。日が分からなければ空。 */
export function broadcastLine(item: SeasonItem): string {
  const day = dayOf(item);
  if (item.format === 'MOVIE') {
    if (day) return `${dayHeading(day)} 公開`;
    const [, year, month] = /^(\d{4})-(\d{2})/.exec(item.startDate ?? '') ?? [];
    return year ? `${year}年${item.startPrecision === 'month' ? `${+month}月` : ''} 公開` : '';
  }
  if (!day) return '';
  const time = item.broadcast?.time;
  return `${dayHeading(day)}${time ? ` ${time}` : ''}〜`;
}

const SOURCE_LABELS: Record<string, string> = {
  MANGA: '漫画',
  LIGHT_NOVEL: 'ライトノベル',
  NOVEL: '小説',
  WEB_NOVEL: 'Web 小説',
  ORIGINAL: 'オリジナル',
  GAME: 'ゲーム',
  VIDEO_GAME: 'ゲーム', // AniList's MediaSource name for video games
  VISUAL_NOVEL: 'ノベルゲーム',
  COMIC: 'コミック',
  PICTURE_BOOK: '絵本',
  MULTIMEDIA_PROJECT: 'メディアミックス',
};

export function sourceMaterialLabel(code: string | null | undefined): string | null {
  return code ? (SOURCE_LABELS[code] ?? 'その他') : null;
}

export function splitVideos(videos: readonly SeasonVideo[]): { current: SeasonVideo[]; earlier: SeasonVideo[] } {
  return { current: videos.filter((v) => v.current), earlier: videos.filter((v) => !v.current) };
}

/** 「手で集めた日 M/D」（JST）。 */
export function manualDate(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return null;
  const d = new Date(t + 9 * 3600_000);
  return `${d.getUTCMonth() + 1}/${d.getUTCDate()}`;
}

/**
 * このカードの期の行（`anilist:<id>`）を持つアニメの Edition。印はこれだけで決める
 * （作品の代表の期（たいてい第1期）や原作の面の印を、来期のカードに混ぜない）。
 */
export function seasonEditions<E extends Pick<Edition, 'mediaType' | 'sourceRefs'>>(entryId: string, editions: readonly E[]): E[] {
  const cut = entryId.indexOf(':');
  const source = entryId.slice(0, cut);
  const externalId = entryId.slice(cut + 1);
  return editions.filter(
    (e) => e.mediaType === 'anime' && e.sourceRefs.some((r) => r.source === source && r.externalId === externalId),
  );
}
