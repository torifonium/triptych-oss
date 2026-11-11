import { describe, expect, it } from 'vitest';
import { displayReleaseLabel, statusLabel, workStatusLabel } from './labels';

describe('statusLabel', () => {
  it('アニメは見ている、文庫・漫画・Web 小説は読んでいる。媒体が分からなければ両方', () => {
    expect(statusLabel('active', 'anime')).toBe('見ている');
    expect(statusLabel('active', 'light-novel')).toBe('読んでいる');
    expect(statusLabel('active', 'manga')).toBe('読んでいる');
    expect(statusLabel('active', 'web-novel')).toBe('読んでいる');
    expect(statusLabel('active')).toBe('見ている・読んでいる');
  });

  it('active 以外は媒体で変わらない', () => {
    expect(statusLabel('plan', 'anime')).toBe('気になる');
    expect(statusLabel('done', 'manga')).toBe('完了');
  });
});

describe('workStatusLabel', () => {
  it('作品の active は、進めている媒体の言葉にする', () => {
    expect(workStatusLabel('active', [{ status: 'active', mediaType: 'anime' }, { status: 'plan', mediaType: 'manga' }])).toBe('見ている');
    expect(workStatusLabel('active', [{ status: 'active', mediaType: 'manga' }, { status: 'active', mediaType: 'light-novel' }])).toBe('読んでいる');
    expect(workStatusLabel('active', [{ status: 'active', mediaType: 'anime' }, { status: 'active', mediaType: 'manga' }])).toBe(
      '見ている・読んでいる',
    );
    expect(workStatusLabel('plan', [{ status: 'plan', mediaType: 'anime' }])).toBe('気になる');
  });
});

describe('displayReleaseLabel', () => {
  it('数字だけの巻は「◯巻」、末尾が数字の巻は数字に「巻」を付ける', () => {
    expect(displayReleaseLabel({ kind: 'volume', label: '5' })).toBe('5巻');
    expect(displayReleaseLabel({ kind: 'volume', label: '外伝小蘭回想録 1' })).toBe('外伝小蘭回想録 1巻');
    expect(displayReleaseLabel({ kind: 'volume', label: '第3部 10' })).toBe('第3部 10巻');
  });

  it('すでに巻と書いてあるもの・数字で終わらないもの・巻以外はそのまま', () => {
    expect(displayReleaseLabel({ kind: 'volume', label: '第12巻' })).toBe('第12巻');
    expect(displayReleaseLabel({ kind: 'volume', label: '第3部[10]' })).toBe('第3部[10]');
    expect(displayReleaseLabel({ kind: 'volume', label: '短編集' })).toBe('短編集');
    expect(displayReleaseLabel({ kind: 'episode', label: '3' })).toBe('3');
  });
});
