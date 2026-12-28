import { describe, expect, it } from 'vitest';
import type { Edition, Release } from '../db/schema';
import type { WatchItem } from '../watch/types';
import { daySections } from './category';
import { markedReserveReminders, remindersByDate, watchCalendarReminders } from './reminders';

const item = (over: Partial<WatchItem> = {}): WatchItem => ({
  entryId: 'anilist:1',
  clusterId: 'c1',
  title: '作品',
  cover: null,
  firstBroadcast: { date: '2027-01-03', time: '24:00' },
  stations: [{ name: 'TOKYO MX', number: '9ch', date: '2027-01-03', time: '24:00' }],
  specials: [],
  reserveFrom: '2026-12-27',
  finalEpisode: null,
  episodes: 12,
  film: false,
  releaseDate: null, nextEpisode: null,
  tickets: [],
  reservedAt: null,
  clearedAt: null,
  reminders: [
    { kind: 'reserve', state: 'upcoming', from: '2026-12-27' },
    { kind: 'clear', state: 'upcoming', from: '2027-03-29' },
  ],
  ...over,
});

describe('watchCalendarReminders', () => {
  it('録画の予約の知らせには、第1話の局と番号を添える', () => {
    expect(watchCalendarReminders([item()]).map((r) => [r.kind, r.first?.stations[0].number])).toEqual([['reserve-open', '9ch'], ['reserve-last', '9ch'], ['clear', undefined]]);
  });

  it('予約開始・初回（予約しめきり）・連続録画を消す日を出す', () => {
    const list = watchCalendarReminders([item()]);
    expect(list.map((r) => [r.date, r.kind, r.label])).toEqual([
      ['2026-12-27', 'reserve-open', '予約開始'],
      ['2027-01-03', 'reserve-last', '初回・予約しめきり'],
      ['2027-03-29', 'clear', '連続録画を消す'],
    ]);
    expect(list[1].time).toBe('24:00');
    expect(list[0].href).toBe('#/catalog/c1');
  });
  it('予約済みは薄く、分からない日は出さない', () => {
    const done = watchCalendarReminders([
      item({ reserveFrom: null, firstBroadcast: null, reminders: [{ kind: 'clear', state: 'done', from: '2027-03-29' }] }),
    ]);
    expect(done).toHaveLength(1);
    expect(done[0].muted).toBe(true);
  });
});

describe('映画の知らせ', () => {
  const ticket = { name: 'ムビチケ', price: 1500, saleFrom: '2026-12-11', saleFromTime: '10:00', saleUntil: null, saleUntilTime: null, hasBonus: true, bonus: 'シール', limited: true, page: null, mark: null };
  it('前売り券の発売（特典の中身つき）・最終日・座席の予約開始・公開日', () => {
    const film = item({
      film: true, firstBroadcast: null, reserveFrom: null, releaseDate: '2027-03-05',
      tickets: [{ ...ticket, id: 'a' }, { ...ticket, id: 'b', saleUntil: '2026-12-31', hasBonus: false, bonus: null }],
      reminders: [
        { kind: 'ticket', state: 'due', from: '2026-12-11', ticketId: 'a' },
        { kind: 'ticket', state: 'due', from: '2026-12-11', ticketId: 'b', quiet: true },
        { kind: 'seat', state: 'upcoming', from: '2027-03-02', fromTime: '18:00', theater: 'テスト館' },
        { kind: 'seat', state: 'upcoming', from: '2027-03-03', fromTime: '00:00', theater: 'TOHO' },
      ],
    });
    expect(watchCalendarReminders([film]).map((r) => [r.date, r.label, r.title, r.muted])).toEqual([
      ['2026-12-11', '前売り券 発売', '作品　特典：シール（数量限定）', false],
      ['2026-12-11', '前売り券 発売', '作品', true], // 特典なしは静かに、最終日も出さない
      ['2027-03-02', '座席の予約開始（目安）', '作品　テスト館', false],
      ['2027-03-03', '座席の予約開始（目安）', '作品　TOHO', false],
      ['2027-03-05', '映画の公開', '作品', false],
    ]);
  });
});

const edition = (over: Partial<Edition> = {}): Edition => ({
  id: 'e1',
  workId: 'w1',
  mediaType: 'anime',
  title: 'T',
  sourceRefs: [{ source: 'anilist', externalId: '1', url: '' }],
  status: 'plan',
  linkSource: 'auto',
  createdAt: '',
  updatedAt: '',
  ...over,
});
const start = (over: Partial<Release> = {}): Release => ({
  id: 'r1',
  editionId: 'e1',
  kind: 'season-start',
  label: '',
  date: '2027-01-10',
  dateHistory: [],
  source: 'anilist',
  createdAt: '',
  updatedAt: '',
  ...over,
});

describe('markedReserveReminders', () => {
  const works = new Map([['w1', { title: '題名' }]]);
  const run = (r: Release[], e: Edition, watched = new Set<string>()) =>
    markedReserveReminders(r, new Map([[e.id, e]]), works, watched, '2026-12-09');

  it('印のあるアニメの未来の放送開始の7日前に、小さく予約開始', () => {
    const [r] = run([start()], edition());
    expect(r).toMatchObject({ date: '2027-01-03', label: '予約開始', muted: true, title: '題名' });
  });
  it('見る地域の第1話が番組表にあれば、その7日前に、局を添えて', () => {
    const broadcasts = [{ channel: 'TOKYO MX', date: '2027-01-14', time: '24:00', isStreaming: false, episode: 1 }];
    const info = { area: '東京都', areas: [], numbers: { 'TOKYO MX': '9ch' }, local: [], elsewhere: [], pay: [] };
    const e = edition({ syncHints: { broadcasts } });
    const [r] = markedReserveReminders([start()], new Map([[e.id, e]]), works, new Set(), '2026-12-09', info);
    expect([r.date, r.first?.stations[0].number]).toEqual(['2027-01-07', '9ch']);
  });
  it('絶対見る・印なし・過去・放送開始でないものは出さない', () => {
    expect(run([start()], edition(), new Set(['anilist:1']))).toEqual([]);
    expect(run([start()], edition({ status: 'done' }))).toEqual([]);
    expect(run([start({ date: '2026-12-01' })], edition())).toEqual([]);
    expect(run([start({ kind: 'episode' })], edition())).toEqual([]);
    expect(run([start()], edition({ mediaType: 'manga' }))).toEqual([]);
    expect(run([start()], edition({ syncHints: { format: 'MOVIE' } }))).toEqual([]); // 映画は録画しない
  });
});

describe('番組の段に入る', () => {
  it('知らせは番組の段だけに入り、件数に数える', () => {
    const reminders = watchCalendarReminders([item()]);
    const day = remindersByDate(reminders).get('2026-12-27') ?? [];
    const sections = daySections([], [], new Map(), day);
    expect(sections.map((s) => [s.category, s.count, s.reminders.length])).toEqual([['program', 1, 1]]);
  });
});
