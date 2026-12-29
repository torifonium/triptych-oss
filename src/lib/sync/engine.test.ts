import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createDB, type Edition, type TriptychDB } from '../db/schema';
import {
  createEdition,
  createManualRelease,
  createRelease,
  createWork,
  getEdition,
  listReleasesByEdition,
  updateEditionSyncHints,
  type CreateEditionInput,
} from '../db/store';
import { resetFeaturesForTest } from '../features';
import { errorMessage, runSync } from './engine';
import { ApiError, UNREACHABLE } from '../api';

// 公開版（AniList・しょぼいカレンダーなし）と同じ状態で動かす。
let db: TriptychDB;
let dbCounter = 0;

beforeEach(() => {
  dbCounter += 1;
  db = createDB(`triptych-sync-test-${dbCounter}-${Date.now()}`);
  localStorage.clear();
  resetFeaturesForTest(false);
});

afterEach(() => {
  vi.unstubAllGlobals();
  resetFeaturesForTest(true);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

// ---------------------------------------------------------------------------
// fetch mock
// ---------------------------------------------------------------------------

class HttpFailure {
  constructor(public status: number) {}
}

const fail = (status = 502) => new HttpFailure(status);
/** collector は動いているが、その先のインターネットにつながらない時の返事 */
const offline = () => Object.assign(new HttpFailure(502), { detail: UNREACHABLE });

type Handler = (url: URL) => unknown;

const DEFAULT_ROUTES: Record<string, Handler> = {
  '/api/syoboi/title': () => ({ status: 'queued' }),
};

function mockFetch(routes: Record<string, Handler>): URL[] {
  const all = { ...DEFAULT_ROUTES, ...routes };
  const calls: URL[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const url = new URL(input, 'http://collector.test');
      calls.push(url);
      const key = Object.keys(all)
        .filter((prefix) => url.pathname.startsWith(prefix))
        .sort((a, b) => b.length - a.length)[0];
      if (!key) throw new Error(`unexpected fetch: ${input}`);
      const reply = all[key](url);
      const status = reply instanceof HttpFailure ? reply.status : 200;
      return { ok: status < 400, status, json: async () => reply } as Response;
    }),
  );
  return calls;
}

const callsTo = (calls: URL[], prefix: string) => calls.filter((u) => u.pathname.startsWith(prefix));

// ---------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------

const NOW = new Date('2026-10-13T03:00:00.000Z'); // JST 2026-10-13 12:00
const at = (iso: string) => () => new Date(iso);

function volume(isbn: string, label: string, date: string, precision = 'day') {
  return { kind: 'volume', label, date, precision, source: 'ndl', externalId: isbn };
}

function ndlDto(releases: unknown[], line = '') {
  return { lines: [{ key: line, label: line || '本編', count: releases.length }], line, releases };
}

function webNovelDto(
  source: 'narou' | 'kakuyomu',
  id: string,
  episodeCount: number,
  lastUpdate: string | null,
  completed = false,
) {
  return {
    source,
    externalId: id,
    title: 'テスト小説',
    url: `https://example.test/${id}`,
    episodeCount,
    completed,
    isShortStory: false,
    lastUpdate,
  };
}

async function setup(
  workTitle: string,
  edition: Omit<CreateEditionInput, 'workId'>,
): Promise<Edition> {
  const work = await createWork({ title: workTitle }, db);
  return createEdition({ status: 'active', ...edition, workId: work.id }, db);
}


// ---------------------------------------------------------------------------
// NDL
// ---------------------------------------------------------------------------

