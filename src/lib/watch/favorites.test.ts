import { describe, expect, it } from 'vitest';
import type { Edition, Release, Work } from '../db/schema';
import { countdownHead, favorites } from './favorites';
import type { WatchItem } from './types';

const TODAY = '2026-12-14';

const watch = (over: Partial<WatchItem>): WatchItem => ({
  entryId: 'anilist:1',
  clusterId: 'anilist:1',
  title: '作品',
  cover: null,
  firstBroadcast: null,
  stations: [],
  specials: [],
  reserveFrom: null,
  finalEpisode: null,
  episodes: null,
  film: false,
  releaseDate: null, nextEpisode: null,
  tickets: [],
  reservedAt: null,
  clearedAt: null,
  reminders: [],
  ...over,
});
const reserve = (state: 'upcoming' | 'due' | 'done', from: string, until: string) => ({ kind: 'reserve' as const, state, from, until: { date: until, time: '24:00' } });
const only = (item: WatchItem) => favorites([item], [], [], [], TODAY)[0];

describe('favorites: 絶対見る', () => {
  it('これから始まる作品には、第1話の日付・局と放送前の特番を添える。始まった後は添えない', () => {
    const stations = [{ name: 'TOKYO MX', number: '9ch', date: '2027-01-05', time: '24:00' }];
    const specials = [{ label: '直前特番', stations: [{ ...stations[0], date: '2027-01-02', time: '21:00' }] }];
    const coming = { firstBroadcast: { date: '2027-01-05', time: '24:00' }, stations, specials, reminders: [reserve('upcoming', '2026-12-29', '2027-01-05')] };
    expect(only(watch(coming))).toMatchObject({ label: '予約開始', days: 15, first: { date: '2027-01-05', time: '24:00', stations, specials } });
    expect(only(watch({ ...coming, firstBroadcast: { date: '2026-12-07', time: '24:00' }, reminders: [], nextEpisode: { date: '2026-12-14', time: '24:00', episode: 2 } })).first).toBeNull();
  });

  it('予約開始 → しめきり → 初回 → 次の話 → 連続録画を消す、の順に次の予定を出す', () => {
    const nextEpisode = { date: '2026-12-18', time: '24:00', episode: 1 };
    expect(only(watch({ reminders: [reserve('upcoming', '2026-12-29', '2027-01-05')] }))).toMatchObject({ label: '予約開始', when: '12/29', days: 15 });
    expect(only(watch({ reminders: [reserve('due', '2026-12-11', '2026-12-18')] }))).toMatchObject({ label: '予約のしめきり', when: '12/18 24:00', days: 4, deadlineToday: false });
    expect(only(watch({ reminders: [reserve('due', '2026-12-07', TODAY)] }))).toMatchObject({ days: 0, deadlineToday: true });
    expect(only(watch({ nextEpisode, reminders: [reserve('done', '2026-12-11', '2026-12-18')] }))).toMatchObject({ label: '第1話', when: '12/18 24:00', days: 4 });
    expect(only(watch({ reminders: [{ kind: 'clear', state: 'due', from: '2026-12-13' }] }))).toMatchObject({ label: '連続録画を消す', days: 0 });
    expect(only(watch({ reminders: [{ kind: 'clear', state: 'done', from: '2026-12-13' }] }))).toBeUndefined();
    expect(only(watch({}))).toMatchObject({ label: '放送日はまだ未定', days: null });
  });

  it('映画は公開日まで、公開後は公開中', () => {
    const film = { film: true, releaseDate: '2027-03-26' };
    expect(only(watch(film))).toMatchObject({ label: '映画の公開', when: '3/26', days: 102, note: null });
    expect(only(watch({ film: true, releaseDate: '2026-12-11' }))).toMatchObject({ label: '映画・公開中', when: '12/11〜', days: null });
    expect(only(watch({ film: true }))).toMatchObject({ label: '公開日はまだ未定', days: null });
    const seat = { kind: 'seat' as const, state: 'upcoming' as const, from: '2027-03-24', fromTime: '00:00' };
    const ticket = (state: 'upcoming' | 'due', from: string, quiet = false) => ({ kind: 'ticket' as const, state, from, ticketId: 'a', quiet });
    expect(only(watch({ ...film, reminders: [ticket('upcoming', '2026-12-18'), seat] }))).toMatchObject({ label: '前売り券の発売', note: '特典つき', days: 4 });
    expect(only(watch({ ...film, reminders: [ticket('due', '2026-12-04'), seat] }))).toMatchObject({ label: '座席の予約開始', note: '前売り券 発売中', when: '3/24 0:00', days: 100 });
    expect(only(watch({ ...film, reminders: [ticket('due', '2026-12-04', true), { ...seat, state: 'due' }] }))).toMatchObject({ label: '映画の公開', note: '座席の予約受付中' });
  });

  it('収集した次の放送が過ぎていたら同じ曜日で先へ送り、最終話を過ぎたら出さない', () => {
    const airing = { nextEpisode: { date: '2026-12-09', time: '23:00', episode: 11 }, reminders: [reserve('due', '2026-09-25', '2026-10-02')] };
    expect(only(watch({ ...airing, episodes: 12 }))).toMatchObject({ label: '第12話／全12話', note: '最終話', when: '12/16 23:00', days: 2 });
    expect(only(watch({ ...airing, episodes: 11 }))).toBeUndefined();
    expect(only(watch({ nextEpisode: { date: TODAY, time: null, episode: 3 } }))).toMatchObject({ label: '第3話', days: 0 });
  });
});

