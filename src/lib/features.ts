// collector の機能フラグ（GET /api/health の features）。公開版は AniList なしで出る。
import { apiGet } from './api';

interface HealthDTO {
  features?: { anilist?: boolean };
}

type Fetcher = () => Promise<HealthDTO>;

const LOAD_TIMEOUT_MS = 4000;

let anilist = true;
let loading: Promise<void> | null = null;
const listeners = new Set<(anilist: boolean) => void>();

function set(next: boolean) {
  if (next === anilist) return;
  anilist = next;
  for (const fn of listeners) fn(next);
}

/** 既定は有効。health の取得に失敗した時・features が無い古い collector でも有効のまま（今までどおり）。 */
export function anilistEnabled(): boolean {
  return anilist;
}

/** 最初に今の値で1回呼び、状態が変わるたびに呼ぶ。解除関数を返す。 */
export function subscribeFeatures(fn: (anilist: boolean) => void): () => void {
  listeners.add(fn);
  fn(anilist);
  return () => {
    listeners.delete(fn);
  };
}

/** /api/health を1回だけ読む（2回目以降は同じ Promise）。例外は投げない。 */
export function loadFeatures(fetcher: Fetcher = () => apiGet<HealthDTO>('/api/health')): Promise<void> {
  loading ??= (async () => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const timeout = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('health timeout')), LOAD_TIMEOUT_MS);
      });
      const health = await Promise.race([fetcher(), timeout]);
      // features.anilist が false の時だけ無効。欠けていれば有効
      set(health.features?.anilist !== false);
    } catch {
      set(true); // 取れなければ有効（オフラインでも今までどおり）
    } finally {
      clearTimeout(timer);
    }
  })();
  return loading;
}

/** テスト用: 状態と読み込み済みの記録を戻す。 */
export function resetFeaturesForTest(value = true): void {
  loading = null;
  anilist = value;
}
