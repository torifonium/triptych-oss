// Library の作品の控え（カタログの作品 ID・原作の媒体・表紙の無い文庫や漫画の表紙）を、いまのカタログに合わせる。
// カタログは作品のまとめ方を直していくので、ID が別の作品に合流したり、原作の媒体が変わったりする（届かなければ次の起動で）。

import { db, type Edition, type Source, type Work } from '../db/schema';
import { fillAutoCover, listEditions, listWorks, updateWork } from '../db/store';
import { normalizeTitle } from '../normalize';
import { describeWorkLoadError, fetchCatalogWork, fetchCatalogWorks } from './api';
import type { CatalogWorkDetail, CatalogWorkSummary } from './types';

export interface CatalogBackfill {
  search(title: string): Promise<readonly CatalogWorkSummary[]>;
  detail(id: string): Promise<Pick<CatalogWorkDetail, 'id' | 'origin' | 'novelCover' | 'mangaCover'> & Partial<Pick<CatalogWorkDetail, 'entries'>>>;
  update(workId: string, changes: Partial<Pick<Work, 'origin' | 'catalogId'>>): Promise<unknown>;
  /** 自動の表紙として入れる。その間に本人が表紙を入れた・外した時は入れずに false。 */
  setCover(editionId: string, url: string): Promise<boolean>;
  /** 最近試した Work（毎回の起動で同じ問い合わせを重ねない）。 */
  recentlyTried(workId: string): boolean;
  markTried(workId: string): Promise<unknown>;
}

type BackfillEdition = Pick<Edition, 'id' | 'workId' | 'mediaType' | 'title' | 'coverUrl' | 'syncHints'> & Partial<Pick<Edition, 'sourceRefs'>>;

// カタログの作品名は期を外してあるので、こちらも外して比べる（backend の _SEASON_LABELS と同じ印）
const SEASON_MARKS = [
  /\s*第[0-9０-９一二三四五六七八九十]+期$/u,
  /\s*(?:season|シーズン)\s*[0-9０-９]+$/iu,
  /\s*[0-9]+(?:st|nd|rd|th)\s*season$/iu,
];

/** 題名の末尾の期の印（第2期・Season 2・2nd Season）を外す。 */
export function withoutSeason(title: string): string {
  let text = title.trim();
  for (const mark of SEASON_MARKS) text = text.replace(mark, '');
  return text.trim() || title.trim();
}

const keyOf = (title: string) => normalizeTitle(withoutSeason(title));

/** 表紙を足せる Edition: 作品と同じ題名の文庫・漫画で、表紙が無く、本人が外してもいないもの（外伝に本編の絵を入れない）。 */
function bareBooks(editions: readonly BackfillEdition[], workId: string, key: string): BackfillEdition[] {
  return editions.filter(
    (e) =>
      e.workId === workId &&
      (e.mediaType === 'light-novel' || e.mediaType === 'manga') &&
      !e.coverUrl?.trim() &&
      !e.syncHints?.coverCleared &&
      keyOf(e.title) === key,
  );
}

/** 参照の ID がカタログの行の ID になるデータ元（文庫・漫画の参照は棚の名前なので入らない）。 */
const ROW_SOURCES: readonly Source[] = ['anilist', 'syoboi', 'narou', 'kakuyomu'];
/** 1つの作品に1つの ID を付けるサイト。同じサイトの別の ID は、題名が同じでも別の作品。 */
const WEB_SITES: readonly string[] = ['narou', 'kakuyomu'];

/** 並べた ID のうち、最初にカタログにあった作品（どの行の ID でも、その行の入っている作品が開く）。 */
async function firstKnown(catalog: CatalogBackfill, ids: readonly string[]) {
  for (const id of ids) {
    try {
      return await catalog.detail(id);
    } catch (err) {
      if (describeWorkLoadError(err).kind !== 'not-found') throw err;
    }
  }
  return undefined;
}

