import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  anilistEnabled,
  loadFeatures,
  reloadFeatures,
  resetFeaturesForTest,
  subscribeFeatures,
  syoboiEnabled,
  type Features,
} from './features';

beforeEach(() => resetFeaturesForTest());

describe('features', () => {
  it('既定は有効', () => {
    expect(anilistEnabled()).toBe(true);
    expect(syoboiEnabled()).toBe(true);
  });

  it('features.anilist が false なら無効にし、購読者へ知らせる', async () => {
    const seen: Features[] = [];
    subscribeFeatures((f) => seen.push(f));
    await loadFeatures(async () => ({ features: { anilist: false } }));
    expect(anilistEnabled()).toBe(false);
    expect(syoboiEnabled()).toBe(true);
    expect(seen).toEqual([
      { anilist: true, syoboi: true },
      { anilist: false, syoboi: true },
    ]);
  });

  it('features.syoboi が false ならしょぼいカレンダーだけ無効', async () => {
    await loadFeatures(async () => ({ features: { anilist: true, syoboi: false } }));
    expect(anilistEnabled()).toBe(true);
    expect(syoboiEnabled()).toBe(false);
  });

  it('値が変わらなければ購読者へ知らせない', async () => {
    const seen: Features[] = [];
    subscribeFeatures((f) => seen.push(f));
    await loadFeatures(async () => ({ features: { anilist: true, syoboi: true } }));
    expect(seen).toHaveLength(1);
  });

  it('features が無い古い collector は有効', async () => {
    await loadFeatures(async () => ({}));
    expect(anilistEnabled()).toBe(true);
    expect(syoboiEnabled()).toBe(true);
  });

  it('テスト用の戻しは true / false で両方、部分指定で片方だけ', () => {
    resetFeaturesForTest(false);
    expect([anilistEnabled(), syoboiEnabled()]).toEqual([false, false]);
    resetFeaturesForTest({ syoboi: false });
    expect([anilistEnabled(), syoboiEnabled()]).toEqual([true, false]);
  });

  it('取得に失敗したら有効のまま（例外を投げない）', async () => {
    await expect(
      loadFeatures(async () => {
        throw new Error('offline');
      }),
    ).resolves.toBeUndefined();
    expect(anilistEnabled()).toBe(true);
  });

  it('読み直すと、前に取れなかった値も新しい答えで置き換える', async () => {
    await loadFeatures(async () => {
      throw new Error('401');
    });
    expect(anilistEnabled()).toBe(true);
    await reloadFeatures(async () => ({ features: { anilist: false, syoboi: false } }));
    expect([anilistEnabled(), syoboiEnabled()]).toEqual([false, false]);
  });

  it('読むのは1回だけ', async () => {
    const fetcher = vi.fn(async () => ({ features: { anilist: false } }));
    await loadFeatures(fetcher);
    await loadFeatures(fetcher);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
