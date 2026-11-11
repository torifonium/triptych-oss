import { beforeEach, describe, expect, it, vi } from 'vitest';
import { anilistEnabled, loadFeatures, resetFeaturesForTest, subscribeFeatures } from './features';

beforeEach(() => resetFeaturesForTest());

describe('features', () => {
  it('既定は有効', () => {
    expect(anilistEnabled()).toBe(true);
  });

  it('features.anilist が false なら無効にし、購読者へ知らせる', async () => {
    const seen: boolean[] = [];
    subscribeFeatures((v) => seen.push(v));
    await loadFeatures(async () => ({ features: { anilist: false } }));
    expect(anilistEnabled()).toBe(false);
    expect(seen).toEqual([true, false]);
  });

  it('features が無い古い collector は有効', async () => {
    await loadFeatures(async () => ({}));
    expect(anilistEnabled()).toBe(true);
  });

  it('取得に失敗したら有効のまま（例外を投げない）', async () => {
    await expect(
      loadFeatures(async () => {
        throw new Error('offline');
      }),
    ).resolves.toBeUndefined();
    expect(anilistEnabled()).toBe(true);
  });

  it('読むのは1回だけ', async () => {
    const fetcher = vi.fn(async () => ({ features: { anilist: false } }));
    await loadFeatures(fetcher);
    await loadFeatures(fetcher);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });
});
