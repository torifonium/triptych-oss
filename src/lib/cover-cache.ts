// オフラインでも表紙が出るように、つながっている間に取っておく。画面で見た表紙は Service Worker が同じ入れ物に残す（vite.config.ts）。
import { keptCoverUrl } from './components/cover';
import { isSafeHttpUrl } from './components/release-view';

const COVER_CACHE = 'covers'; // vite.config.ts の cacheName と同じ

/** まだ無い表紙だけを1枚ずつ取る。取れない1枚は飛ばす（次に開いた時にまた試す）。 */
export async function keepCovers(urls: Iterable<string | null | undefined>): Promise<void> {
  if (typeof caches === 'undefined') return;
  const cache = await caches.open(COVER_CACHE);
  const have = new Set((await cache.keys()).map((request) => request.url));
  for (const url of urls) {
    if (!url || !isSafeHttpUrl(url)) continue;
    const kept = keptCoverUrl(url);
    if (have.has(kept)) continue;
    have.add(kept);
    try {
      // reload: ブラウザの手元に残る <img> の写しには、別サイトから読む許しの印が無く、使うと失敗する
      await cache.add(new Request(kept, { mode: 'cors', credentials: 'omit', cache: 'reload' }));
    } catch {
      // つながらない・読ませないサイト。画面では文字の表紙になる
    }
  }
}
