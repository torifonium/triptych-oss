import { describe, expect, it } from 'vitest';
import { episodeBadge, episodeBadgeText, eventEpisodeBadge, releaseEpisode, releaseEpisodeBadge } from './episode';

describe('episodeBadge', () => {
  it('全話数が分かれば「第11話／全12話」、あと1話', () => {
    expect(episodeBadge(11, 12)).toEqual({ text: '第11話／全12話', note: 'あと1話', left: 1 });
  });
  it('残り2話以内は「あと2話」、3話以上は札だけ', () => {
    expect(episodeBadge(10, 12)?.note).toBe('あと2話');
    expect(episodeBadge(9, 12)?.note).toBeNull();
  });
  it('最終話', () => {
    expect(episodeBadge(12, 12)).toEqual({ text: '第12話／全12話', note: '最終話', left: 0 });
    expect(episodeBadgeText(episodeBadge(12, 12)!)).toBe('第12話／全12話（最終話）');
  });
  it('全話数が無い・話数より小さい時は「第N話」だけ', () => {
    expect(episodeBadge(3, null)).toEqual({ text: '第3話', note: null, left: null });
    expect(episodeBadge(3, undefined)).toEqual({ text: '第3話', note: null, left: null });
    expect(episodeBadge(13, 12)).toEqual({ text: '第13話', note: null, left: null });
  });
  it('話数が無い・0 以下なら出さない', () => {
    expect(episodeBadge(null, 12)).toBeNull();
    expect(episodeBadge(0, 12)).toBeNull();
  });
});

describe('releaseEpisode', () => {
  it('externalId の末尾から、無ければ label の「第N話」から', () => {
    expect(releaseEpisode({ kind: 'episode', externalId: '1234:11', label: '' })).toBe(11);
    expect(releaseEpisode({ kind: 'episode', label: '第2期 第5話' })).toBe(5);
    expect(releaseEpisode({ kind: 'episode', externalId: '1234:next', label: '第7話' })).toBe(7);
  });
  it('放送でなければ null', () => {
    expect(releaseEpisode({ kind: 'volume', externalId: '978', label: '第3巻' })).toBeNull();
  });
  it('Edition の syncHints.episodes で全話数を足す', () => {
    const edition = { syncHints: { episodes: 12 } };
    expect(releaseEpisodeBadge({ kind: 'episode', externalId: '9:12', label: '第12話' }, edition)?.note).toBe('最終話');
    expect(releaseEpisodeBadge({ kind: 'episode', externalId: '9:3', label: '第3話' }, undefined)?.text).toBe('第3話');
  });
});

describe('eventEpisodeBadge', () => {
  it('event.episode・total を使い、古い collector では label から読む', () => {
    expect(eventEpisodeBadge({ event: 'episode', label: '第11話', episode: 11, total: 12 })?.text).toBe('第11話／全12話');
    expect(eventEpisodeBadge({ event: 'episode', label: '第4話' })?.text).toBe('第4話');
  });
  it('放送以外は出さない', () => {
    expect(eventEpisodeBadge({ event: 'season-start', label: '放送開始' })).toBeNull();
  });
});
