import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  addWatch,
  byDeadline,
  deadlineText,
  dueCount,
  dueTasks,
  fetchRelatedFilms,
  fetchWatch,
  nearTasks,
  patchWatch,
  pendingTasks,
  removeWatch,
  reserveDeadline,
  reserveSpan,
  reserveStatus,
  sendTestNotification,
  taskLine,
  saveWatchSettings,
} from './api';
import { bonusText, priceText, saleText } from './tickets';
import type { WatchItem, WatchReminder, WatchTicket } from './types';

const calls: { url: string; init?: RequestInit }[] = [];
function stub(status: number, body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return { ok: status < 400, status, json: async () => body } as Response;
    }),
  );
}
beforeEach(() => {
  calls.length = 0;
  localStorage.clear();
});
afterEach(() => vi.unstubAllGlobals());

const w = (id: string, reminders: WatchItem['reminders']): WatchItem => ({
  entryId: id, clusterId: null, title: id, cover: null, firstBroadcast: null, stations: [], specials: [], reserveFrom: null,
  finalEpisode: null, episodes: null, film: false, releaseDate: null, nextEpisode: null, reservedAt: null, clearedAt: null, tickets: [], reminders,
});

describe('watch API', () => {
  it('GET /api/watch: 欠けた欄は null・空にそろえる', async () => {
    stub(200, { items: [{ entryId: 'anilist:1', title: 'a', reminders: [{ kind: 'reserve', state: 'due', from: '2026-12-27' }] }], settings: { macNotify: true } });
    const page = await fetchWatch();
    expect(page.items[0]).toMatchObject({ clusterId: null, reserveFrom: null, episodes: null });
    expect(page.settings).toEqual({ macNotify: true, theaters: [], discounts: [], discountUses: [], notifier: false });
    expect(page.items[0]).toMatchObject({ film: false, tickets: [] });
  });
  it('古い collector の PATCH の答え（tickets なし）でも、知らせの一覧は動く', async () => {
    stub(200, { entryId: 'anilist:1', title: 'a', reminders: [{ kind: 'reserve', state: 'due', from: '2026-12-27' }] });
    expect(pendingTasks([await patchWatch('anilist:1', { reserved: false })])).toHaveLength(1);
    stub(200, { items: [{ entryId: 'anilist:2', releaseDate: '2027-03-26' }] });
    expect((await fetchWatch()).items[0].film).toBe(true);
  });
  it('古い collector（404）は空', async () => {
    stub(404, { detail: 'Not Found' });
    expect((await fetchWatch()).items).toEqual([]);
  });
  it('PUT・DELETE・PATCH は entryId を URL エンコードする', async () => {
    stub(200, {});
    await addWatch('anilist:12');
    expect(calls[0].url).toBe('/api/watch/anilist%3A12');
    expect(calls[0].init?.method).toBe('PUT');
    await patchWatch('anilist:12', { reserved: true });
    expect(calls[1].init?.method).toBe('PATCH');
    expect(calls[1].init?.body).toBe('{"reserved":true}');
    stub(204, null);
    await removeWatch('anilist:12');
    expect(calls[2].init?.method).toBe('DELETE');
  });
  it('設定とテスト通知', async () => {
    stub(200, { macNotify: false, notifier: true });
    await saveWatchSettings({ macNotify: false });
    expect(calls[0]).toMatchObject({ url: '/api/watch/settings' });
    expect(calls[0].init?.body).toBe('{"macNotify":false}');
    stub(200, { ok: false, detail: 'denied' });
    expect(await sendTestNotification()).toEqual({ ok: false, detail: 'denied' });
    expect(calls[1].init?.method).toBe('POST');
  });
});

describe('知らせの数え方', () => {
  const items = [
    w('a', [{ kind: 'reserve', state: 'upcoming', from: '2026-12-30' }, { kind: 'clear', state: 'done', from: '2026-12-01' }]),
    w('b', [{ kind: 'reserve', state: 'due', from: '2026-12-20' }]),
    w('c', [{ kind: 'clear', state: 'due', from: '2026-12-05' }]),
    w('d', [{ kind: 'reserve', state: 'upcoming', from: '2027-03-01' }]),
  ];
  it('ベルのバッジは due の数（done・upcoming は数えない）', () => {
    expect(dueCount(items)).toBe(2);
    expect(dueCount([])).toBe(0);
  });
  it('due が先、同じ中では from の順。近い upcoming だけ', () => {
    expect(pendingTasks(items).map((t) => t.entryId)).toEqual(['c', 'b', 'a', 'd']);
    expect(nearTasks(items, '2026-12-20').map((t) => t.entryId)).toEqual(['a']);
  });
  it('予約の期間の書き方。初回が不明なら出さない', () => {
    expect(reserveSpan('2026-12-27', { date: '2027-01-03', time: '24:00' })).toBe('予約 12/27〜1/3 24:00');
    expect(reserveSpan('2026-12-27', null)).toBeNull();
  });
});

