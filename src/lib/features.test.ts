import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  anilistEnabled,
  loadFeatures,
  reloadFeatures,
  resetFeaturesForTest,
  subscribeFeatures,
  syoboiEnabled,
  type Features,
  waitForFeatures,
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
    ).resolves.toBe(false);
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

describe('waitForFeatures（窓が collector より先に開いた時）', () => {
  beforeEach(() => {
    resetFeaturesForTest();
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    resetFeaturesForTest();
  });

  it('最初から読めれば待たずに false', async () => {
    const fetcher = vi.fn().mockResolvedValue({ features: { anilist: true, syoboi: true } });
    await expect(waitForFeatures(fetcher)).resolves.toBe(false);
    expect(fetcher).toHaveBeenCalledTimes(1);
  });

  it('つながらない間は聞き直し、つながったら true と本当の値', async () => {
    const fetcher = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValue({ features: { anilist: false, syoboi: true } });
    const waited = waitForFeatures(fetcher);
    await vi.advanceTimersByTimeAsync(4_000);
    await expect(waited).resolves.toBe(true);
    expect(fetcher).toHaveBeenCalledTimes(3);
    expect(anilistEnabled()).toBe(false);
  });

  it('つながらないままなら 1 分であきらめて false', async () => {
    const waited = waitForFeatures(vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await vi.advanceTimersByTimeAsync(62_000);
    await expect(waited).resolves.toBe(false);
    expect(anilistEnabled()).toBe(true);
  });
});