describe('favorites: 見ている・読んでいる', () => {
  const edition = (id: string, over: Partial<Edition> = {}) => ({ id, workId: `w-${id}`, status: 'active', mediaType: 'anime', title: id, sourceRefs: [], ...over }) as unknown as Edition;
  const release = (editionId: string, date: string, over: Partial<Release> = {}) => ({ id: `${editionId}-${date}`, editionId, date, kind: 'episode', label: '第11話', ...over }) as unknown as Release;

  it('次の予定だけを日数の少ない順に。気になるだけ・終わったもの・絶対見ると同じ作品は出さない。付けた直後は日付なしで出す', () => {
    const rows = favorites(
      [watch({ entryId: 'anilist:9', title: '未定' })],
      [
        edition('book', { mediaType: 'manga' }),
        edition('show', { syncHints: { episodes: 12 } } as Partial<Edition>),
        edition('plan', { status: 'plan' }),
        edition('ended'),
        edition('fresh'),
        edition('same', { sourceRefs: [{ source: 'anilist', externalId: '9' }] } as Partial<Edition>),
      ],
      [
        release('show', '2026-12-07', { label: '第10話' }),
        release('ended', '2026-12-07', { label: '第12話' }),
        release('show', '2026-12-15'),
        release('show', '2026-12-22', { label: '第12話' }),
        release('book', '2026-12-25', { kind: 'volume', label: '3' }),
        release('plan', '2026-12-15'),
        release('same', '2026-12-15'),
      ],
      [{ id: 'w-show', title: '番組' } as Work],
      TODAY,
    );
    expect(rows.map((r) => [r.title, r.label, r.note, r.days])).toEqual([
      ['番組', '第11話／全12話', 'あと1話', 1],
      ['book', '3巻', null, 11],
      ['未定', '放送日はまだ未定', null, null],
      ['fresh', '日付は次の更新で入ります', null, null],
    ]);
  });

  it('0時〜5時でも「あと何日」は日付で数える。前の日の深夜の回は、5時までは今日として残す', () => {
    // 12/15 の 1 時（放送日ではまだ 12/14）
    const at1am = (item: WatchItem) => favorites([item], [], [], [], TODAY, '2026-12-15')[0];
    const coming = { firstBroadcast: { date: '2026-12-23', time: '21:25' } };
    expect(at1am(watch({ ...coming, reminders: [reserve('upcoming', '2026-12-16', '2026-12-23')] }))).toMatchObject({ label: '予約開始', days: 1 });
    expect(at1am(watch({ ...coming, reminders: [reserve('due', '2026-12-08', '2026-12-15')] }))).toMatchObject({ label: '予約のしめきり', days: 0, deadlineToday: true });
    expect(at1am(watch({ nextEpisode: { date: TODAY, time: '25:30', episode: 3 } }))).toMatchObject({ label: '第3話', days: 0 });
    expect(at1am(watch({ nextEpisode: { date: '2026-12-15', time: '24:30', episode: 3 } }))).toMatchObject({ days: 0 });
    const rows = favorites([], [edition('show')], [release('show', '2026-12-16')], [], TODAY, '2026-12-15');
    expect(rows[0].days).toBe(1);
  });

  it('日数の前に、何までの日数かを書く', () => {
    const head = (label: string, days: number | null) => countdownHead({ label, days });
    expect(['予約開始', '予約のしめきり', '映画の公開', '前売り券の発売', '次の放送'].map((l) => head(l, 2))).toEqual([
      '予約開始まで',
      '予約のしめきりまで',
      '映画の公開まで',
      '前売り券の発売まで',
      '次の放送まで',
    ]);
    expect(head('第11話／全12話', 2)).toBe('第11話／全12話');
    expect(head('予約開始', 0)).toBe('予約開始'); // 「予約開始 今日」
    expect(head('放送日はまだ未定', null)).toBe('放送日はまだ未定');
  });

  it('0時〜5時は、放送の終わっていないアニメ・本・映画を、それぞれの日付で残す', () => {
    const rows = favorites(
      [watch({ title: '映画', film: true, releaseDate: '2026-12-16' })],
      [edition('book', { mediaType: 'manga' }), edition('out', { mediaType: 'light-novel' }), edition('show')],
      [release('book', '2026-12-16', { kind: 'volume', label: '3' }), release('out', TODAY, { kind: 'volume', label: '1' }), release('show', TODAY)],
      [],
      TODAY,
      '2026-12-15',
    );
    expect(rows.map((r) => [r.title, r.days])).toEqual([
      ['show', 0],
      ['映画', 1],
      ['book', 1],
    ]);
  });
});
