// 映画の割引の候補と、週 1 回までの割引の数え方。決まりの出所は specs/film-tickets/design.md

import { addDaysYmd } from '../dates';
import type { DiscountUse } from './types';

export interface Discount {
  id: string;
  name: string;
  /** 使える所と上映の条件 */
  where: string;
  /** 1 回の買い物で割引になる枚数 */
  perUse: number;
  /** 週 1 回まで */
  weekly: boolean;
  /** 枚数の補足（誰の分か） */
  who?: string;
}

// 非公開版だけの候補（discounts.local.ts）。公開版にはファイルが無く、空になる
const local = Object.values(import.meta.glob<{ LOCAL_DISCOUNTS: readonly Discount[] }>('./discounts.local.ts', { eager: true })).flatMap(
  (m) => m.LOCAL_DISCOUNTS,
);

export const DISCOUNTS: readonly Discount[] = [
  ...local,
  { id: 'aeon-card', name: 'イオンマークのカード払い', where: 'イオンシネマ・一般料金から', perUse: 2, weekly: false, who: '本人と同伴 1 名' },
  {
    id: 'aeon-card-thanks',
    name: 'イオンマークのカード（お客さま感謝デー）',
    where: 'イオンシネマ・毎月 20 日と 30 日の上映',
    perUse: 1,
    weekly: false,
    who: '本人だけ。2 枚目はふだんのカード払いの割引',
  },
];

const KEEP = 50; // collector の上限（SettingsBody の max_length）

/** 選んだ割引（知らない id は飛ばす）。並びは候補の順。 */
export const chosenDiscounts = (ids: readonly string[]) => DISCOUNTS.filter((d) => ids.includes(d.id));

/** 「週 1 回・その 1 回で 2 枚まで」「1 回で 2 枚まで」 */
export const discountCount = (d: Discount) => (d.weekly ? `週 1 回・その 1 回で ${d.perUse} 枚まで` : `1 回で ${d.perUse} 枚まで`);

/** 枚数に誰の分かを添える（「1 回で 2 枚まで（本人と同伴 1 名）」） */
export const discountRule = (d: Discount) => (d.who ? `${discountCount(d)}（${d.who}）` : discountCount(d));

/** その日の週の月曜。shortcut: 週は月曜始まり・買った日で数える（公式に書いていない）。違うと分かったらここだけ直す */
export function weekStart(ymd: string): string {
  const day = new Date(`${ymd}T00:00:00Z`).getUTCDay(); // 0 = 日曜
  return addDaysYmd(ymd, -((day + 6) % 7));
}

export interface DiscountWeek {
  /** 今週使った回（まだなら null） */
  used: DiscountUse | null;
  /** 次の週の初め（月曜） */
  nextFrom: string;
}

export function discountWeek(uses: readonly DiscountUse[], id: string, today: string): DiscountWeek {
  const start = weekStart(today);
  const used = uses.findLast((u) => u.discount === id && weekStart(u.boughtOn) === start) ?? null;
  return { used, nextFrom: addDaysYmd(start, 7) };
}

/** 今日使った分を足す（古いものから落とす）。 */
export const addUse = (uses: readonly DiscountUse[], id: string, today: string, tickets: number): DiscountUse[] =>
  [...uses, { discount: id, boughtOn: today, tickets }].slice(-KEEP);

/** その割引の今週の分を外す（押し間違いの取り消し）。 */
export const removeThisWeek = (uses: readonly DiscountUse[], id: string, today: string): DiscountUse[] =>
  uses.filter((u) => u.discount !== id || weekStart(u.boughtOn) !== weekStart(today));

/** 選んだ割引を入れ替える（候補の順にそろえる）。 */
export const toggleDiscount = (ids: readonly string[], id: string, on: boolean): string[] =>
  DISCOUNTS.map((d) => d.id).filter((d) => (d === id ? on : ids.includes(d)));