describe('しめきりと予約の札', () => {
  const task = (until: string | null, kind: 'reserve' | 'clear' = 'reserve') => ({
    kind,
    until: until ? { date: until, time: '24:00' } : null,
  });

  it('しめきりまでの日数・今日・過ぎた', () => {
    expect(reserveDeadline(task('2026-12-30'), '2026-12-27')).toEqual({ kind: 'days', days: 3 });
    expect(deadlineText(reserveDeadline(task('2026-12-30'), '2026-12-30')!)).toBe('今日がしめきり');
    expect(deadlineText(reserveDeadline(task('2026-12-30'), '2027-01-02')!)).toBe('初回放送を過ぎました');
    expect(reserveDeadline(task(null, 'clear'), '2026-12-27')).toBeNull();
  });

  it('カードの札：目安・予約できる・済み・過ぎた・未定', () => {
    const first = { date: '2026-12-30', time: '24:00' };
    expect(reserveStatus('2026-12-23', first, '2026-12-10', null)).toEqual({ kind: 'plan', text: '予約の目安 12/23〜12/30 24:00' });
    expect(reserveStatus('2026-12-23', first, '2026-12-27', null)).toMatchObject({ kind: 'open', today: false, text: '予約できます・しめきり 12/30 24:00（あと 3 日）' });
    expect(reserveStatus('2026-12-23', first, '2026-12-30', null)).toMatchObject({ kind: 'open', today: true });
    expect(reserveStatus('2026-12-23', first, '2026-12-27', { reservedAt: 'x' })).toEqual({ kind: 'done', text: '予約済み' });
    expect(reserveStatus('2026-12-23', first, '2027-01-02', { reservedAt: null })).toEqual({ kind: 'past', text: '初回放送を過ぎました' });
    expect(reserveStatus('2026-12-23', first, '2027-01-02', null)).toBeNull();
    expect(reserveStatus(null, null, '2026-12-10', { reservedAt: null })?.kind).toBe('unknown');
    expect(reserveStatus(null, null, '2026-12-10', null)).toBeNull();
  });
});

describe('映画の知らせ', () => {
  const ticket = (id: string, over: Partial<WatchTicket> = {}): WatchTicket => ({
    id, name: 'ムビチケカード', price: 1600, saleFrom: '2026-12-11', saleFromTime: null, saleUntil: null, saleUntilTime: null,
    hasBonus: true, bonus: 'クリアファイル', limited: false, page: null, mark: null, ...over,
  });
  const due = (ticketId: string, over: Partial<WatchReminder> = {}): WatchReminder => ({
    kind: 'ticket', state: 'due', from: '2026-12-11', until: { date: '2027-03-04', time: null }, ticketId, ...over,
  });
  const film = (reminders: WatchReminder[], tickets: WatchTicket[]): WatchItem => ({ ...w('film', reminders), film: true, tickets });

  it('特典の無い前売り券はやることに数えない', () => {
    const items = [film([due('a'), due('b', { quiet: true })], [ticket('a'), ticket('b', { hasBonus: false, bonus: null })])];
    expect(dueTasks(items).map((t) => t.ticket?.id)).toEqual(['a']);
  });
  it('数量限定は、しめきりが先の予約より上に並ぶ', () => {
    const items = [film([due('a'), due('b')], [ticket('a'), ticket('b', { limited: true })]), w('show', [{ kind: 'reserve', state: 'due', from: '2026-12-10', until: { date: '2026-12-19', time: null } }])];
    expect(byDeadline(dueTasks(items), '2026-12-14').map((t) => t.ticket?.id ?? t.entryId)).toEqual(['b', 'show', 'a']);
  });
  it('座席は目安と書く', () => {
    expect(taskLine({ kind: 'seat', from: '2027-03-03', fromTime: '00:00', until: { date: '2027-03-05', time: null } })).toBe('座席の予約 3/3 0:00 から（目安）・3/5 公開');
    expect(taskLine({ kind: 'seat', from: '2027-03-02', fromTime: '18:00', until: null, theater: 'テスト館' })).toBe('テスト館の座席の予約 3/2 18:00 から（目安）');
  });
  it('前売り券の文：発売日・値段・特典。読めなかった所は公式で確認', () => {
    const today = '2026-12-14';
    expect(saleText(ticket('a', { saleFrom: '2026-12-18', saleFromTime: '10:00' }), today)).toBe('12/18 10:00 発売');
    expect(saleText(ticket('a', { saleFrom: today }), today)).toBe('今日 12/14 発売');
    expect(saleText(ticket('a'), today)).toBe('発売中（12/11〜）');
    expect(saleText(ticket('a', { saleUntil: '2027-02-10', saleUntilTime: '23:59' }), today)).toBe('発売中（2/10 23:59 まで）');
    expect(saleText(ticket('a', { saleFrom: null }), today)).toBe('発売日は公式サイトで確認');
    expect(bonusText(ticket('a', { limited: true }))).toBe('特典：クリアファイル（数量限定）');
    expect(bonusText(ticket('a', { bonus: null }))).toBe('特典あり（中身は公式サイトで確認）');
    expect(bonusText(ticket('a', { hasBonus: false, bonus: null }))).toBeNull();
    expect(priceText(ticket('a'))).toBe('1,600円');
  });
  it('この作品の映画：entry を並べて聞き、古い collector（404・405）は空', async () => {
    stub(200, []);
    await fetchRelatedFilms(['anilist:1', 'anilist:2']);
    expect(calls[0].url).toBe('/api/watch/films?entry=anilist%3A1&entry=anilist%3A2');
    stub(405, { detail: 'Method Not Allowed' });
    expect(await fetchRelatedFilms([])).toEqual([]);
  });
});