describe('runSync: NDL（文庫・漫画）', () => {
  it('ISBN でマージし、同じ巻ラベルの別 ISBN も別の巻として持ち、繰り返しても日付が往復しない', async () => {
    const ln = await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    const releases = [
      volume('9784867940228', '本好きの下剋上 第三部 領主の養女10', '2026-12-10'),
      volume('9784867940211', '本好きの下剋上 第三部 領主の養女10', '2026-08-01', 'month'),
      volume('9784864723428', '本好きの下剋上 第五部 女神の化身12', '2023-12-09'),
    ];
    mockFetch({ '/api/ndl/series': () => ndlDto(releases) });

    for (let i = 0; i < 3; i += 1) await runSync({ database: db, force: true, now: () => NOW });

    const rows = await listReleasesByEdition(ln.id, db);
    expect(rows).toHaveLength(3);
    const byIsbn = new Map(rows.map((r) => [r.externalId, r]));
    expect(byIsbn.get('9784867940228')).toMatchObject({ date: '2026-12-10', precision: 'day', source: 'ndl' });
    expect(byIsbn.get('9784867940211')).toMatchObject({ date: '2026-08-01', precision: 'month' });
    for (const row of rows) expect(row.dateHistory).toEqual([]);
    // 登録時点で過去の巻は既読、未来の巻は新着
    expect(byIsbn.get('9784864723428')?.seenAt).toBeDefined();
    expect(byIsbn.get('9784867940228')?.seenAt).toBeUndefined();
  });

  it('返ってきた line を syncHints に保存し、以後はその line で引く', async () => {
    const ln = await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([], '') });

    await runSync({ database: db, force: true, now: () => NOW });
    expect(callsTo(calls, '/api/ndl/series')[0].searchParams.has('line')).toBe(false);
    expect((await getEdition(ln.id, db))?.syncHints?.ndlLine).toBe('');

    await runSync({ database: db, force: true, now: () => NOW });
    const second = callsTo(calls, '/api/ndl/series')[1];
    expect(second.searchParams.get('line')).toBe('');
  });

  it('syncHints.ndlLine があればそれを渡し、上書きしない', async () => {
    const ln = await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    await updateEditionSyncHints(ln.id, { ndlLine: 'TOジュニア文庫' }, db);
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([], 'TOジュニア文庫') });

    await runSync({ database: db, force: true, now: () => NOW });

    expect(callsTo(calls, '/api/ndl/series')[0].searchParams.get('line')).toBe('TOジュニア文庫');
    expect((await getEdition(ln.id, db))?.syncHints?.ndlLine).toBe('TOジュニア文庫');
  });

  it('検索で選んだ NDL シリーズの line（externalId の2番目）を初期値にする', async () => {
    const ln = await setup('本好きの下剋上', {
      mediaType: 'light-novel',
      title: '本好き（ジュニア）',
      sourceRefs: [{ source: 'ndl', externalId: 'novel:TOジュニア文庫:本好きの下剋上', url: 'u' }],
    });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([], 'TOジュニア文庫') });

    await runSync({ database: db, force: true, now: () => NOW });

    expect(callsTo(calls, '/api/ndl/series')[0].searchParams.get('line')).toBe('TOジュニア文庫');
    expect((await getEdition(ln.id, db))?.syncHints?.ndlLine).toBe('TOジュニア文庫');
  });

  it('本編（line が空）の NDL シリーズも line= として渡す', async () => {
    await setup('本好きの下剋上', {
      mediaType: 'light-novel',
      title: '本好き',
      sourceRefs: [{ source: 'ndl', externalId: 'novel::本好きの下剋上', url: 'u' }],
    });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([], '') });

    await runSync({ database: db, force: true, now: () => NOW });

    expect(callsTo(calls, '/api/ndl/series')[0].searchParams.get('line')).toBe('');
  });

  it('何も見つからない時は line を保存しない', async () => {
    const ln = await setup('新作', { mediaType: 'manga', title: '新作' });
    mockFetch({ '/api/ndl/series': () => ({ lines: [], line: '', releases: [] }) });

    await runSync({ database: db, force: true, now: () => NOW });

    expect((await getEdition(ln.id, db))?.syncHints).toBeUndefined();
  });

  it('旧ラベル照合時代の行（externalId の無い同期 volume）を消し、手動の巻は残す', async () => {
    const ln = await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    await createRelease(
      { editionId: ln.id, kind: 'volume', label: '本好きの下剋上 10', date: '2026-08-25', source: 'ndl' },
      db,
    );
    await createManualRelease(
      { editionId: ln.id, kind: 'volume', label: '特装版', date: '2026-09-01' },
      db,
    );
    mockFetch({
      '/api/ndl/series': () => ndlDto([volume('9784867940228', '本好きの下剋上 10', '2026-12-10')]),
    });

    await runSync({ database: db, force: true, now: () => NOW });

    const rows = await listReleasesByEdition(ln.id, db);
    expect(rows.map((r) => [r.label, r.externalId, r.origin]).sort()).toEqual(
      [
        ['本好きの下剋上 10', '9784867940228', 'sync'],
        ['特装版', undefined, 'manual'],
      ].sort(),
    );
  });

  it('図書館サーチが答えない時は、カタログの近刊だけ入れてエラーを残し、次に開いた時に取り直す', async () => {
    const manga = await setup('漫画', { mediaType: 'manga', title: '漫画' });
    const dto = { ...ndlDto([volume('9784041170922', '11巻', '2026-12-26')]), error: 'ReadTimeout' };
    mockFetch({ '/api/ndl/series': () => dto });

    const result = await runSync({ database: db, now: () => NOW });

    expect(await listReleasesByEdition(manga.id, db)).toMatchObject([{ date: '2026-12-26' }]);
    expect(result.errors.ndl?.message).toContain('相手先が応答しませんでした');
    expect(result.lastSyncAt).toBeUndefined();
  });

  it('日付の不正な巻があっても、他の巻は取り込みエラーにもしない', async () => {
    const ln = await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    mockFetch({
      '/api/ndl/series': () =>
        ndlDto([
          volume('9784000000001', '壊れた日付', '2026-02-30'),
          volume('9784867940228', '正しい巻', '2026-12-10'),
        ]),
    });

    const result = await runSync({ database: db, force: true, now: () => NOW });

    expect(result.errors.ndl).toBeUndefined();
    const rows = await listReleasesByEdition(ln.id, db);
    expect(rows.map((r) => r.label)).toEqual(['正しい巻']);
  });
});


