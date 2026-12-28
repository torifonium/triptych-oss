// 見る地域の放送局と番号（/api/stations）。どの局が見られるか・何を押すかは collector の表が決める。純関数で vitest 固定。

import type { SpecialProgramme, StationAiring } from './catalog/types';
import type { BroadcastHint, Edition, Release } from './db/schema';
import { formatReleaseDate } from './dates';
import { releaseEpisode } from './components/episode';
import { timeMinutes } from './components/release-view';

export interface StationInfo {
  /** 見る地域（'東京都'）。読めていない時は空 */
  area: string;
  /** covered: その地域の民放の番組が番組表に載っている */
  areas: { name: string; covered: boolean }[];
  /** 局名 → 押す番号（'6ch'・'BS211'・'CS333'） */
  numbers: Record<string, string>;
  /** その地域の地上波（番号の順） */
  local: string[];
  /** ほかの地域の局 */
  elsewhere: string[];
  /** 契約の要る局（WOWOW・AT-X など） */
  pay: string[];
}

/** 読めるまで・古い collector では、番号なしで全部の局を出す。 */
export const NO_STATIONS: StationInfo = Object.freeze({ area: '', areas: [], numbers: {}, local: [], elsewhere: [], pay: [] });

const strings = (value: unknown): string[] => (Array.isArray(value) ? value.filter((v) => typeof v === 'string') : []);

export function normalizeStations(raw: unknown): StationInfo {
  const body = raw as Partial<StationInfo> | null;
  if (!body || typeof body.area !== 'string' || !Array.isArray(body.areas) || typeof body.numbers !== 'object' || !body.numbers) return NO_STATIONS;
  return { area: body.area, areas: body.areas, numbers: body.numbers, local: strings(body.local), elsewhere: strings(body.elsewhere), pay: strings(body.pay) };
}

/** しょぼいカレンダーの局名を、画面と番号の表で使う名前にする（backend/catalog/stations.py の station_name と同じ決まり）。 */
export function stationName(raw: string): string {
  return raw === 'NHK-BS1' ? 'NHK BS' : raw.replace(/(イレブン|トゥエルビ)$/, '');
}

/** 見る地域で見られる番組だけにし、局名をそろえる。配信はそのまま。 */
export function nearbyBroadcasts(broadcasts: readonly BroadcastHint[] | undefined, info: StationInfo): BroadcastHint[] {
  return (broadcasts ?? [])
    .map((b) => (b.isStreaming ? b : { ...b, channel: stationName(b.channel) }))
    .filter((b) => b.isStreaming || !info.elsewhere.includes(b.channel));
}

// 同じ日時に並ぶ時に先に出す局（全国波・在京キー局）。先に書いたものほど優先する。
const KEY_STATIONS = ['NHK総合', 'NHK Eテレ', '日本テレビ', 'TBS', 'フジテレビ', 'テレビ朝日', 'テレビ東京', 'TOKYO MX'];

function stationRank({ name, number }: StationAiring): number {
  const i = KEY_STATIONS.findIndex((key) => name.startsWith(key));
  return i !== -1 ? i : KEY_STATIONS.length + (number?.endsWith('ch') ? 0 : 1); // 地上波を BS・CS より先に
}

/** 番号を付けて並べる。契約の要る局は後ろ、日時の早い順、同じ日時なら地上波が先。 */
export function toStations(list: readonly BroadcastHint[], info: StationInfo): StationAiring[] {
  const pay = (s: StationAiring) => Number(info.pay.includes(s.name));
  return list
    .map((b): StationAiring => ({ name: b.channel, number: info.numbers[b.channel] ?? null, date: b.date, time: b.time }))
    .sort(
      (a, b) =>
        pay(a) - pay(b) || a.date.localeCompare(b.date) || timeMinutes(a.time) - timeMinutes(b.time) || stationRank(a) - stationRank(b) || a.name.localeCompare(b.name, 'ja'),
    );
}

/** まだ始まっていない作品の、第1話を見る地域で放送する局（今日以降の番組のうち、局ごとの最初の回）。 */
export function firstStations(edition: Pick<Edition, 'syncHints'>, info: StationInfo): StationAiring[] {
  const first = new Map<string, BroadcastHint>();
  for (const b of nearbyBroadcasts(edition.syncHints?.broadcasts, info)) {
    if (!b.isStreaming && b.episode !== undefined && !first.has(b.channel)) first.set(b.channel, b); // 保存は日時順。話数の無い番組は特番
  }
  return toStations([...first.values()], info);
}

/** その回を見る地域で放送する局。日時が合う番組、無ければ同じ話数の番組（予定の日時がほかの局や先行配信のものだった時）。 */
export function episodeStations(
  release: Pick<Release, 'kind' | 'date' | 'time' | 'externalId' | 'label'>,
  edition: Pick<Edition, 'syncHints'> | undefined,
  info: StationInfo,
): StationAiring[] {
  if (release.kind !== 'episode') return [];
  const onAir = nearbyBroadcasts(edition?.syncHints?.broadcasts, info).filter((b) => !b.isStreaming);
  const same = onAir.filter((b) => b.date === release.date && b.time === release.time);
  const episode = releaseEpisode(release);
  return toStations(same.length > 0 ? same : onAir.filter((b) => episode !== null && b.episode === episode), info);
}

/** 「TOKYO MX 9ch」 */
export const stationText = (s: Pick<StationAiring, 'name' | 'number'>): string => (s.number ? `${s.name} ${s.number}` : s.name);

/** 先頭の局（または lead）と日時が違う局にだけ添える日時。「1/8(金) 23:30」 */
export function otherTime(s: StationAiring, lead: { date: string; time?: string | null }): string | null {
  return s.date === lead.date && (!lead.time || s.time === lead.time) ? null : formatReleaseDate({ date: s.date, time: s.time });
}

/** 「TOKYO MX 9ch・BS11 BS211 1/8(金) 23:30」（予定表への書き出しなど、文字だけの所） */
export function stationsText(list: readonly StationAiring[], lead: { date: string; time?: string | null } = list[0]): string {
  return list.map((s) => [stationText(s), otherTime(s, lead)].filter(Boolean).join(' ')).join('・');
}

/** 第1話の放送と、その前の特番。 */
export interface FirstEpisode {
  date: string;
  time: string | null;
  stations: StationAiring[];
  specials: SpecialProgramme[];
}
