import { describe, expect, it } from 'vitest';
import { genreLabels } from './genres';

describe('genreLabels', () => {
  it('訳のある語だけを日本語で出し、同じ訳は1つにする', () => {
    expect(genreLabels(['Sci-Fi', 'Mecha'], ['Real Robot', 'Time Loop', 'School'])).toEqual(['SF', 'ロボット', '学園']);
  });

  it('投稿サイトの語はそのまま（分類の括弧と注意書きは外す）', () => {
    expect(genreLabels(['ハイファンタジー〔ファンタジー〕'], ['R15', '残酷な描写あり', '料理'])).toEqual(['ハイファンタジー', '料理']);
  });

  it('投稿サイトの英字のジャンル・タグも、よく使われるものは出す', () => {
    expect(genreLabels(['SF'], ['VRMMO', 'F0004-4'])).toEqual(['SF', 'VRMMO']);
  });

  it('多すぎる時は先頭から limit 個', () => {
    expect(genreLabels(['Action', 'Drama', 'Comedy'], [], 2)).toEqual(['アクション', 'ドラマ']);
    expect(genreLabels([])).toEqual([]);
  });
});
