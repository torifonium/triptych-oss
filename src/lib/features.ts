// collector の機能フラグ（GET /api/health の features）。公開版は AniList・しょぼいカレンダーなしで出る。
import { apiGet } from './api';

export interface Features {
  anilist: boolean;
  syoboi: boolean;
}

interface HealthDTO {
  features?: { anilist?: boolean; syoboi?: boolean };
}

type Fetcher = () => Promise<HealthDTO>;

const LOAD_TIMEOUT_MS = 4000;
const RETRY_MS = 2000;
const WAIT_MS = 60_000;
const ALL_ON: Features = Object.freeze({ anilist: true, syoboi: true });

let current: Features = ALL_ON;
let loading: Promise<boolean> | null = null;
const listeners = new Set<(features: Features) => void>();

function set(next: Features) {
  if (next.anilist === current.anilist && next.syoboi === current.syoboi) return;
  current = Object.freeze({ ...next });
  for (const fn of listeners) fn(current);
}

/** 既定は有効。health の取得に失敗した時・features が無い古い collector でも有効のまま（今までどおり）。 */
export function anilistEnabled(): boolean {
  return current.anilist;
}

/** anilistEnabled と同じ決まり。 */
export function syoboiEnabled(): boolean {
  return current.syoboi;
}

/** 最初に今の値で1回呼び、状態が変わるたびに呼ぶ。解除関数を返す。 */
export function subscribeFeatures(fn: (features: Features) => void): () => void {
  listeners.add(fn);
  fn(current);
  return () => {
    listeners.delete(fn);
  };
}

/** /api/health を1回だけ読む（2回目以降は同じ Promise）。読めたかを返し、例外は投げない。 */
export function loadFeatures(fetcher: Fetcher = () => apiGet<HealthDTO>('/api/health')): Promise<boolean> {
  loading ??= (async () => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      const timeout = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error('health timeout')), LOAD_TIMEOUT_MS);
      });
      const health = await Promise.race([fetcher(), timeout]);
      // false の時だけ無効。欠けていれば有効
      set({ anilist: health.features?.anilist !== false, syoboi: health.features?.syoboi !== false });
      return true;
    } catch {
      set(ALL_ON); // 取れなければ有効（オフラインでも今までどおり）
      return false;
    } finally {
      clearTimeout(timer);
    }
  })();
  return loading;
}

/** 読み込み済みの記録を捨てて読み直す。接続先やトークンを変えた後に呼ぶ（変える前は 401 などで取れていないことがある）。 */
export function reloadFeatures(fetcher?: Fetcher): Promise<boolean> {
  loading = null;
  return loadFeatures(fetcher);
}

/**
 * collector につながるまで、2秒おきに最大1分待つ。Mac にログインした直後は、開き直された窓の方が collector より先に出ることがある。
 * 待ってからつながった時だけ true（先に読みに行って失敗した所を読み直す合図）。
 */
export async function waitForFeatures(fetcher?: Fetcher): Promise<boolean> {
  const until = Date.now() + WAIT_MS;
  if (await loadFeatures(fetcher)) return false;
  while (Date.now() < until) {
    await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
    if (await reloadFeatures(fetcher)) return true;
  }
  return false;
}

/** テスト用: 状態と読み込み済みの記録を戻す。true / false は両方をそろえる。 */
export function resetFeaturesForTest(value: boolean | Partial<Features> = true): void {
  loading = null;
  current =
    typeof value === 'boolean'
      ? Object.freeze({ anilist: value, syoboi: value })
      : Object.freeze({ ...ALL_ON, ...value });
}
