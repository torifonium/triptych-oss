// 映画の前売り券の書き方（やること・来期のページ・横の一覧で同じ文にする）。純関数で vitest 固定。

import { md } from './api';
import type { FilmTicket } from './types';

const at = (date: string, time: string | null) => `${md(date)}${time ? ` ${time}` : ''}`;

/** 「12/11 10:00 発売」「発売中（12/11〜）」「発売中（3/4 まで）」。発売日が読めなかった時はそう書く。 */
export function saleText(t: FilmTicket, today: string): string {
  if (t.saleFrom && t.saleFrom >= today) return `${t.saleFrom === today ? '今日 ' : ''}${at(t.saleFrom, t.saleFromTime)} 発売`;
  if (t.saleUntil) return `発売中（${at(t.saleUntil, t.saleUntilTime)} まで）`;
  return t.saleFrom ? `発売中（${md(t.saleFrom)}〜）` : '発売日は公式サイトで確認';
}

export const priceText = (t: FilmTicket): string | null => (t.price === null ? null : `${t.price.toLocaleString('ja-JP')}円`);

/** 「特典：クリアファイル（数量限定）」。中身が読めなかった時は読めたふりをしない。特典なしは null。 */
export function bonusText(t: FilmTicket): string | null {
  if (!t.hasBonus) return null;
  return `${t.bonus ? `特典：${t.bonus}` : '特典あり（中身は公式サイトで確認）'}${t.limited ? '（数量限定）' : ''}`;
}
