import { describe, expect, it } from 'vitest';
import type { BroadcastHint } from './db/schema';
import { episodeStations, firstStations, NO_STATIONS, normalizeStations, stationName, stationsText, type StationInfo } from './stations';

const info: StationInfo = {
  area: '東京都',
  areas: [{ name: '東京都', covered: true }],
  numbers: { 'TOKYO MX': '9ch', BS11: 'BS211' },
  local: ['TOKYO MX'],
  elsewhere: ['MBS毎日放送'],
  pay: ['AT-X'],
};
const on = (channel: string, date: string, time: string, episode?: number, isStreaming = false): BroadcastHint => ({ channel, date, time, isStreaming, ...(episode ? { episode } : {}) });
const edition = (broadcasts: BroadcastHint[]) => ({ syncHints: { broadcasts } });
const ep3 = { kind: 'episode' as const, date: '2027-01-18', time: '24:30', label: '第3話', externalId: '1:3' };

describe('episodeStations', () => {
  it('予定と同じ日時の番組を、見る地域の局だけ番号つきで', () => {
    const e = edition([on('MBS毎日放送', '2027-01-18', '24:30', 3), on('TOKYO MX', '2027-01-18', '24:30', 3), on('BS11イレブン', '2027-01-19', '23:00', 3), on('ABEMA', '2027-01-18', '24:30', 3, true)]);
    expect(stationsText(episodeStations(ep3, e, info), ep3)).toBe('TOKYO MX 9ch');
  });

  it('予定の日時に見る地域の番組が無ければ、同じ話数の番組を日時つきで', () => {
    const e = edition([on('MBS毎日放送', '2027-01-18', '24:30', 3), on('TOKYO MX', '2027-01-18', '23:30', 2), on('TOKYO MX', '2027-01-20', '23:30', 3)]);
    expect(stationsText(episodeStations(ep3, e, info), ep3)).toBe('TOKYO MX 9ch 1/20(水) 23:30');
    expect(episodeStations({ ...ep3, externalId: '1:9' }, e, info)).toEqual([]);
  });

  it('話の予定でなければ出さない。番組が無くても壊れない', () => {
    expect(episodeStations({ ...ep3, kind: 'stream-start' }, edition([on('TOKYO MX', '2027-01-18', '24:30', 3)]), info)).toEqual([]);
    expect(episodeStations(ep3, undefined, info)).toEqual([]);
  });
});

it('firstStations: 局ごとの最初の回。地上波が先、契約の要る局は早くても後ろ。話数の無い番組は特番なので数えない', () => {
  const e = edition([
    on('TOKYO MX', '2027-01-02', '21:00'),
    on('AT-X', '2027-01-03', '22:00', 1),
    on('BS11イレブン', '2027-01-04', '24:30', 1),
    on('TOKYO MX', '2027-01-04', '24:30', 1),
    on('MBS毎日放送', '2027-01-05', '26:30', 1),
    on('TOKYO MX', '2027-01-11', '24:30', 2),
  ]);
  expect(stationsText(firstStations(e, info))).toBe('TOKYO MX 9ch・BS11 BS211・AT-X 1/3(日) 22:00');
});

it('局名を番号の表の名前にそろえる', () => {
  expect(['BS11イレブン', 'BS12トゥエルビ', 'NHK-BS1', 'TBS'].map(stationName)).toEqual(['BS11', 'BS12', 'NHK BS', 'TBS']);
});

it('形の違う応答は、番号なしに倒す', () => {
  expect(normalizeStations(null)).toBe(NO_STATIONS);
  expect(normalizeStations({ area: '東京都' })).toBe(NO_STATIONS);
  expect(normalizeStations({ ...info, local: undefined })).toEqual({ ...info, local: [] });
  expect(normalizeStations({ ...info, pay: 1 })).toEqual({ ...info, pay: [] });
});
