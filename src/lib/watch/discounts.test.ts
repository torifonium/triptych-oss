import { describe, expect, it } from 'vitest';
import { DISCOUNTS, addUse, chosenDiscounts, discountRule, discountWeek, removeThisWeek, toggleDiscount, weekStart, type Discount } from './discounts';

const weekly = 'weekly-card';
const sample: Discount = { id: weekly, name: '週 1 回のカード', where: '金土の上映', perUse: 2, weekly: true };

describe('映画の割引', () => {
  it('週は月曜から日曜（2026-12-21 が月曜）', () => {
    expect(['2026-12-21', '2026-12-25', '2026-12-27'].map(weekStart)).toEqual(['2026-12-21', '2026-12-21', '2026-12-21']);
    expect(weekStart('2026-12-28')).toBe('2026-12-28');
    expect(weekStart('2027-01-01')).toBe('2026-12-28'); // 年をまたぐ
  });
  it('今週使ったか・次に使える日（ほかの割引の分は数えない）', () => {
    const uses = [{ discount: weekly, boughtOn: '2026-12-18', tickets: 2 }];
    expect(discountWeek(uses, weekly, '2026-12-20')).toEqual({ used: uses[0], nextFrom: '2026-12-21' }); // 日曜はまだ前の週
    expect(discountWeek(uses, weekly, '2026-12-21')).toEqual({ used: null, nextFrom: '2026-12-28' });
    expect(discountWeek(uses, 'aeon-card', '2026-12-20').used).toBeNull();
  });
  it('足す・その割引の今週の分だけ取り消す・50 件まで', () => {
    const uses = addUse([{ discount: weekly, boughtOn: '2026-12-18', tickets: 2 }, { discount: 'other', boughtOn: '2026-12-22', tickets: 1 }], weekly, '2026-12-22', 1);
    expect(discountWeek(uses, weekly, '2026-12-26').used).toEqual({ discount: weekly, boughtOn: '2026-12-22', tickets: 1 });
    expect(removeThisWeek(uses, weekly, '2026-12-26').map((u) => [u.discount, u.boughtOn])).toEqual([[weekly, '2026-12-18'], ['other', '2026-12-22']]);
    const many = Array.from({ length: 50 }, () => ({ discount: weekly, boughtOn: '2026-01-05', tickets: 2 }));
    expect(addUse(many, weekly, '2026-12-22', 2)).toHaveLength(50);
  });
  it('決まりの文（週 1 回と 1 回の枚数を分けて書く）', () => {
    expect(discountRule(sample)).toBe('週 1 回・その 1 回で 2 枚まで');
    expect(chosenDiscounts(['aeon-card', 'unknown']).map(discountRule)).toEqual(['1 回で 2 枚まで（本人と同伴 1 名）']);
  });
  it('選ぶ・外す（候補の順にそろえる）', () => {
    expect(toggleDiscount(['aeon-card-thanks'], 'aeon-card', true)).toEqual(['aeon-card', 'aeon-card-thanks']);
    expect(toggleDiscount(['aeon-card', 'aeon-card-thanks', 'gone'], 'aeon-card', false)).toEqual(['aeon-card-thanks']);
    expect(new Set(DISCOUNTS.map((d) => d.id)).size).toBe(DISCOUNTS.length);
    expect(DISCOUNTS.every((d) => /^[a-z0-9-]{1,40}$/.test(d.id))).toBe(true); // collector が受ける形
  });
});
