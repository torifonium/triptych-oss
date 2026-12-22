// 話数の札: 「第11話／全12話」、最終話は「最終話」、残り2話以内は「あと2話」を添える。

import type { Edition, Release } from '../db/schema';

export interface EpisodeBadge {
  text: string;
  /** 「最終話」「あと2話」。無ければ null */
  note: string | null;
  /** 残り話数（最終話は 0）。全話数が分からなければ null */
  left: number | null;
}

export function episodeBadge(episode: number | null | undefined, total?: number | null): EpisodeBadge | null {
  if (!Number.isInteger(episode) || (episode as number) < 1) return null;
  const n = episode as number;
  const all = Number.isInteger(total) && (total as number) >= n ? (total as number) : null;
  const text = all ? `第${n}話／全${all}話` : `第${n}話`;
  if (all === null) return { text, note: null, left: null };
  const left = all - n;
  return { text, note: left === 0 ? '最終話' : left <= 2 ? `あと${left}話` : null, left };
}

/** 札を1行に（読み上げ・狭い所用）。 */
export function episodeBadgeText(badge: EpisodeBadge): string {
  return badge.note ? `${badge.text}（${badge.note}）` : badge.text;
}

const LABEL_RE = /第\s*(\d+)\s*話/;

/** Library の放送: externalId '<anilistId>:<n>'、無ければ label の「第N話」。 */
export function releaseEpisode(release: Pick<Release, 'kind' | 'externalId' | 'label'>): number | null {
  if (release.kind !== 'episode') return null;
  const tail = release.externalId?.slice(release.externalId.lastIndexOf(':') + 1);
  if (release.externalId?.includes(':') && tail && /^\d+$/.test(tail)) return Number(tail);
  const m = LABEL_RE.exec(release.label);
  return m ? Number(m[1]) : null;
}

export function releaseEpisodeBadge(
  release: Pick<Release, 'kind' | 'externalId' | 'label'>,
  edition: Pick<Edition, 'syncHints'> | undefined,
): EpisodeBadge | null {
  return episodeBadge(releaseEpisode(release), edition?.syncHints?.episodes ?? null);
}

/** カタログの放送: event.episode・total、古い collector なら label の「第N話」。 */
export function eventEpisodeBadge(event: { event: string; label: string; episode?: number | null; total?: number | null }): EpisodeBadge | null {
  if (event.event !== 'episode') return null;
  const m = LABEL_RE.exec(event.label);
  return episodeBadge(event.episode ?? (m ? Number(m[1]) : null), event.total ?? null);
}
