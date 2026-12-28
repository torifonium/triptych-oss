// 作品ページの「どんな作品か」（純関数）。行の extra は collector が集めた形のままなので、ここで画面に出せる形にする。

import { isSafeHttpUrl } from '../components/release-view';
import { todayJst } from '../dates';
import { normalizeTitle } from '../normalize';
import { genreLabels } from './genres';
import { defaultSelection, ndlKind, ndlSeriesName } from './register';
import { sourceMaterialLabel } from './season';
import type { CatalogEntry, CatalogWorkDetail, RelatedWork, WorkIntro } from './types';
import { formatNext } from './view';

export type Pair = [name: string, value: string];

const isPair = (v: unknown): v is Pair => Array.isArray(v) && typeof v[0] === 'string' && typeof v[1] === 'string';
const pairs = (v: unknown): Pair[] => (Array.isArray(v) ? v.filter(isPair) : []);
const texts = (v: unknown): string[] => (Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []);
const text = (v: unknown): string => (typeof v === 'string' ? v.trim() : '');
const unique = (names: readonly string[], limit: number): string[] => [...new Set(names.map((n) => n.trim()).filter(Boolean))].slice(0, limit);

// ---------------------------------------------------------------------------
// 1つの期の中身
// ---------------------------------------------------------------------------

export interface Song {
  /** OP / ED / 挿入歌 … */
  kind: string;
  title: string;
  artist: string;
}

export interface SeasonNotes {
  staff: Pair[];
  cast: Pair[];
  songs: Song[];
  /** [話数, 題名]。先の話の筋が分かるので、画面では開くまで出さない。 */
  episodes: Pair[];
}

const SINGER = /歌(?!詞)|唄|ボーカル/;

export function seasonNotes(entry: Pick<CatalogEntry, 'extra'>): SeasonNotes {
  const { staff, cast, songs, subtitles } = entry.extra;
  return {
    staff: pairs(staff),
    cast: pairs(cast),
    songs: (Array.isArray(songs) ? (songs as Record<string, unknown>[]) : []).map((song) => ({
      kind: text(song.kind),
      title: text(song.title),
      artist: pairs(song.credits).find(([role]) => SINGER.test(role))?.[1] ?? '',
    })),
    episodes: Object.entries((subtitles as Record<string, string> | undefined) ?? {}).sort((a, b) => Number(a[0]) - Number(b[0])),
  };
}

/** 役職は「監督・シリーズ構成」のように並べて書かれるので、分けてから比べる（音響監督・音楽制作は入れない）。 */
const hasRole = (role: string, wanted: readonly string[]) => role.split(/[・/／、]/).some((r) => wanted.includes(r.trim()));

/**
 * 「岡村明美、山崎和佳奈(#70～#78)」「石上静香(幼少期)、上村祐翔」を人ごとに分ける。
 * 話数や年齢の注記は外し、注記の無い人（ふだん演じている人）を先に。
 */