/** 同じ題名のカタログ作品。いくつもある時は、原作の媒体がそろっている時だけ、その媒体の手がかりにする。 */
async function sameTitle(
  catalog: CatalogBackfill,
  title: string,
): Promise<{ id: string; certain: boolean } | undefined> {
  const key = keyOf(title);
  const matches = (await catalog.search(withoutSeason(title))).filter((item) => keyOf(item.title) === key);
  const origins = new Set(matches.map((m) => m.origin).filter(Boolean));
  if (matches.length === 0 || (matches.length > 1 && origins.size !== 1)) return undefined;
  return { id: matches[0].id, certain: matches.length === 1 };
}

export async function backfillFromCatalog(
  works: readonly Pick<Work, 'id' | 'title' | 'origin' | 'catalogId'>[],
  editions: readonly BackfillEdition[],
  catalog: CatalogBackfill,
): Promise<{ works: number; covers: number }> {
  const result = { works: 0, covers: 0 };
  for (const work of works) {
    if (catalog.recentlyTried(work.id)) continue;
    try {
      const refs = editions.filter((e) => e.workId === work.id).flatMap((e) => e.sourceRefs ?? []);
      const rowIds = refs.filter((r) => ROW_SOURCES.includes(r.source)).map((r) => `${r.source}:${r.externalId}`);
      const known = await firstKnown(catalog, work.catalogId ? [work.catalogId, ...rowIds] : rowIds);
      const match = known ? { id: known.id, certain: true } : await sameTitle(catalog, work.title);
      const now = known ?? (match && (await catalog.detail(match.id)));
      // 題名だけで当てた時、同じサイトの別の Web 小説が入っていれば別の作品
      const another = !known && refs.some((r) => WEB_SITES.includes(r.source) && now?.entries?.some((e) => e.source === r.source));
      if (match && now && !another) {
        const changes = {
          ...(now.origin && (match.certain ? now.origin !== work.origin : !work.origin) ? { origin: now.origin } : {}),
          ...(match.certain && now.id !== work.catalogId ? { catalogId: now.id } : {}),
        };
        if (Object.keys(changes).length > 0) {
          await catalog.update(work.id, changes);
          result.works++;
        }
        // 表紙は、どの作品か決まっている時だけ（同じ題名の別の作品の絵を入れない）
        for (const edition of match.certain ? bareBooks(editions, work.id, keyOf(work.title)) : []) {
          const url = edition.mediaType === 'light-novel' ? now.novelCover : now.mangaCover;
          if (url && (await catalog.setCover(edition.id, url))) result.covers++;
        }
      }
    } catch (err) {
      // 作品がカタログから消えた時だけ先へ。collector に届かない・カタログが無い時は、残りの Work にも同じ失敗を重ねない
      if (describeWorkLoadError(err).kind !== 'not-found') break;
    }
    await catalog.markTried(work.id);
  }
  return result;
}

const TRIED_META_KEY = 'catalogSync';
const RETRY_MS = 7 * 24 * 60 * 60 * 1000; // 週1のカタログ更新で当たるようになるかもしれないので、1週間で試し直す

/** 起動時・検索から足した直後に使う: Library の Work（workIds があればそれだけ・最近試したかを問わず）をカタログに合わせる。 */
export async function fillWorksFromCatalog(
  workIds?: readonly string[],
): Promise<{ works: number; covers: number }> {
  const [works, editions, triedEntry] = await Promise.all([listWorks(), listEditions(), db.meta.get(TRIED_META_KEY)]);
  const tried: Record<string, string> = { ...((triedEntry?.value as Record<string, string> | undefined) ?? {}) };
  const forced = new Set(workIds ?? []);
  const targets = workIds ? works.filter((w) => forced.has(w.id)) : works;
  return backfillFromCatalog(targets, editions, {
    search: async (title) => (await fetchCatalogWorks({ q: title, per: 20 })).items,
    detail: (id) => fetchCatalogWork(id),
    update: (id, changes) => updateWork(id, changes),
    setCover: (id, url) => fillAutoCover(id, url, 'catalog'),
    recentlyTried: (id) => !forced.has(id) && !!tried[id] && Date.now() - Date.parse(tried[id]) < RETRY_MS,
    markTried: async (id) => {
      tried[id] = new Date().toISOString();
      await db.meta.put({ key: TRIED_META_KEY, value: tried });
    },
  });
}
