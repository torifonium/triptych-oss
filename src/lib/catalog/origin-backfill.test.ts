import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api';
import { backfillFromCatalog, withoutSeason, type CatalogBackfill } from './origin-backfill';
import type { CatalogWorkSummary } from './types';

const summary = (id: string, title: string, origin: CatalogWorkSummary['origin']): CatalogWorkSummary => ({
  id,
  title,
  kinds: ['anime'],
  entryCount: 1,
  popularity: 1,
  origin,
});

type Mocked = { [K in keyof CatalogBackfill]: ReturnType<typeof vi.fn> };

function deps(over: Partial<CatalogBackfill> = {}): CatalogBackfill & Mocked {
  return {
    search: vi.fn(async (title: string) => [summary(`anilist:${title}`, title, 'novel')]),
    detail: vi.fn(async (id: string) => ({ id, origin: 'novel', novelCover: 'https://img/ln.jpg', mangaCover: 'https://img/manga.jpg' })),
    update: vi.fn(async () => {}),
    setCover: vi.fn(async () => true),
    recentlyTried: vi.fn(() => false),
    markTried: vi.fn(async () => {}),
    ...over,
  } as never;
}

describe('withoutSeason', () => {
  it('末尾の期の印（第2期・Season 2・2nd Season）だけ外す', () => {
    expect(withoutSeason('薬屋のひとりごと 第2期')).toBe('薬屋のひとりごと');
    expect(withoutSeason('ゆるキャン△ SEASON３')).toBe('ゆるキャン△');
    expect(withoutSeason('Re:ゼロ 2nd Season')).toBe('Re:ゼロ');
    expect(withoutSeason('3期生の話')).toBe('3期生の話');
  });
});