// ---------------------------------------------------------------------------
// Web 小説
// ---------------------------------------------------------------------------

describe('runSync: Web 小説（なろう・カクヨム）', () => {
  const narouRef = { source: 'narou' as const, externalId: 'n4830bu', url: 'https://ncode.syosetu.com/n4830bu/' };

  it('初回は current を変えずに progress を作り、最新話を既読の1件で持つ', async () => {
    const novel = await setup('本好きの下剋上', { mediaType: 'web-novel', title: 'なろう版', sourceRefs: [narouRef] });
    mockFetch({ '/api/narou/novel/': () => webNovelDto('narou', 'n4830bu', 677, '2026-10-12', true) });

    await runSync({ database: db, force: true, now: () => NOW });

    const edition = await getEdition(novel.id, db);
    expect(edition?.progress).toEqual({ unit: 'part', current: 0, total: 677 });
    expect(edition?.completed).toBe(true);
    const rows = await listReleasesByEdition(novel.id, db);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({
      kind: 'episode',
      label: '第677部分',
      date: '2026-10-12',
      externalId: 'narou:n4830bu:latest',
      source: 'narou',
    });
    expect(rows[0].seenAt).toBeDefined();
  });

  it('話数が増えた時だけ、作り直して新着にする（延期として記録しない）', async () => {
    const novel = await setup('W', { mediaType: 'web-novel', title: 'なろう版', sourceRefs: [narouRef] });
    let count = 10;
    let lastUpdate = '2026-10-01';
    mockFetch({ '/api/narou/novel/': () => webNovelDto('narou', 'n4830bu', count, lastUpdate) });

    await runSync({ database: db, force: true, now: () => NOW });
    const first = (await listReleasesByEdition(novel.id, db))[0];

    // 話数が同じで日付だけ変わった: 新着にも延期にもしない
    lastUpdate = '2026-10-05';
    await runSync({ database: db, force: true, now: () => NOW });
    let rows = await listReleasesByEdition(novel.id, db);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ id: first.id, date: '2026-10-05', origin: 'sync', dateHistory: [] });
    expect(rows[0].seenAt).toBeDefined();

    count = 11;
    lastUpdate = '2026-10-12';
    await runSync({ database: db, force: true, now: () => NOW });
    rows = await listReleasesByEdition(novel.id, db);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ label: '第11部分', date: '2026-10-12', dateHistory: [] });
    expect(rows[0].seenAt).toBeUndefined();
    expect(rows[0].id).not.toBe(first.id);
  });

  it('既存の current と unit は変えず、total だけ更新する', async () => {
    const novel = await setup('W', {
      mediaType: 'web-novel',
      title: 'カクヨム版',
      sourceRefs: [{ source: 'kakuyomu', externalId: '1177354054880238351', url: 'u' }],
      progress: { unit: 'volume', current: 5, total: 10 },
    });
    mockFetch({
      '/api/kakuyomu/work/': () => webNovelDto('kakuyomu', '1177354054880238351', 120, '2026-10-12'),
    });

    await runSync({ database: db, force: true, now: () => NOW });

    expect((await getEdition(novel.id, db))?.progress).toEqual({ unit: 'volume', current: 5, total: 120 });
    const [row] = await listReleasesByEdition(novel.id, db);
    expect(row).toMatchObject({ label: '第120話', externalId: 'kakuyomu:1177354054880238351:latest' });
    expect((await getEdition(novel.id, db))?.completed).toBe(false);
  });

  it('旧エンジンの `第N部分` 行は掃除し、話数が増えていれば新着の1件にまとめる', async () => {
    const novel = await setup('W', {
      mediaType: 'web-novel',
      title: 'なろう版',
      sourceRefs: [narouRef],
      progress: { unit: 'part', current: 9, total: 9 },
    });
    for (const n of [8, 9]) {
      await createRelease(
        { editionId: novel.id, kind: 'episode', label: `第${n}部分`, date: '2026-09-0' + n, source: 'narou' },
        db,
      );
    }
    mockFetch({ '/api/narou/novel/': () => webNovelDto('narou', 'n4830bu', 10, '2026-10-10') });

    await runSync({ database: db, force: true, now: () => NOW });

    const rows = await listReleasesByEdition(novel.id, db);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ label: '第10部分', externalId: 'narou:n4830bu:latest' });
    expect(rows[0].seenAt).toBeUndefined();
    expect((await getEdition(novel.id, db))?.progress).toEqual({ unit: 'part', current: 9, total: 10 });
  });

  it('手動の話は触らない', async () => {
    const novel = await setup('W', { mediaType: 'web-novel', title: 'なろう版', sourceRefs: [narouRef] });
    await createManualRelease(
      { editionId: novel.id, kind: 'episode', label: '書籍化記念SS', date: '2026-10-01' },
      db,
    );
    mockFetch({ '/api/narou/novel/': () => webNovelDto('narou', 'n4830bu', 10, '2026-10-10') });

    await runSync({ database: db, force: true, now: () => NOW });

    const labels = (await listReleasesByEdition(novel.id, db)).map((r) => r.label).sort();
    expect(labels).toEqual(['第10部分', '書籍化記念SS'].sort());
  });
});

