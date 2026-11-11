import { beforeEach, describe, expect, it } from 'vitest';
import { makeEntry } from './catalog/fixtures.test-util';
import type { CatalogWorkDetail } from './catalog/types';
import { createDB, type Edition, type MediaType, type Status, type TriptychDB } from './db/schema';
import { createEdition, createManualRelease, createWork, listEditions, listEditionsByWork, listReleases, listWorks } from './db/store';
import {
  catalogFaces,
  catalogMarkIndex,
  clearEditions,
  editionMark,
  editionsRecords,
  faceEditions,
  faceMark,
  markFace,
  markLabel,
  otherRecords,
  tagsOfSummary,
  workTagLabels,
  workTags,
} from './marks';

let db: TriptychDB;
let n = 0;

beforeEach(() => {
  n += 1;
  db = createDB(`triptych-marks-${n}-${Date.now()}`);
});

const ed = (id: string, status: Status, over: Partial<Edition> = {}) =>
  ({ id, workId: 'w', status, mediaType: 'anime', ...over }) as Edition;

const anime = makeEntry({ source: 'anilist', externalId: '101', kind: 'anime', title: '薬屋のひとりごと', popularity: 10 });
const novel = makeEntry({ source: 'anilist', externalId: '102', kind: 'novel', title: '薬屋のひとりごと', popularity: 5 });
const manga = makeEntry({ source: 'anilist', externalId: '103', kind: 'manga', title: '薬屋のひとりごと', popularity: 7 });
const novelBook = makeEntry({
  source: 'ndl',
  externalId: '9784000000001',
  kind: 'book',
  title: '薬屋のひとりごと 1',
  extra: { kindHint: 'novel', line: '', series: '薬屋のひとりごと' },
});
const detail: CatalogWorkDetail = {
  id: 'anilist:101',
  title: '薬屋のひとりごと',
  kinds: ['anime', 'novel', 'manga', 'book'],
  entries: [anime, manga, novel, novelBook],
  candidates: [],
  origin: 'novel',
};

describe('markLabel / editionMark', () => {
  it('アニメは見ている、本は読んでいる、どちらも気になる', () => {
    expect(markLabel('active', 'anime')).toBe('見ている');
    expect(markLabel('active', 'light-novel')).toBe('読んでいる');
    expect(markLabel('plan', 'manga')).toBe('気になる');
  });

  it('印は active と plan だけ', () => {
    expect(editionMark('active')).toBe('active');
    expect(editionMark('plan')).toBe('plan');
    expect(editionMark('paused')).toBeNull();
    expect(editionMark('done')).toBeNull();
  });
});

describe('otherRecords', () => {
  it('names what removing the editions would lose beyond the mark itself', () => {
    expect(otherRecords([ed('a', 'plan'), ed('b', 'active')], [])).toEqual([]);
    expect(otherRecords([ed('a', 'active', { progress: { unit: 'episode', current: 0 }, note: '  ' })], [])).toEqual([]);
    expect(
      otherRecords(
        [
          ed('a', 'active', { progress: { unit: 'episode', current: 3 } }),
          ed('b', 'plan', { note: '2期から' }),
          ed('c', 'done'),
        ],
        [
          { editionId: 'b', origin: 'manual' },
          { editionId: 'x', origin: 'manual' },
        ],
      ),
    ).toEqual(['進み具合', 'メモ', '手で入れた予定', '完了の記録']);
  });
});

describe('workTags', () => {
  const e = (status: Status, mediaType: MediaType) => ({ status, mediaType });

  it('見ている（アニメ）と読んでいる（本）を別々に、どちらも無ければ気になる', () => {
    expect(workTagLabels(workTags([e('active', 'anime'), e('plan', 'light-novel')])!)).toEqual(['見ている']);
    expect(workTagLabels(workTags([e('active', 'anime'), e('active', 'manga')])!)).toEqual(['見ている', '読んでいる']);
    expect(workTagLabels(workTags([e('plan', 'anime'), e('done', 'manga')])!)).toEqual(['気になる']);
    expect(workTags([e('done', 'anime'), e('paused', 'manga')])).toBeNull();
  });
});