export function peopleOf(value: string): string[] {
  const parts = value.split(/、(?![^（(]*[）)])/);
  const noted = (part: string) => /[（(]/.test(part);
  return [...parts.filter((p) => !noted(p)), ...parts.filter(noted)].map((p) => p.replace(/[（(].*$/, '').trim()).filter(Boolean);
}

const MAIN_ROLES = ['総監督', '監督', 'シリーズ構成', 'キャラクターデザイン', '音楽'];

export function mainStaff(staff: readonly Pair[]): Pair[] {
  return staff.filter(([role]) => hasRole(role, MAIN_ROLES));
}

// ---------------------------------------------------------------------------
// 見られる所・読める所
// ---------------------------------------------------------------------------

export interface PageLink {
  text: string;
  href?: string;
}

const SERVICES: readonly Pair[] = [
  ['netflix.com', 'Netflix'],
  ['primevideo.com', 'Amazon Prime Video'],
  ['amazon.co.jp', 'Amazon Prime Video'],
  ['disneyplus.com', 'Disney+'],
  ['nicovideo.jp', 'ニコニコ動画'],
  ['abema.tv', 'ABEMA'],
  ['b-ch.com', 'バンダイチャンネル'],
  ['unext.jp', 'U-NEXT'],
  ['hulu.jp', 'Hulu'],
  ['docomo.ne.jp', 'dアニメストア'],
];

function serviceOf(url: string): string | undefined {
  if (!isSafeHttpUrl(url)) return undefined;
  const host = new URL(url).hostname;
  return SERVICES.find(([suffix]) => host === suffix || host.endsWith(`.${suffix}`))?.[1];
}

/** 配信: 行のリンクのうち配信サービスのものと、名前だけ分かっている配信先。 */
export function watchPlaces(entry: Pick<CatalogEntry, 'extra'>): PageLink[] {
  const found = new Map<string, PageLink>();
  for (const [, href] of pairs(entry.extra.links)) {
    const service = serviceOf(href);
    if (service && !found.has(service)) found.set(service, { text: service, href });
  }
  for (const name of texts(entry.extra.streaming)) if (!found.has(name)) found.set(name, { text: name });
  return [...found.values()];
}

/** 漫画・小説を読める所（少年ジャンプ＋ など）。同じ名前のリンクは先のものだけ。 */
export function readPlaces(entry: Pick<CatalogEntry, 'extra'>): PageLink[] {
  const found = new Map<string, PageLink>();
  for (const [name, href] of pairs(entry.extra.links)) {
    if (isSafeHttpUrl(href) && name !== 'X' && !name.startsWith('公式') && !found.has(name)) found.set(name, { text: name, href });
  }
  return [...found.values()];
}

// ---------------------------------------------------------------------------
// 作品の事実の一覧
// ---------------------------------------------------------------------------

export interface Fact {
  label: string;
  items: PageLink[];
}

/** 主な声優 4 人（役は多くても1人は1度だけ） */
export const mainVoices = (cast: readonly Pair[]): string[] => unique(cast.map(([, voice]) => peopleOf(voice)[0] ?? ''), 4);

/** スタッフ・声優・配信を代表して見せる期（放送中の期、無ければいちばん知られた期）。 */
export function mainSeason(detail: Pick<CatalogWorkDetail, 'entries'>): CatalogEntry | undefined {
  return defaultSelection(detail).anime;
}

/** Library の Edition の参照（source と externalId）が指す行。放送の行は、同じ期の AniList の行にする。 */
export function entryOfRefs(
  detail: Pick<CatalogWorkDetail, 'entries'>,
  refs: readonly { source: string; externalId: string }[],
): CatalogEntry | undefined {
  const ids = new Set(refs.map((r) => `${r.source}:${r.externalId}`));
  const row = detail.entries.find((e) => ids.has(e.id));
  return row?.twinOf ? detail.entries.find((e) => e.id === row.twinOf) : row;
}

function originLabel(detail: CatalogWorkDetail, anime: CatalogEntry | undefined): string | null {
  const web = detail.entries.some((e) => e.kind === 'web-novel');
  const source = sourceMaterialLabel(anime?.sourceMaterial);
  switch (detail.origin) {
    case 'manga':
      return '漫画';
    case 'anime':
      return source && anime?.sourceMaterial !== 'ORIGINAL' ? source : 'オリジナルアニメ';
    case 'novel':
      return web ? 'Web 小説' : anime?.sourceMaterial === 'LIGHT_NOVEL' ? source : '小説';
    default:
      return web ? 'Web 小説' : null;
  }
}

/** 作品の事実（分かっているものだけ）。season を渡すと、アニメの項目はその期のもの。 */
export function workFacts(detail: CatalogWorkDetail, season?: CatalogEntry, today: string = todayJst()): Fact[] {
  const picked = defaultSelection(detail);
  const anime = season ?? picked.anime;
  // 原作の媒体の行から。作者の分からない行は飛ばす
  const books = (
    detail.origin === 'anime'
      ? []
      : detail.origin === 'manga'
        ? [picked.manga, picked.book, picked.novel]
        : [picked.novel, picked['web-novel'], picked.manga, picked.book]
  ).filter((e): e is CatalogEntry => !!e);
  const lead = books[0];
  const staff = anime ? seasonNotes(anime).staff : [];
  const credits = [staff, ...detail.entries.map((e) => pairs(e.extra.staff))].flat();
  // 原作の媒体の本から。媒体の分からない（本だけの）作品は、どの本でも
  const shelf = detail.entries.filter((e) => e.kind === 'book' && (!detail.origin || (detail.origin === 'manga') === (ndlKind(e) === 'manga')));
  const next = formatNext(detail, today);

  const facts: [string, (string | null | undefined | PageLink)[]][] = [
    ['次の予定', [next && `${next.date} ${next.label ?? ''}`.trim()]],
    ['原作', [originLabel(detail, anime)]],
    // 投稿サイトの筆名に付いたお知らせ（「○○＠書籍版 10月20日発売」）は外す
    ['作者', unique((books.find((e) => e.creators.length > 0)?.creators ?? []).map((name) => name.replace(/(.)[@＠].*$/, '$1')), 4)],
    ['掲載', unique(credits.filter(([role]) => /^(?:掲載|連載)/.test(role)).map(([, name]) => name), 1)],
    ['出版社', unique(shelf.map((e) => text(e.extra.publisher)), 2)],
    ['監督', unique(staff.filter(([role]) => hasRole(role, ['総監督', '監督'])).flatMap(([, name]) => peopleOf(name)), 3)],
    ['制作', unique(anime?.studios ?? [], 2)],
    ['声優', mainVoices(anime ? seasonNotes(anime).cast : [])],
    ['配信', anime ? watchPlaces(anime) : []],
    ['読める所', lead && lead.kind !== 'book' ? readPlaces(lead) : []],
    ['ジャンル', genreLabels([...(anime?.genres ?? []), ...(lead?.genres ?? [])], [...(anime?.tags ?? []), ...(lead?.tags ?? [])])],
  ];
  return facts
    .map(([label, items]) => ({ label, items: items.filter((i) => !!i).map((i) => (typeof i === 'string' ? { text: i } : (i as PageLink))) }))
    .filter((fact) => fact.items.length > 0);
}

/** 公式サイトと X（見せる期のもの、無ければほかの行のもの。漫画の行の公式サイトは雑誌のページのことがある）。 */
export function officialLinks(detail: Pick<CatalogWorkDetail, 'entries'>, season?: CatalogEntry): PageLink[] {
  const rows = [season ?? mainSeason(detail), ...detail.entries].filter((e): e is CatalogEntry => !!e);
  const first = (key: 'officialSite' | 'x') => rows.map((e) => text(e.extra[key])).find((url) => isSafeHttpUrl(url));
  return [
    { text: '公式サイト', href: first('officialSite') },
    { text: 'X（Twitter）', href: first('x') },
  ].filter((link) => !!link.href);
}

/** 紹介文の出どころ。 */
export function introCredit(intro: WorkIntro): string {
  if (intro.source === 'official') return '公式サイトの紹介';
  if (intro.source === 'wikipedia') return `Wikipedia「${intro.title}」から（CC BY-SA 4.0）`;
  return `作者の紹介（${intro.entryId.startsWith('kakuyomu:') ? 'カクヨム' : '小説家になろう'}）`;
}

export const RELATION_LABELS: Record<RelatedWork['relation'], string> = {
  PARENT: 'もとの作品',
  SIDE_STORY: '外伝・番外編',
  SPIN_OFF: 'スピンオフ',
  SUMMARY: '総集編',
  ALTERNATIVE: '別の版',
};

// ---------------------------------------------------------------------------
// 本: 1冊ずつの行をシリーズにまとめる
// ---------------------------------------------------------------------------

export interface Volume {
  id: string;
  name: string;
  /** 発売日（分かっている細かさで） */
  date: string;
  /** これから出る */
  coming: boolean;
  /** 国立国会図書館サーチの書誌 */
  url?: string;
}

export interface BookSeries {
  title: string;
  manga: boolean;
  line: string;
  publisher: string;
  /** 新しい巻から */
  volumes: Volume[];
  /** このシリーズの本の行（登録済みかを見る） */
  entries: CatalogEntry[];
  /** Library に足す時の行（いちばん新しい巻） */
  latest: CatalogEntry;
}

/** 同じ棚か: どちらかの叢書名・出版社が空なら同じとみなす（目録の途中の巻は叢書名が抜けている）。 */
const agrees = (a: string, b: string) => !a || !b || a === b;

const lastDay = (entry: CatalogEntry): string => {
  const [year, month] = (entry.startDate ?? '').split('-');
  if (entry.startPrecision === 'year') return `${year}-12-31`;
  return entry.startPrecision === 'month' ? `${year}-${month}-31` : (entry.startDate ?? '');
};

function toVolumes(entries: readonly CatalogEntry[], today: string): Volume[] {
  // 同じ巻の別の行（通常版と特装版、目録とその前の近刊）は1つに。日まで分かる行を残す
  const byName = new Map<string, CatalogEntry>();
  for (const entry of entries) {
    const name = text(entry.extra.volumeLabel) || entry.title;
    const held = byName.get(name);
    if (!held || (held.startPrecision !== 'day' && entry.startPrecision === 'day')) byName.set(name, entry);
  }
  return [...byName]
    .sort(([, a], [, b]) => (b.startDate ?? '').localeCompare(a.startDate ?? ''))
    .map(([name, entry]) => ({
      id: entry.id,
      name,
      date: formatNext({ nextDate: entry.startDate, nextPrecision: entry.startPrecision }, today)?.date ?? '',
      coming: lastDay(entry) >= today,
      url: entry.url && isSafeHttpUrl(entry.url) ? entry.url : undefined,
    }));
}

export function bookSeries(entries: readonly CatalogEntry[], today: string = todayJst()): BookSeries[] {
  const shelves: { key: string; line: string; publisher: string; entries: CatalogEntry[] }[] = [];
  for (const entry of entries) {
    if (entry.kind !== 'book') continue;
    const key = `${ndlKind(entry)}:${normalizeTitle(ndlSeriesName(entry))}`;
    const line = text(entry.extra.line);
    const publisher = text(entry.extra.publisher);
    const shelf = shelves.find((s) => s.key === key && agrees(s.line, line) && agrees(s.publisher, publisher));
    if (shelf) {
      shelf.entries.push(entry);
      shelf.line ||= line;
      shelf.publisher ||= publisher;
    } else {
      shelves.push({ key, line, publisher, entries: [entry] });
    }
  }
  return shelves
    .map((shelf) => ({ ...shelf, latest: defaultSelection({ entries: shelf.entries }).book! }))
    .sort((a, b) => (b.latest.startDate ?? '').localeCompare(a.latest.startDate ?? ''))
    .map(({ line, publisher, entries: members, latest }) => ({
      title: ndlSeriesName(latest),
      manga: ndlKind(latest) === 'manga',
      line,
      publisher,
      volumes: toVolumes(members, today),
      entries: members,
      latest,
    }));
}
