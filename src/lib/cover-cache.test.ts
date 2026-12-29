import { afterEach, expect, it, vi } from 'vitest';
import { keepCovers } from './cover-cache';

afterEach(() => vi.unstubAllGlobals());

const ani = (size: string, name: string) => `https://s4.anilist.co/file/anilistcdn/media/anime/cover/${size}/${name}.jpg`;

function stubCache(have: string[], refuse: string[] = []) {
  const added: string[] = [];
  vi.stubGlobal('caches', {
    open: async () => ({
      keys: async () => have.map((url) => ({ url })),
      add: async (req: Request) => {
        if (refuse.includes(req.url)) throw new TypeError('Failed to fetch');
        added.push(req.url);
      },
    }),
  });
  return added;
}

it('まだ無い表紙だけを中くらいの1版で取り、1枚取れなくても続ける', async () => {
  const added = stubCache([ani('medium', 'a')], ['https://example.test/x.jpg']);
  await keepCovers([ani('small', 'a'), ani('large', 'b'), ani('small', 'b'), 'https://example.test/x.jpg', undefined, 'javascript:1', ani('large', 'c')]);
  expect(added).toEqual([ani('medium', 'b'), ani('medium', 'c')]);
});

it('保存の仕組みが無いブラウザでは何もしない', async () => {
  vi.stubGlobal('caches', undefined);
  await expect(keepCovers([ani('large', 'a')])).resolves.toBeUndefined();
});