describe('catalogMarkIndex / tagsOfSummary', () => {
  const works = [
    { id: 'w1', title: '薬屋のひとりごと 第2期', catalogId: undefined },
    { id: 'w2', title: 'ゆるキャン△', catalogId: 'anilist:7' },
    { id: 'w3', title: '終わった作品', catalogId: 'anilist:9' },
  ];
  const editions = [
    { workId: 'w1', status: 'plan' as Status, mediaType: 'light-novel' as MediaType },
    { workId: 'w2', status: 'active' as Status, mediaType: 'anime' as MediaType },
    { workId: 'w3', status: 'done' as Status, mediaType: 'anime' as MediaType },
  ];
  const index = catalogMarkIndex(works, editions);
  const labels = (id: string, title: string) => {
    const tags = tagsOfSummary(index, { id, title });
    return tags ? workTagLabels(tags) : null;
  };

  it('matches by the catalog work id first', () => {
    expect(labels('anilist:7', '別の題名')).toEqual(['見ている']);
  });

  it('falls back to the title without its season mark, only for works with no catalog id', () => {
    expect(labels('anilist:1', '薬屋のひとりごと')).toEqual(['気になる']);
    expect(labels('anilist:8', 'ゆるキャン△')).toBeNull();
  });

  it('gives no tag to works whose editions are all finished', () => {
    expect(labels('anilist:9', '終わった作品')).toBeNull();
  });
});

describe('catalogFaces', () => {
  it('one row per medium from the representatives, the original medium first, books joined to their medium', () => {
    const faces = catalogFaces(detail);
    expect(faces.map((f) => f.mediaType)).toEqual(['light-novel', 'manga', 'anime']);
    expect(faces[0].entries.map((e) => e.id).sort()).toEqual(['anilist:102', 'ndl:9784000000001']);
  });

  it('puts the anime first for an anime original', () => {
    expect(catalogFaces({ ...detail, origin: 'anime' }).map((f) => f.mediaType)[0]).toBe('anime');
  });
});

describe('markFace / clearEditions', () => {
  it('adds only the chosen medium, in its mark, and remembers the catalog id', async () => {
    const [ln, , animeFace] = catalogFaces(detail);
    const workId = await markFace(detail, animeFace, 'active', db);

    const [work] = await listWorks(db);
    expect(work.id).toBe(workId);
    expect(work.catalogId).toBe('anilist:101');
    expect((await listEditionsByWork(workId, db)).map((e) => [e.mediaType, e.status])).toEqual([['anime', 'active']]);

    // 原作は別に「気になる」。同じ作品に入る
    expect(await markFace(detail, ln, 'plan', db)).toBe(workId);
    const editions = await listEditionsByWork(workId, db);
    expect(editions.map((e) => [e.mediaType, e.status]).sort()).toEqual([
      ['anime', 'active'],
      ['light-novel', 'plan'],
    ]);
    expect(faceMark(faceEditions(ln, editions))).toBe('plan');
    expect(faceMark(faceEditions(animeFace, editions))).toBe('active');
  });

  it('changes the mark of a medium already in the library without adding another edition', async () => {
    const work = await createWork({ title: '薬屋のひとりごと' }, db);
    await createEdition(
      { workId: work.id, mediaType: 'anime', title: '薬屋', status: 'plan', sourceRefs: [{ source: 'anilist', externalId: '101', url: '' }] },
      db,
    );
    const animeFace = catalogFaces(detail).find((f) => f.mediaType === 'anime')!;

    expect(await markFace(detail, animeFace, 'active', db)).toBe(work.id);

    const editions = await listEditions(db);
    expect(editions.map((e) => [e.mediaType, e.status])).toEqual([['anime', 'active']]);
    expect((await listWorks(db))[0].catalogId).toBe('anilist:101');
  });

  it('removing a medium keeps the work while another medium is left, and removes it with the last one', async () => {
    const [ln, , animeFace] = catalogFaces(detail);
    const workId = await markFace(detail, animeFace, 'active', db);
    await markFace(detail, ln, 'plan', db);
    const lnEdition = faceEditions(ln, await listEditions(db))[0];
    await createManualRelease({ editionId: lnEdition.id, kind: 'volume', label: '1', date: '2026-12-01' }, db);
    expect(await editionsRecords([lnEdition.id], db)).toEqual(['手で入れた予定']);

    expect(await clearEditions([lnEdition.id], db)).toEqual({ workId, workRemoved: false });
    expect(await listReleases(db)).toEqual([]);
    expect(await listWorks(db)).toHaveLength(1);

    const animeEdition = faceEditions(animeFace, await listEditions(db))[0];
    expect(await clearEditions([animeEdition.id], db)).toEqual({ workId, workRemoved: true });
    expect(await listWorks(db)).toEqual([]);
  });
});
