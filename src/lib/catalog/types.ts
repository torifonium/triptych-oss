// Catalog API shapes (`/api/catalog/*`). Mirrors backend/catalog/dto.py.

import type { FilmTicket } from '../watch/types';

export type CatalogKind = 'anime' | 'manga' | 'novel' | 'web-novel' | 'book';
export type CatalogSort = 'popularity' | 'recent' | 'upcoming' | 'title';
export type CatalogPrecision = 'day' | 'month' | 'year';
/** 作品の原作の媒体（collector が決める。古い collector は返さない）。 */
export type CatalogOrigin = 'novel' | 'manga' | 'anime';

export interface CatalogSourceCount {
  source: string;
  entries: number;
  lastHarvestAt?: string | null;
  errorSlices: number;
}

export interface CatalogStats {
  ready: boolean;
  works: number;
  entries: number;
  links: number;
  sources: CatalogSourceCount[];
  kinds: Partial<Record<CatalogKind, number>>;
  lastLinkAt?: string | null;
}

export interface CatalogWorkSummary {
  id: string;
  title: string;
  kinds: CatalogKind[];
  entryCount: number;
  animeStatus?: string | null;
  firstYear?: number | null;
  lastYear?: number | null;
  nextDate?: string | null;
  nextPrecision?: CatalogPrecision | null;
  nextLabel?: string | null;
  popularity: number;
  /** 原作の媒体の表紙（期で絞った一覧ではその期のアニメの表紙）。 */
  cover?: string | null;
  origin?: CatalogOrigin | null;
}

export interface CatalogWorkPage {
  total: number;
  page: number;
  per: number;
  items: CatalogWorkSummary[];
}

export interface CatalogEntry {
  id: string; // "<source>:<externalId>"
  source: string;
  externalId: string;
  kind: CatalogKind;
  format?: string | null;
  title: string;
  titleNative?: string | null;
  titleRomaji?: string | null;
  titleEnglish?: string | null;
  synonyms: string[];
  status?: string | null;
  startDate?: string | null;
  startPrecision?: CatalogPrecision | null;
  endDate?: string | null;
  endPrecision?: CatalogPrecision | null;
  season?: string | null;
  seasonYear?: number | null;
  episodes?: number | null;
  chapters?: number | null;
  volumes?: number | null;
  genres: string[];
  studios: string[];
  creators: string[];
  popularity?: number | null;
  score?: number | null;
  url?: string | null;
  cover?: string | null;
  /** AniList の source（その行が何を原作にしているか）。返さない collector もある。 */
  sourceMaterial?: string | null;
  extra: Record<string, unknown>;
  linkMethod?: string | null;
  linkConfidence?: number | null;
  /** AniList のタグ（英語）・投稿サイトのタグ。古い collector は返さない。 */
  tags?: string[];
  /** この放送の行と同じ期の AniList の行。中身はその行の extra に入っているので、画面には出さない。 */
  twinOf?: string | null;
}

/** どんな作品か: 作者・公式サイトの紹介文か、Wikipedia の記事の冒頭。 */
export interface WorkIntro {
  source: 'author' | 'official' | 'wikipedia';
  text: string;
  entryId: string;
  title?: string | null;
  url?: string | null;
}

/** 別の作品になっている外伝・スピンオフなど（この作品から見て何か）。 */
export interface RelatedWork extends CatalogWorkSummary {
  relation: 'PARENT' | 'SIDE_STORY' | 'SPIN_OFF' | 'SUMMARY' | 'ALTERNATIVE';
}

export interface CatalogWorkDetail {
  id: string;
  title: string;
  kinds: CatalogKind[];
  /** 次の予定（期の開始・次の話・本の発売）。古い collector は次の4つを返さない。 */
  nextDate?: string | null;
  nextPrecision?: CatalogPrecision | null;
  nextLabel?: string | null;
  intros?: WorkIntro[];
  related?: RelatedWork[];
  entries: CatalogEntry[];
  candidates: CatalogEntry[];
  /** 原作の媒体の表紙。 */
  cover?: string | null;
  origin?: CatalogOrigin | null;
  /** 原作小説の表紙（この作品の小説の本・Web 小説に出す）。 */
  novelCover?: string | null;
  /** 漫画の本編の表紙（この作品の漫画の本に出す）。 */
  mangaCover?: string | null;
}

/** 本・Web 小説の行に出す、原作小説・漫画の表紙。 */
export type OriginCovers = Pick<CatalogWorkDetail, 'novelCover' | 'mangaCover'>;

