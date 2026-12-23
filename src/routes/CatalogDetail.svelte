<script lang="ts">
  import { ArrowLeft } from '@lucide/svelte';
  import { addEntriesToLibrary } from '../lib/catalog/add';
  import { BUILD_COMMAND, describeWorkLoadError, fetchCatalogWork, type WorkLoadFailure } from '../lib/catalog/api';
  import { bookSeries, workFacts } from '../lib/catalog/about';
  import { recalledListHash } from '../lib/catalog/query';
  import {
    defaultSelection,
    findExistingWork,
    isRegistered,
    ndlSeriesName,
    registeredKeys,
  } from '../lib/catalog/register';
  import type { CatalogEntry, CatalogKind, CatalogWorkDetail, OriginCovers } from '../lib/catalog/types';
  import { KIND_CODES, KIND_LABELS, KIND_ORDER, isAiringNow } from '../lib/catalog/view';
  import { detailHeroCover, entryCover } from '../lib/components/catalog-cover';
  import BookSeriesRow from '../lib/components/BookSeriesRow.svelte';
  import CatalogEntryRow from '../lib/components/CatalogEntryRow.svelte';
  import CatalogKindBadge from '../lib/components/CatalogKindBadge.svelte';
  import Cover from '../lib/components/Cover.svelte';
  import CoverHero from '../lib/components/CoverHero.svelte';
  import FilterChip from '../lib/components/FilterChip.svelte';
  import MarkButtons from '../lib/components/MarkButtons.svelte';
  import RelatedWorks from '../lib/components/RelatedWorks.svelte';
  import WorkAbout from '../lib/components/WorkAbout.svelte';
  import type { Edition, Work } from '../lib/db/schema';
  import { listEditions, listWorks } from '../lib/db/store';
  import MediaBadge from '../lib/components/MediaBadge.svelte';
  import { MEDIA_TYPE_LABELS } from '../lib/components/labels';
  import {
    catalogFaces,
    clearEditions,
    editionsRecords,
    faceEditions,
    faceMark,
    markFace,
    markLabel,
    type Mark,
    type MediaFace,
  } from '../lib/marks';
  import { navigate } from '../lib/router.svelte';

  let { id }: { id: string } = $props();

  /** 1つの面で最初に並べる行数。超えた分は「ほかN件を表示」で開く。 */
  const ROW_LIMIT = 10;

  let detail = $state<CatalogWorkDetail | null>(null);
  let loading = $state(true);
  let loadError = $state<WorkLoadFailure | null>(null);
  let works = $state<Work[]>([]);
  let editions = $state<Edition[]>([]);

  let selected = $state<Partial<Record<CatalogKind, boolean>>>({});
  let expanded = $state<Partial<Record<CatalogKind, boolean>>>({});
  let addTarget = $state<'existing' | 'new'>('existing');
  let adding = $state(false);
  let addError = $state<string | null>(null);
  let notice = $state<{ workId: string; text: string } | null>(null);

  const backHref = recalledListHash();

  const keys = $derived(registeredKeys(editions));
  const representatives = $derived(detail ? defaultSelection(detail) : {});
  const faces = $derived(
    KIND_ORDER.flatMap((kind) => {
      const entry = representatives[kind];
      return entry ? [{ kind, entry, registered: isRegistered(entry, keys) }] : [];
    }),
  );
  const checked = $derived(faces.filter((f) => !f.registered && selected[f.kind]));
  // アニメは新しい期から（日の決まっていない期が先頭）、ほかは知られた順。同じ期の放送の行は AniList の行に入っているので出さない
  const newest = (a: CatalogEntry, b: CatalogEntry) => (b.startDate ?? '9999').localeCompare(a.startDate ?? '9999');
  const known = (a: CatalogEntry, b: CatalogEntry) => (b.popularity ?? 0) - (a.popularity ?? 0);
  const sections = $derived(
    detail
      ? KIND_ORDER.filter((kind) => kind !== 'book')
          .map((kind) => ({
            kind,
            entries: detail!.entries.filter((e) => e.kind === kind && !e.twinOf).sort(kind === 'anime' ? newest : known),
          }))
          .filter((s) => s.entries.length > 0)
      : [],
  );
  const series = $derived(detail ? bookSeries(detail.entries) : []);
  const existingWork = $derived(
    detail ? findExistingWork(detail.title, detail.entries, works, editions) : undefined,
  );
  const hero = $derived(detail ? detailHeroCover(detail) : undefined);
  const originCovers = $derived<OriginCovers>(
    detail ? { novelCover: detail.novelCover, mangaCover: detail.mangaCover } : {},
  );
  const authors = $derived(
    detail ? workFacts(detail).find((f) => f.label === '作者')?.items.map((i) => i.text).join('・') : undefined,
  );
  const airing = $derived(detail ? isAiringNow(detail.entries) : false);
  // 媒体ごとの印（アニメは見ている、本は読んでいる）。並びは原作の媒体から
  const markFaces = $derived(
    detail
      ? catalogFaces(detail).map((face) => {
          const held = faceEditions(face, editions);
          return { face, held, mark: faceMark(held) };
        })
      : [],
  );

  let marking = $state(false);
  let markMessage = $state('');
  let markError = $state(false);

  async function changeMark(face: MediaFace, held: Edition[], next: Mark | null) {
    if (!detail || marking) return;
    marking = true;
    markMessage = '';
    markError = false;
    const media = MEDIA_TYPE_LABELS[face.mediaType];
    try {
      if (next === null) {
        const ids = held.map((e) => e.id);
        const records = await editionsRecords(ids);
        if (records.length > 0 && !confirm(`${media}を Library から外します。${records.join('・')}も消えます。`)) {
          return;
        }
        await clearEditions(ids);
        markMessage = `${media}の印を外しました`;
      } else {
        await markFace(detail, face, next);
        markMessage = `${media}を「${markLabel(next, face.mediaType)}」にしました`;
      }
      await refreshLibrary();
    } catch {
      markError = true;
      markMessage = '印を付けられませんでした。もう一度押してください';
    } finally {
      marking = false;
    }
  }

  async function refreshLibrary() {
    editions = await listEditions();
    works = await listWorks();
  }

  let loadSeq = 0;
  $effect(() => {
    const currentId = id;
    const seq = ++loadSeq;
    loading = true;
    loadError = null;
    detail = null;
    notice = null;
    addError = null;
    markMessage = '';
    markError = false;
    Promise.all([fetchCatalogWork(currentId), refreshLibrary()])
      .then(([loaded]) => {
        if (seq !== loadSeq) return;
        detail = loaded;
        // 既定: 各面の代表1件にチェック。登録済みの面は外す。
        const registered = registeredKeys(editions);
        const next: Partial<Record<CatalogKind, boolean>> = {};
        for (const [kind, entry] of Object.entries(defaultSelection(loaded)) as [CatalogKind, CatalogEntry][]) {
          next[kind] = !isRegistered(entry, registered);
        }
        selected = next;
        expanded = {};
        addTarget = 'existing';
      })
      .catch((err: unknown) => {
        if (seq !== loadSeq) return;
        loadError = describeWorkLoadError(err);
      })
      .finally(() => {
        if (seq === loadSeq) loading = false;
      });
  });

  async function add(list: CatalogEntry[], openWork: boolean) {
    if (adding || !detail || list.length === 0) return;
    adding = true;
    addError = null;
    notice = null;
    try {
      const target = addTarget === 'existing' ? existingWork?.id : undefined;
      const result = await addEntriesToLibrary({
        title: detail.title,
        entries: list,
        workId: target,
        siblings: detail.entries,
        origin: detail.origin,
        catalogId: detail.id,
        novelCover: detail.novelCover,
        mangaCover: detail.mangaCover,
      });
      await refreshLibrary();
      addTarget = 'existing'; // 追加後は、できた Work が既存の追加先になる
      if (result.workId && openWork) {
        navigate(`#/work/${result.workId}`);
      } else if (result.workId && result.added.length > 0) {
        notice = { workId: result.workId, text: `${result.added.length} 件を追加しました` };
      }
    } catch {
      addError = 'Library への追加に失敗しました';
    } finally {
      adding = false;
    }
  }
