// 映画館の登録で選べる、チェーンごとの座席の予約が始まる時。公式で確かめたものだけ（ほかは自分で入れる）。
// 2026-12-14 に確認: aeoncinema.com/service/onlineticket/ ・ help.tohotheater.jp/faq/show/94 ・ 109cinemas.net/faq/

import type { Theater } from './types';

export interface TheaterRule extends Omit<Theater, 'name'> {
  chain: string;
  who: string;
}

export const THEATER_RULES: readonly TheaterRule[] = [
  { chain: 'イオンシネマ', who: '有料会員（ワタシアタープラス）', daysBefore: 3, opensAt: '18:00' },
  { chain: 'イオンシネマ', who: '一般', daysBefore: 2, opensAt: '00:00' },
  { chain: 'TOHOシネマズ', who: 'TOHO-ONE 会員', daysBefore: 3, opensAt: '21:00' },
  { chain: 'TOHOシネマズ', who: '一般', daysBefore: 2, opensAt: '00:00' },
  { chain: '109シネマズ', who: '会員', daysBefore: 3, opensAt: '21:00' },
  { chain: '109シネマズ', who: '一般', daysBefore: 2, opensAt: '00:00' },
];

/** 「上映日の3日前 18:00 から」 */
export const ruleText = (t: Pick<Theater, 'daysBefore' | 'opensAt'>): string =>
  `${t.daysBefore === 0 ? '上映日の当日' : `上映日の${t.daysBefore}日前`} ${t.opensAt.replace(/^0/, '')} から`;