export interface CatalogQuery {
  q?: string;
  kind?: CatalogKind;
  has?: CatalogKind[];
  status?: 'RELEASING' | 'NOT_YET_RELEASED' | 'FINISHED';
  year?: number;
  season?: 'WINTER' | 'SPRING' | 'SUMMER' | 'FALL';
  sort?: CatalogSort;
  page?: number;
  per?: number;
}

// ---------------------------------------------------------------------------
// カレンダーの重ね表示（GET /api/catalog/events）
// ---------------------------------------------------------------------------

export type CatalogEventKind = 'anime' | 'book';
/** episode は放送中のアニメの次の話（label は「第3話」）。 */
export type CatalogEventType = 'episode' | 'season-start' | 'movie' | 'release' | 'special' | 'tv-film' | 'stream-run';

export interface CatalogEvent {
  clusterId: string;
  entryId: string; // "<source>:<externalId>"
  title: string;
  kind: CatalogEventKind;
  event: CatalogEventType;
  date: string; // YYYY-MM-DD
  /** JST の実時刻 'HH:MM'（放送の話など、分かるものだけ）。 */
  time?: string | null;
  label: string;
  cover?: string | null;
  popularity?: number | null;
  /** 取得した次の話のあと、同じ枠で毎週あると見込んだ話（放送休止などでずれることがある）。 */
  estimated?: boolean;
  /** 一挙配信と、カタログに作品が無い特番の、番組のページ。 */
  url?: string | null;
  /** event = stream-run の時、見るのにチケットか会員登録が要るか。 */
  paid?: boolean;
  /** event = episode の時の話数と全話数（古い collector は返さない）。 */
  episode?: number | null;
  total?: number | null;
}

export interface CatalogEventPage {
  items: CatalogEvent[];
  /** 上限（600 件）で切れたか。 */
  truncated: boolean;
}

export interface CatalogEventQuery {
  from: string; // YYYY-MM-DD
  to: string; // YYYY-MM-DD（from から最大 62 日）
  kinds?: CatalogEventKind[];
}

// ---------------------------------------------------------------------------
// 来期のアニメ（GET /api/catalog/season。形は specs/next-season/design.md が正）
// ---------------------------------------------------------------------------

export interface SeasonVideo {
  id: string;
  title: string | null;
  channel?: string | null;
  kind: string;
  origin: 'auto' | 'manual' | 'anilist';
  /** false: 前の期・別作品（劇場版など）の映像 */
  current: boolean;
}

export interface SeasonSite {
  status: 'ok' | 'none' | 'robots' | 'error';
  checkedAt: string | null;
  manualAt: string | null;
}

/** 見る地域の1局での放送。number は押す番号（'6ch'・'BS211'・'CS333'）。日時は放送日の書き方（24:30）。 */
export interface StationAiring {
  name: string;
  number: string | null;
  date: string;
  time: string;
}

/** 第1話より前に放送する、その作品の特番。stations は1局以上。 */
export interface SpecialProgramme {
  label: string;
  stations: StationAiring[];
}

export interface SeasonItem {
  entryId: string;
  clusterId: string | null;
  title: string;
  cover: string | null;
  format: string | null;
  startDate: string | null;
  startPrecision: string | null;
  broadcast: { date: string | null; time: string | null } | null;
  studios: string[];
  sourceMaterial: string | null;
  popularity: number | null;
  /** 公式サイトの紹介文・ジャンル・スタッフ・声優・X（古い collector は返さない）。 */
  intro?: string | null;
  genres?: string[];
  tags?: string[];
  staff?: [string, string][];
  cast?: [string, string][];
  x?: string | null;
  officialSite: string | null;
  streaming: string[];
  videos: SeasonVideo[];
  site: SeasonSite | null;
  /** 全話数・予約できる日（古い collector は返さない）。 */
  episodes?: number | null;
  reserveFrom?: string | null;
  /** 映画の前売り券（特典つきが先）。古い collector は返さない。 */
  tickets?: FilmTicket[];
  /** 第1話を見る地域で放送する局（番組表に載る3週間前から）と、その前の特番。古い collector は返さない。 */
  stations?: StationAiring[];
  specials?: SpecialProgramme[];
}

/** これから公開されるアニメ映画（日の決まったものが先）。 */
export interface FilmPage {
  /** 前売り券を公式サイトで最後に見た時刻 */
  ticketsAt: string | null;
  items: SeasonItem[];
}

export interface SeasonPage {
  year: number;
  season: 'WINTER' | 'SPRING' | 'SUMMER' | 'FALL';
  collectedAt: string | null;
  notAuto: number;
  items: SeasonItem[];
}