describe('runSync: AniList・しょぼいカレンダーなし', () => {
  const off = (database: TriptychDB) => runSync({ database, force: true, now: () => NOW });

  it('/api/anilist を一度も呼ばず、anilist・detect のエラーも残さない', async () => {
    await setup('アニメ', {
      mediaType: 'anime',
      title: 'A',
      sourceRefs: [{ source: 'anilist', externalId: '1', url: 'https://anilist.co/anime/1' }],
    });
    await setup('文庫', { mediaType: 'light-novel', title: 'L' });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([]) });

    const result = await off(db);

    expect(callsTo(calls, '/api/anilist')).toHaveLength(0);
    expect(result.errors.anilist).toBeUndefined();
    expect(result.errors.detect).toBeUndefined();
    expect(result.ran).toBe(true);
  });

  it('検知を明示的に ON にしても走らせない', async () => {
    await setup('文庫', { mediaType: 'light-novel', title: 'L' });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([]) });

    const result = await runSync({ database: db, force: true, now: () => NOW, detect: true, sources: { anilist: true } });

    expect(callsTo(calls, '/api/anilist')).toHaveLength(0);
    expect(result.errors.detect).toBeUndefined();
  });

  it('しょぼいカレンダーの無い collector には、設定で ON にしても問い合わせない', async () => {
    await setup('アニメ', { mediaType: 'anime', title: 'A' });
    const calls = mockFetch({});

    const result = await runSync({ database: db, force: true, now: () => NOW, sources: { syoboi: true } });

    expect(callsTo(calls, '/api/syoboi')).toHaveLength(0);
    expect(result.errors.syoboi).toBeUndefined();
  });

  it('しょぼいカレンダーのある collector には、アニメの版ごとに問い合わせる', async () => {
    resetFeaturesForTest({ anilist: false, syoboi: true });
    await setup('アニメ', { mediaType: 'anime', title: 'A' });
    const calls = mockFetch({});

    await runSync({ database: db, force: true, now: () => NOW });

    expect(callsTo(calls, '/api/syoboi/title')).toHaveLength(1);
  });

  it('全部 OFF でもエラーにせず、同期した時刻を進める', async () => {
    await setup('文庫', { mediaType: 'light-novel', title: 'L' });
    const calls = mockFetch({});
    const sources = { anilist: false, syoboi: false, ndl: false, narou: false, kakuyomu: false };

    const result = await runSync({ database: db, now: () => NOW, sources, detect: false });

    expect(calls).toHaveLength(0);
    expect(result).toMatchObject({ ran: true, errors: {}, lastSyncAt: NOW.toISOString() });
  });

  it('先頭の Web 小説ソースが OFF なら、次の ON のソースで進捗と完結を決める', async () => {
    const edition = await setup('両方', {
      mediaType: 'web-novel',
      title: 'W',
      sourceRefs: [
        { source: 'narou', externalId: 'n1', url: 'u' },
        { source: 'kakuyomu', externalId: 'k1', url: 'u' },
      ],
    });
    mockFetch({ '/api/kakuyomu/work/': () => webNovelDto('kakuyomu', 'k1', 7, '2026-10-01', true) });

    await runSync({ database: db, now: () => NOW, sources: { narou: false } });

    const after = await getEdition(edition.id, db);
    expect(after?.progress).toEqual({ unit: 'episode', current: 0, total: 7 });
    expect(after?.completed).toBe(true);
  });
});