</script>

<section class="detail page flex flex-col">
  <div class="back">
    <a
      href={backHref}
      class="type-label inline-flex items-center gap-1"
      style="padding: 0.25rem 0;"
      aria-label="カタログの一覧へ戻る"><ArrowLeft size={12} aria-hidden="true" />カタログ</a
    >
  </div>

  {#if loadError}
    <div class="notice flex flex-col gap-2" role="status" data-testid={`catalog-detail-${loadError.kind}`}>
      <p class="text-sm font-bold">{loadError.title}</p>
      <p class="text-xs" style="color: var(--muted);">{loadError.message}</p>
      {#if loadError.kind === 'not-built'}
        <code
          class="block px-2 py-1.5 text-xs"
          style="border: 1px solid var(--line); overflow-x: auto; white-space: nowrap; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;"
          >{BUILD_COMMAND}</code
        >
      {/if}
    </div>
  {:else if loading || !detail}
    <p class="loading text-center text-xs" style="color: var(--muted);">読み込み中…</p>
  {:else}
    <div class="layout">
      <div class="side">
        <CoverHero src={hero?.url} title={detail.title} subtitle={authors} mediaType={hero?.mediaType} onAir={airing} />
        {#if markFaces.length > 0}
          <div class="mark-area">
            <ul class="face-marks">
              {#each markFaces as { face, held, mark } (face.mediaType)}
                <li class="face-mark">
                  <span class="face-media"><MediaBadge mediaType={face.mediaType} /></span>
                  <MarkButtons
                    {mark}
                    mediaType={face.mediaType}
                    busy={marking}
                    onchange={(next) => changeMark(face, held, next)}
                  />
                </li>
              {/each}
            </ul>
            <p class="mark-message" class:error={markError} role={markError ? 'alert' : 'status'}>{markMessage}</p>
          </div>
        {/if}
      </div>

      <div class="content flex flex-col gap-4">
        <WorkAbout {detail} />

        {#each sections as section (section.kind)}
          {@const open = expanded[section.kind] || section.entries.length <= ROW_LIMIT}
          {@const rows = open ? section.entries : section.entries.slice(0, ROW_LIMIT)}
          <div class="flex flex-col" style="min-width: 0;">
            <div class="shou" style="margin-bottom: 0;">
              <h2 style="white-space: nowrap;">{KIND_LABELS[section.kind]}</h2>
              <span class="no">{KIND_CODES[section.kind]}</span>
            </div>
            {#each rows as entry (entry.id)}
              <CatalogEntryRow
                {entry}
                covers={originCovers}
                registered={isRegistered(entry, keys)}
                busy={adding}
                onadd={(e) => add([e], false)}
              />
            {/each}
            {#if !open}
              <button
                type="button"
                class="btn btn-quiet mt-2 self-start"
                onclick={() => (expanded[section.kind] = true)}
              >
                <span>ほか {section.entries.length - ROW_LIMIT} 件を表示</span>
              </button>
            {/if}
          </div>
        {/each}

        {#if series.length > 0}
          <div class="flex flex-col" style="min-width: 0;">
            <div class="shou" style="margin-bottom: 0;">
              <h2 style="white-space: nowrap;">{KIND_LABELS.book}</h2>
              <span class="no">{KIND_CODES.book}</span>
            </div>
            {#each series as shelf (shelf.latest.id)}
              <BookSeriesRow
                series={shelf}
                covers={originCovers}
                registered={shelf.entries.some((e) => isRegistered(e, keys))}
                busy={adding}
                onadd={(e) => add([e], false)}
              />
            {/each}
          </div>
        {/if}

        <RelatedWorks works={detail.related ?? []} />

        {#if detail.candidates.length > 0}
          <details class="fold">
            <summary>題名の似ている、別の作品かもしれないもの {detail.candidates.length} 件</summary>
            {#each detail.candidates as entry (entry.id)}
              <CatalogEntryRow
                {entry}
                showKind
                registered={isRegistered(entry, keys)}
                busy={adding}
                onadd={(e) => add([e], false)}
              />
            {/each}
          </details>
        {/if}

        <details class="fold">
          <summary>入れる行を選んで Library に追加</summary>
          <div class="flex flex-col gap-2 pt-1">
            {#if existingWork}
              <div class="flex flex-col gap-1.5">
                <div class="flex flex-wrap gap-1" role="group" aria-label="追加先">
                  <FilterChip active={addTarget === 'existing'} onclick={() => (addTarget = 'existing')}>
                    既存作品に追加
                  </FilterChip>
                  <FilterChip active={addTarget === 'new'} onclick={() => (addTarget = 'new')}>
                    新しい作品にする
                  </FilterChip>
                </div>
                {#if addTarget === 'existing'}
                  <p class="text-[11px]" style="color: var(--muted); overflow-wrap: anywhere;">
                    追加先: 「{existingWork.title}」
                  </p>
                {/if}
              </div>
            {/if}

            {#if faces.length === 0}
              <p class="text-xs" style="color: var(--muted);">追加できる行がありません</p>
            {:else}
              <div class="flex flex-col" style="border-top: 1px solid var(--line);">
                {#each faces as face (face.kind)}
                  {@const faceTitle = face.kind === 'book' ? ndlSeriesName(face.entry) : face.entry.title}
                  {@const faceCover = entryCover(face.entry, originCovers)}
                  <label
                    class="row-hover flex items-center gap-2 py-2"
                    style="border-bottom: 1px solid var(--line); min-width: 0;"
                  >
                    <input
                      type="checkbox"
                      style="width: 1rem; height: 1rem; flex-shrink: 0;"
                      checked={!face.registered && !!selected[face.kind]}
                      disabled={face.registered || adding}
                      aria-label={`${KIND_LABELS[face.kind]}「${faceTitle}」を追加する`}
                      onchange={(e) => (selected[face.kind] = e.currentTarget.checked)}
                    />
                    <Cover src={faceCover.url} title={faceTitle} mediaType={faceCover.mediaType} size="xs" />
                    <CatalogKindBadge kind={face.kind} />
                    <span class="min-w-0 flex-1 truncate text-sm">{faceTitle}</span>
                    {#if face.registered}
                      <span class="shrink-0 text-[11px]" style="color: var(--muted); white-space: nowrap;">登録済み</span>
                    {/if}
                  </label>
                {/each}
              </div>

              <button
                type="button"
                class="btn add-btn"
                disabled={checked.length === 0 || adding}
                onclick={() => add(checked.map((f) => f.entry), true)}
              >
                <span>{adding ? '追加中…' : checked.length > 0 ? `選んだ ${checked.length} 件を Library に追加` : '追加する面を選んでください'}</span>
              </button>
            {/if}
          </div>
        </details>

        <!-- 行の「追加」はどこからでも押せるので、結果は画面の下に貼り付けて見せる -->
        <div class="feedback" role="status">
          {#if addError}
            <p>{addError}</p>
          {:else if notice}
            <p>
              <span>{notice.text}</span>
              <a href={`#/work/${encodeURIComponent(notice.workId)}`}>作品を開く</a>
            </p>
          {/if}
        </div>
      </div>
    </div>
  {/if}
</section>

<style>
  /* スマホは左右 1rem（表紙は端まで敷く）。PC は .page が余白を持つので各所の余白を外す */
  .back {
    padding: 1rem 1rem 0.5rem;
  }
  .notice,
  .content {
    padding: 1rem;
  }
  .mark-area {
    padding: 1rem 1rem 0;
  }
  .mark-area {
    container-type: inline-size;
  }
  .face-marks {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
  }
  .face-mark {
    display: flex;
    flex-direction: column;
    gap: 0.375rem;
  }
  .face-media {
    align-self: flex-start;
  }
  /* 横に入る幅なら、媒体の札と印を1行に */
  @container (min-width: 18.5rem) {
    .face-marks {
      gap: 0.5rem;
    }
    .face-mark {
      display: grid;
      grid-template-columns: 3.25rem minmax(0, 1fr);
      align-items: center;
      gap: 0.5rem;
    }
    .face-media {
      align-self: center;
    }
  }
  .mark-message {
    min-height: 1rem;
    margin-top: 0.375rem;
    font-size: 0.6875rem;
    color: var(--muted);
  }
  .mark-message.error {
    color: var(--onair);
  }
  .loading {
    padding: 1.5rem 1rem;
  }
  .feedback {
    position: sticky;
    bottom: calc(5rem + env(safe-area-inset-bottom));
  }
  .feedback p {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0 1rem;
    margin: 0;
    padding: 0.75rem 1rem;
    font-size: 0.8125rem;
    background: var(--fg);
    color: var(--bg);
  }
  .feedback a {
    text-decoration: underline;
    text-underline-offset: 3px;
  }
  @media not all and (min-width: 64rem) {
    .detail {
      padding: 0;
    }
  }

  /* PC: 左に表紙の列（ヘッダーの下に貼る）、右に追加欄と各面の行 */
  @media (min-width: 64rem) {
    .back {
      padding: 0 0 1rem;
    }
    .notice,
    .content {
      padding: 0;
    }
    .mark-area {
      padding: 1rem 0 0;
    }
    .loading {
      padding: 1.5rem 0;
    }
    .layout {
      display: grid;
      grid-template-columns: 300px minmax(0, 1fr);
      column-gap: 2.5rem;
      align-items: start;
    }
    .side {
      position: sticky;
      top: 4.5rem;
      max-height: calc(100svh - 5.5rem);
      overflow-y: auto;
      scrollbar-width: thin;
    }
    .add-btn {
      align-self: flex-start;
      min-width: 16rem;
    }
    .feedback {
      bottom: 1rem;
    }
  }
</style>