describe('backfillFromCatalog', () => {
  it('原作の媒体と、表紙の無い文庫・漫画の Edition を同じ題名のカタログ作品から埋める（アニメ・Web は触らない）', async () => {
    const d = deps();
    const result = await backfillFromCatalog(
      [{ id: 'w1', title: '薬屋のひとりごと' }],
      [
        { id: 'ln', workId: 'w1', mediaType: 'light-novel', title: '薬屋のひとりごと' },
        { id: 'mg', workId: 'w1', mediaType: 'manga', title: '薬屋のひとりごと' },
        { id: 'an', workId: 'w1', mediaType: 'anime', title: '薬屋のひとりごと' },
        { id: 'web', workId: 'w1', mediaType: 'web-novel', title: '薬屋のひとりごと' },
      ],
      d,
    );
    expect(result).toEqual({ works: 1, covers: 2 });
    expect(d.update).toHaveBeenCalledWith('w1', { origin: 'novel', catalogId: 'anilist:薬屋のひとりごと' });
    expect(d.setCover).toHaveBeenCalledWith('ln', 'https://img/ln.jpg');
    expect(d.setCover).toHaveBeenCalledWith('mg', 'https://img/manga.jpg');
    expect(d.markTried).toHaveBeenCalledWith('w1');
  });

  it('Edition の参照（ncode など）の行がカタログにあれば、その作品にする（題名では探さない）', async () => {
    const d = deps({
      detail: vi.fn(async (id: string) => {
        if (id !== 'narou:n1ab') throw new ApiError(404, 'x', 'work not found');
        return { id: 'anilist:7', origin: 'novel' as const, entries: [] };
      }),
    });
    await backfillFromCatalog(
      [{ id: 'w1', title: '桜' }],
      [
        // 文庫の参照は棚の名前なので、行の ID にならない
        { id: 'ln', workId: 'w1', mediaType: 'light-novel', title: '桜', sourceRefs: [{ source: 'ndl', externalId: 'novel::桜', url: '' }] },
        { id: 'an', workId: 'w1', mediaType: 'anime', title: '桜', sourceRefs: [{ source: 'syoboi', externalId: '404', url: '' }] },
        { id: 'web', workId: 'w1', mediaType: 'web-novel', title: '桜', sourceRefs: [{ source: 'narou', externalId: 'n1ab', url: '' }] },
      ],
      d,
    );
    expect(d.update.mock.calls).toEqual([['w1', { origin: 'novel', catalogId: 'anilist:7' }]]);
    expect(d.detail.mock.calls.map(([id]) => id)).toEqual(['syoboi:404', 'narou:n1ab']);
    expect(d.search).not.toHaveBeenCalled();
  });

  it('控えの ID がカタログから消えても、Edition の参照の行が残っていれば付け替える', async () => {
    const d = deps({
      detail: vi.fn(async (id: string) => {
        if (id !== 'kakuyomu:1') throw new ApiError(404, 'x', 'work not found');
        return { id, origin: null };
      }),
    });
    await backfillFromCatalog(
      [{ id: 'w1', title: '桜', catalogId: 'narou:n1ab' }],
      [{ id: 'web', workId: 'w1', mediaType: 'web-novel', title: '桜', sourceRefs: [{ source: 'narou', externalId: 'n1ab', url: '' }, { source: 'kakuyomu', externalId: '1', url: '' }] }],
      d,
    );
    expect(d.update.mock.calls).toEqual([['w1', { catalogId: 'kakuyomu:1' }]]);
    expect(d.search).not.toHaveBeenCalled();
  });

  it('控えの ID も参照の行も無ければ、題名で探し直す（別の Mac で作り直したカタログなど）', async () => {
    const d = deps({
      search: vi.fn(async () => [summary('ndl:2', '桜', null)]),
      detail: vi.fn(async (id: string) => {
        if (id !== 'ndl:2') throw new ApiError(404, 'x', 'work not found');
        return { id, origin: null };
      }),
    });
    await backfillFromCatalog(
      [{ id: 'w1', title: '桜', catalogId: 'ndl:1' }],
      [{ id: 'ln', workId: 'w1', mediaType: 'light-novel', title: '桜', sourceRefs: [{ source: 'ndl', externalId: 'novel::桜', url: '' }] }],
      d,
    );
    expect(d.update.mock.calls).toEqual([['w1', { catalogId: 'ndl:2' }]]);
  });

  it('題名が同じでも、同じサイトの別の Web 小説なら別の作品（結び付けない）', async () => {
    const web = (externalId: string) => [{ id: 'web', workId: 'w1', mediaType: 'web-novel' as const, title: '桜', sourceRefs: [{ source: 'narou' as const, externalId, url: '' }] }];
    const found = (source: string) =>
      deps({
        search: vi.fn(async () => [summary('hit', '桜', null)]),
        detail: vi.fn(async (id: string) => {
          if (id !== 'hit') throw new ApiError(404, 'x', 'work not found');
          return { id, origin: null, entries: [{ source }] };
        }) as never,
      });
    const other = found('narou');
    expect(await backfillFromCatalog([{ id: 'w1', title: '桜' }], web('n1ab'), other)).toEqual({ works: 0, covers: 0 });
    expect(other.markTried).toHaveBeenCalledWith('w1');
    const book = found('ndl'); // 書籍版だけがカタログにある
    await backfillFromCatalog([{ id: 'w1', title: '桜' }], web('n1ab'), book);
    expect(book.update.mock.calls).toEqual([['w1', { catalogId: 'hit' }]]);
  });

  it('カタログのまとめ直しで ID や原作の媒体が変わった作品は、今のものに合わせる（題名では探さない）', async () => {
    const d = deps({ detail: vi.fn(async () => ({ id: 'anilist:175', origin: 'manga' as const })) });
    const result = await backfillFromCatalog(
      [
        { id: 'w1', title: '結界の宿', origin: 'novel', catalogId: 'anilist:197' },
        { id: 'w2', title: '同じ宿', origin: 'manga', catalogId: 'anilist:175' },
      ],
      [],
      d,
    );
    expect(result).toEqual({ works: 1, covers: 0 });
    expect(d.update.mock.calls).toEqual([['w1', { origin: 'manga', catalogId: 'anilist:175' }]]);
    expect(d.search).not.toHaveBeenCalled();
  });

  it('カタログから消えた作品は飛ばして、次の作品へ進む', async () => {
    const d = deps({
      search: vi.fn(async () => []),
      detail: vi.fn(async (id: string) => {
        if (id === 'gone') throw new ApiError(404, 'x', 'work not found');
        return { id, origin: 'novel' as const };
      }),
    });
    await backfillFromCatalog([{ id: 'a', title: 'A', catalogId: 'gone' }, { id: 'b', title: 'B', catalogId: 'b' }], [], d);
    expect(d.markTried.mock.calls).toEqual([['a'], ['b']]);
    expect(d.update.mock.calls).toEqual([['b', { origin: 'novel' }]]);
  });

  it('表紙のある Edition・本人が外した表紙は触らない', async () => {
    const d = deps();
    const result = await backfillFromCatalog(
      [{ id: 'w1', title: 'アオのハコ', origin: 'novel', catalogId: 'anilist:1' }],
      [
        { id: 'mg', workId: 'w1', mediaType: 'manga', title: 'アオのハコ', coverUrl: 'https://img/mine.jpg' },
        { id: 'ln', workId: 'w1', mediaType: 'light-novel', title: 'アオのハコ', syncHints: { coverCleared: true } },
      ],
      d,
    );
    expect(result).toEqual({ works: 0, covers: 0 });
    expect(d.setCover).not.toHaveBeenCalled();
  });

  it('外伝など題名の違う Edition には本編の表紙を入れない', async () => {
    const d = deps();
    await backfillFromCatalog(
      [{ id: 'w1', title: '薬屋のひとりごと', origin: 'novel' }],
      [{ id: 'side', workId: 'w1', mediaType: 'light-novel', title: '薬屋のひとりごと外伝 小蘭回想録' }],
      d,
    );
    expect(d.setCover).not.toHaveBeenCalled();
  });

  it('期の付いた題名の Work も、期を外した題名のカタログ作品に当てる', async () => {
    const d = deps({ search: vi.fn(async () => [summary('anilist:1', '薬屋のひとりごと', 'novel')]) });
    expect(await backfillFromCatalog([{ id: 'w1', title: '薬屋のひとりごと 第2期' }], [], d)).toEqual({ works: 1, covers: 0 });
  });

  it('同じ題名の作品が2つ以上: 原作がそろっていれば無い分だけ埋め（ID は決めない）、食い違う時は推測しない', async () => {
    const two = (origin: 'manga' | 'novel') => vi.fn(async () => [summary('a', 'ホワイト', 'manga'), summary('b', 'ホワイト', origin)]);
    const bare = [{ id: 'ln', workId: 'w1', mediaType: 'light-novel' as const, title: 'ホワイト' }];
    const same = deps({ search: two('manga'), detail: vi.fn(async (id: string) => ({ id, origin: 'manga' as const, novelCover: 'https://img/a.jpg' })) });
    await backfillFromCatalog([{ id: 'w1', title: 'ホワイト' }, { id: 'w2', title: 'ホワイト', origin: 'novel' }], bare, same);
    expect(same.update.mock.calls).toEqual([['w1', { origin: 'manga' }]]);
    expect(same.setCover).not.toHaveBeenCalled(); // どちらの作品か分からないので、表紙は入れない

    const apart = deps({ search: two('novel') });
    expect(await backfillFromCatalog([{ id: 'w1', title: 'ホワイト' }], bare, apart)).toEqual({ works: 0, covers: 0 });
    expect(apart.detail).not.toHaveBeenCalled();
    expect(apart.markTried).toHaveBeenCalledWith('w1');
  });

  it('最近試して何も無かった Work は飛ばす（毎回の起動で問い合わせない）', async () => {
    const d = deps({ recentlyTried: vi.fn(() => true) });
    await backfillFromCatalog([{ id: 'w1', title: 'なろうの作品' }], [], d);
    expect(d.search).not.toHaveBeenCalled();
  });

  it('自動の表紙を入れられなかった（その間に本人が設定した）分は数えない', async () => {
    const d = deps({ setCover: vi.fn(async () => false) });
    const result = await backfillFromCatalog(
      [{ id: 'w1', title: 'A', origin: 'novel' }],
      [{ id: 'ln', workId: 'w1', mediaType: 'light-novel', title: 'A' }],
      d,
    );
    expect(result.covers).toBe(0);
  });

  it('collector に届かなければそこでやめる（残りの Work に失敗する問い合わせを重ねない）', async () => {
    const d = deps({ search: vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))) });
    const result = await backfillFromCatalog(
      [
        { id: 'a', title: 'A' },
        { id: 'b', title: 'B' },
      ],
      [],
      d,
    );
    expect(result).toEqual({ works: 0, covers: 0 });
    expect(d.search).toHaveBeenCalledTimes(1);
    expect(d.markTried).not.toHaveBeenCalled();
  });
});