describe('runSync: 足した作品だけ（only）', () => {
  const later = at('2026-10-13T03:10:00.000Z'); // 前の同期の10分後

  it('その Edition だけを1時間以内でも取りに行き、最終同期の時刻は進めない', async () => {
    await setup('前からの漫画', { mediaType: 'manga', title: '前からの漫画' });
    const calls = mockFetch({ '/api/ndl/series': () => ndlDto([volume('9784048117081', '9巻', '2026-12-28')]) });
    await runSync({ database: db, now: () => NOW });
    const added = await setup('足した漫画', { mediaType: 'manga', title: '足した漫画' });
    calls.length = 0;

    const result = await runSync({ database: db, now: later, only: [added.id] });

    expect(calls).toHaveLength(1);
    expect(calls[0].search).toContain(encodeURIComponent('足した漫画'));
    expect(await listReleasesByEdition(added.id, db)).toMatchObject([{ date: '2026-12-28' }]);
    expect(result).toMatchObject({ ran: true, errors: {}, lastSyncAt: NOW.toISOString() });
    // 全部の同期の1時間は、前に全部を取りに行った時から数える
    expect(await runSync({ database: db, now: later })).toMatchObject({ skipped: 'throttled', lastSyncAt: NOW.toISOString() });
  });

  it('取れなければエラーを残し、ほかのソースの前のエラーは消さない', async () => {
    await setup('小説', {
      mediaType: 'web-novel',
      title: 'W',
      sourceRefs: [{ source: 'narou', externalId: 'n1', url: 'u' }],
    });
    mockFetch({ '/api/narou/': () => fail(), '/api/ndl/series': () => fail() });
    await runSync({ database: db, now: () => NOW });
    const added = await setup('足した漫画', { mediaType: 'manga', title: '足した漫画' });

    const result = await runSync({ database: db, now: later, only: [added.id] });

    expect(Object.keys(result.errors).sort()).toEqual(['narou', 'ndl']);
    expect((await db.meta.get('sync'))?.value).toMatchObject({ lastSyncErrors: result.errors });
  });
});

