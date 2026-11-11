// 印＝媒体ごとの Edition の状態（active・plan）。言葉と範囲は specs/marks/

import { addEntriesToLibrary } from './catalog/add';
import { catalogOrigin } from './catalog/origin';
import { withoutSeason } from './catalog/origin-backfill';
import { defaultSelection, entryMediaType, entrySourceRefs, findExistingWork, refKey } from './catalog/register';
import type { CatalogEntry, CatalogWorkDetail, CatalogWorkSummary } from './catalog/types';
import { ORIGIN_MEDIA_ORDER } from './components/cover';
import { STATUS_LABELS, statusLabel } from './components/labels';
import {
  db as defaultDB,
  type Edition,
  type MediaType,
  type Release,
  type Status,
  type TriptychDB,
  type Work,
} from './db/schema';
import { deleteEdition, deleteWork, listEditions, listEditionsByWork, listWorks, updateWork } from './db/store';
import { normalizeTitle } from './normalize';

export type Mark = Extract<Status, 'active' | 'plan'>;

/** ボタンの並び（見ている・読んでいる → 気になる）。 */
export const MARKS: readonly Mark[] = ['active', 'plan'];

export function markLabel(mark: Mark, mediaType: MediaType): string {
  return statusLabel(mark, mediaType);
}

/** Edition の状態の印（active・plan のほかは印なし）。 */
export function editionMark(status: Status): Mark | null {
  return status === 'active' || status === 'plan' ? status : null;
}

/** 媒体の印: その媒体の Edition のうち強いほう（active が1つでもあれば active）。 */
export function faceMark(editions: readonly Pick<Edition, 'status'>[]): Mark | null {
  if (editions.some((e) => e.status === 'active')) return 'active';
  if (editions.some((e) => e.status === 'plan')) return 'plan';
  return null;
}

/** 消すと一緒に消える、印のほかの記録（確認に書く）。空なら確認なしで外してよい。 */
export function otherRecords(
  editions: readonly Pick<Edition, 'id' | 'status' | 'progress' | 'note'>[],
  releases: readonly Pick<Release, 'editionId' | 'origin'>[],
): string[] {
  const out: string[] = [];
  if (editions.some((e) => (e.progress?.current ?? 0) > 0)) out.push('進み具合');
  if (editions.some((e) => (e.note ?? '').trim() !== '')) out.push('メモ');
  const ids = new Set(editions.map((e) => e.id));
  if (releases.some((r) => r.origin === 'manual' && ids.has(r.editionId))) out.push('手で入れた予定');
  for (const status of ['paused', 'done', 'dropped'] as const) {
    if (editions.some((e) => e.status === status)) out.push(`${STATUS_LABELS[status]}の記録`);
  }
  return out;
}

// ---------------------------------------------------------------------------
// カタログの一覧の札（作品単位）
// ---------------------------------------------------------------------------

export interface WorkTags {
  /** アニメを見ている */
  watching: boolean;
  /** 文庫・漫画・Web 小説を読んでいる */
  reading: boolean;
  /** 見ても読んでもいないが、気になるがある */
  interested: boolean;
}

type TagEdition = Pick<Edition, 'status' | 'mediaType'>;

export function workTags(editions: readonly TagEdition[]): WorkTags | null {
  const watching = editions.some((e) => e.status === 'active' && e.mediaType === 'anime');
  const reading = editions.some((e) => e.status === 'active' && e.mediaType !== 'anime');
  const interested = !watching && !reading && editions.some((e) => e.status === 'plan');
  return watching || reading || interested ? { watching, reading, interested } : null;
}

export function workTagLabels(tags: WorkTags): string[] {
  const out: string[] = [];
  if (tags.watching) out.push(markLabel('active', 'anime'));
  if (tags.reading) out.push(markLabel('active', 'light-novel'));
  if (tags.interested) out.push(STATUS_LABELS.plan);
  return out;
}

const mergeTags = (a: WorkTags | undefined, b: WorkTags): WorkTags => {
  if (!a) return b;
  const watching = a.watching || b.watching;
  const reading = a.reading || b.reading;
  return { watching, reading, interested: !watching && !reading && (a.interested || b.interested) };
};

export interface CatalogMarkIndex {
  byCatalogId: Map<string, WorkTags>;
  /** カタログの作品 ID の無い作品だけ（題名は期の印を外して正規化）。 */
  byTitle: Map<string, WorkTags>;
}

const titleKey = (title: string) => normalizeTitle(withoutSeason(title));

export function catalogMarkIndex(
  works: readonly Pick<Work, 'id' | 'title' | 'catalogId'>[],
  editions: readonly (TagEdition & Pick<Edition, 'workId'>)[],
): CatalogMarkIndex {
  const byWork = new Map<string, TagEdition[]>();
  for (const edition of editions) {
    const list = byWork.get(edition.workId);
    if (list) list.push(edition);
    else byWork.set(edition.workId, [edition]);
  }
  const index: CatalogMarkIndex = { byCatalogId: new Map(), byTitle: new Map() };
  for (const work of works) {
    const tags = workTags(byWork.get(work.id) ?? []);
    if (!tags) continue;
    if (work.catalogId) {
      index.byCatalogId.set(work.catalogId, mergeTags(index.byCatalogId.get(work.catalogId), tags));
      continue;
    }
    const key = titleKey(work.title);
    if (key) index.byTitle.set(key, mergeTags(index.byTitle.get(key), tags));
  }
  return index;
}

