import { describe, expect, it } from 'vitest';
import { GUIDE_IDS, guideFor, guideId } from './guide';
import type { RouteName } from './router.svelte';

const all = { anilist: true, syoboi: true };
const none = { anilist: false, syoboi: false };
const ROUTES: RouteName[] = ['home', 'library', 'work', 'calendar', 'settings', 'search', 'catalog', 'season'];

describe('画面の説明', () => {
  it('どの画面にも説明があり、カタログは一覧と作品で分かれる', () => {
    const ids = ROUTES.map((name) => guideId({ name, params: {} }));
    expect(new Set([...ids, guideId({ name: 'catalog', params: { id: 'x' } })])).toEqual(new Set(GUIDE_IDS));
    expect(guideId({ name: 'catalog', params: { id: 'x' } })).toBe('entry');
  });

  it('公開版に無い機能（絶対見る・来期のアニメ）は、説明にも出さない', () => {
    const text = (features: typeof all) =>
      ROUTES.filter((name) => name !== 'season').flatMap((name) => guideFor({ name, params: {} }, features).points.map((p) => p.term + p.text)).join();
    expect(text(all)).toMatch(/絶対見る/);
    expect(text(none)).not.toMatch(/絶対見る|来期/);
    for (const name of ROUTES) expect(guideFor({ name, params: {} }, none).points.length).toBeGreaterThan(0);
  });

  it('短く保つ（1画面 4 つまで、1つ 60 字まで）', () => {
    for (const name of ROUTES) {
      const { points } = guideFor({ name, params: {} }, all);
      expect(points.length).toBeLessThanOrEqual(4);
      for (const p of points) expect(p.text.length).toBeLessThanOrEqual(60);
    }
  });
});