describe('runSync: オフライン', () => {
  const NCODE = [{ source: 'narou' as const, externalId: 'n1111aa', url: 'https://ncode.syosetu.com/n1111aa/' }];

  it('つながらない相手には1回だけ聞き、最終同期は進めず、次は1時間以内でもやり直す', async () => {
    await setup('小説A', { mediaType: 'web-novel', title: '小説A', sourceRefs: NCODE });
    await setup('小説B', {
      mediaType: 'web-novel',
      title: '小説B',
      sourceRefs: [{ ...NCODE[0], externalId: 'n2222bb' }],
    });
    const first = await (async () => {
      mockFetch({ '/api/narou/novel': (u) => webNovelDto('narou', u.pathname.split('/').pop()!, 10, '2026-10-12') });
      return runSync({ database: db, now: () => NOW });
    })();
    expect(first.lastSyncAt).toBe(NOW.toISOString());

    // 2時間後、オフラインで開いた
    let calls = mockFetch({ '/api/narou/novel': offline });
    const cut = await runSync({ database: db, now: at('2026-10-13T05:00:00.000Z') });
    expect(callsTo(calls, '/api/narou/novel')).toHaveLength(1);
    expect(cut.errors.narou).toMatchObject({ unreachable: true });
    expect(cut.lastSyncAt).toBe(NOW.toISOString());

    // つながった。前のエラーは消える
    calls = mockFetch({ '/api/narou/novel': (u) => webNovelDto('narou', u.pathname.split('/').pop()!, 11, '2026-10-13') });
    const back = await runSync({ database: db, now: at('2026-10-13T05:05:00.000Z') });
    expect(callsTo(calls, '/api/narou/novel')).toHaveLength(2);
    expect(back.errors).toEqual({});
  });

  it('同期の直後にオフラインで足した作品も、つながったら1時間を待たずに取りに行く', async () => {
    const work = await setup('小説A', { mediaType: 'web-novel', title: '小説A', sourceRefs: NCODE });
    mockFetch({ '/api/narou/novel': () => webNovelDto('narou', 'n1111aa', 10, '2026-10-12') });
    await runSync({ database: db, now: () => NOW });
    mockFetch({ '/api/narou/novel': offline });
    await runSync({ database: db, now: at('2026-10-13T03:10:00.000Z'), only: [work.id] });
    const calls = mockFetch({ '/api/narou/novel': () => webNovelDto('narou', 'n1111aa', 11, '2026-10-13') });
    const back = await runSync({ database: db, now: at('2026-10-13T03:20:00.000Z') });
    expect(back.ran).toBe(true);
    expect(callsTo(calls, '/api/narou/novel')).toHaveLength(1);
  });

  it('図書館サーチの返事の中の「つながらない」も同じ扱い', async () => {
    await setup('本好きの下剋上', { mediaType: 'light-novel', title: '本好き' });
    mockFetch({ '/api/ndl/series': () => ({ ...ndlDto([]), error: UNREACHABLE }) });
    const { errors } = await runSync({ database: db, now: () => NOW });
    expect(errors.ndl).toMatchObject({ unreachable: true, message: `『本好き』: ${UNREACHABLE}` });
  });
});

describe('errorMessage', () => {
  it('collector の状態コードを言葉にし、つながらない時はそう書く', () => {
    expect(errorMessage(new ApiError(502, '/api/ndl/series: 502'))).toBe('相手先が応答しませんでした（502）');
    expect(errorMessage(new ApiError(429, '/api/ndl/series: 429'))).toBe('問い合わせが多すぎます（429）');
    expect(errorMessage(new ApiError(500, '/x: 500'))).toBe('相手先でエラーが起きました（500）');
    // 403 を返すのは、トークンの無いほかの機器を断る collector だけ（backend/app.py）
    expect(errorMessage(new ApiError(403, '/api/ndl/series: 403'))).toBe('トークンが要ります（403）');
    expect(errorMessage(new TypeError('Failed to fetch'))).toBe('collector に接続できませんでした');
    expect(errorMessage(new Error('壊れた日付'))).toBe('壊れた日付');
  });
});