export function tagsOfSummary(
  index: CatalogMarkIndex,
  summary: Pick<CatalogWorkSummary, 'id' | 'title'>,
): WorkTags | null {
  return index.byCatalogId.get(summary.id) ?? index.byTitle.get(titleKey(summary.title)) ?? null;
}

// ---------------------------------------------------------------------------
// カタログ詳細の媒体ごとの印
// ---------------------------------------------------------------------------

export interface MediaFace {
  mediaType: MediaType;
  /** この媒体に入る代表の行（原作小説と小説の本は同じ文庫の Edition にまとまる） */
  entries: CatalogEntry[];
}

/** 各面の代表（defaultSelection）を媒体ごとに束ねる。並びは原作の媒体から（Work 詳細のタブと同じ）。 */
export function catalogFaces(detail: Pick<CatalogWorkDetail, 'entries' | 'origin'>): MediaFace[] {
  const byMedia = new Map<MediaType, CatalogEntry[]>();
  for (const entry of Object.values(defaultSelection(detail))) {
    if (!entry) continue;
    const mediaType = entryMediaType(entry);
    const list = byMedia.get(mediaType);
    if (list) list.push(entry);
    else byMedia.set(mediaType, [entry]);
  }
  const origin = catalogOrigin(detail.origin);
  const order = ORIGIN_MEDIA_ORDER[origin ?? 'novel'] ?? ORIGIN_MEDIA_ORDER.novel;
  return order.filter((m) => byMedia.has(m)).map((mediaType) => ({ mediaType, entries: byMedia.get(mediaType)! }));
}

/** この媒体の代表の行を持っている Edition（同じ媒体のもの）。 */
export function faceEditions<E extends Pick<Edition, 'mediaType' | 'sourceRefs'>>(face: MediaFace, editions: readonly E[]): E[] {
  const keys = new Set(face.entries.flatMap((entry) => entrySourceRefs(entry).map((r) => refKey(r.source, r.externalId))));
  return editions.filter(
    (e) => e.mediaType === face.mediaType && e.sourceRefs.some((r) => keys.has(refKey(r.source, r.externalId))),
  );
}

/**
 * カタログの作品の1つの媒体に印を付ける。Library にあればその Edition の状態を変え、
 * 無ければ代表の行をその状態で同じ作品（無ければ新しい作品）に入れる。作品の ID を返す。
 */
export async function markFace(
  detail: CatalogWorkDetail,
  face: MediaFace,
  mark: Mark,
  database: TriptychDB = defaultDB,
): Promise<string> {
  return database.transaction('rw', database.works, database.editions, async () => {
    const editions = await listEditions(database);
    const present = faceEditions(face, editions);
    let workId: string | undefined;
    if (present.length > 0) {
      const updatedAt = new Date().toISOString();
      for (const edition of present) await database.editions.update(edition.id, { status: mark, updatedAt });
      workId = present[0].workId;
    } else {
      const existing = findExistingWork(detail.title, detail.entries, await listWorks(database), editions);
      const result = await addEntriesToLibrary(
        {
          title: detail.title,
          entries: face.entries,
          workId: existing?.id,
          siblings: detail.entries,
          origin: detail.origin,
          novelCover: detail.novelCover,
          mangaCover: detail.mangaCover,
          status: mark,
          catalogId: detail.id,
        },
        database,
      );
      workId = result.workId ?? existing?.id;
    }
    if (!workId) throw new Error(`no work for catalog work ${detail.id}`);
    const work = await database.works.get(workId);
    if (work && !work.catalogId) await updateWork(workId, { catalogId: detail.id }, database);
    return workId;
  });
}

/** 外すと消える記録（otherRecords）を DB から読む。 */
export async function editionsRecords(editionIds: readonly string[], database: TriptychDB = defaultDB): Promise<string[]> {
  if (editionIds.length === 0) return [];
  const editions = (await database.editions.bulkGet([...editionIds])).filter((e): e is Edition => !!e);
  const releases = await database.releases.where('editionId').anyOf([...editionIds]).toArray();
  return otherRecords(editions, releases);
}

/** 印を外す: その Edition を Library から消す。作品に Edition が残らなければ作品ごと消す。 */
export async function clearEditions(
  editionIds: readonly string[],
  database: TriptychDB = defaultDB,
): Promise<{ workId: string | undefined; workRemoved: boolean }> {
  const first = editionIds.length > 0 ? await database.editions.get(editionIds[0]) : undefined;
  const workId = first?.workId;
  for (const id of editionIds) await deleteEdition(id, database);
  if (!workId) return { workId, workRemoved: false };
  if ((await listEditionsByWork(workId, database)).length > 0) return { workId, workRemoved: false };
  await deleteWork(workId, database);
  return { workId, workRemoved: true };
}
