import { describe, expect, it } from 'vitest';
import { bookSeries, entryOfRefs, introCredit, mainStaff, officialLinks, peopleOf, readPlaces, seasonNotes, watchPlaces, workFacts, type Pair } from './about';
import { makeEntry } from './fixtures.test-util';
import type { CatalogEntry, CatalogWorkDetail } from './types';

const TODAY = '2026-12-23';
const anime = (over: Partial<CatalogEntry> = {}) => makeEntry({ source: 'anilist', externalId: '2', kind: 'anime', format: 'TV', ...over });
const book = (externalId: string, over: Partial<CatalogEntry>) => makeEntry({ source: 'ndl', externalId, kind: 'book', ...over });
const detail = (over: Partial<CatalogWorkDetail>): CatalogWorkDetail => ({ id: 'w', title: '空の宿', kinds: [], entries: [], candidates: [], ...over });
const lines = (d: CatalogWorkDetail, season?: CatalogEntry) =>
  workFacts(d, season, TODAY).map((f) => `${f.label}: ${f.items.map((i) => i.text).join('・')}`);

describe('seasonNotes', () => {
  it('歌った人を主題歌に付け、各話は話数の順にする', () => {
    const notes = seasonNotes(
      anime({
        extra: {
          songs: [
            { kind: 'OP', title: 'そら', credits: [['作詞・作曲', 'A'], ['歌', '空組']] },
            { kind: 'ED', title: 'よる', credits: [['作詞', 'B'], ['作曲・編曲・歌', 'C']] },
            { kind: '挿入歌', title: 'あめ', credits: [['歌詞', 'D']] },
          ],
          subtitles: { '10': '十', '2': '二' },
        },
      }),
    );
    expect(notes.songs.map((s) => `${s.kind} ${s.title} ${s.artist}`)).toEqual(['OP そら 空組', 'ED よる C', '挿入歌 あめ ']);
    expect(notes.episodes).toEqual([['2', '二'], ['10', '十']]);
  });

  it('無い・壊れた値は空', () => {
    expect(seasonNotes(anime())).toEqual({ staff: [], cast: [], songs: [], episodes: [] });
    expect(seasonNotes(anime({ extra: { staff: 'x', cast: [['役だけ'], ['ソラ', '声 一郎']] } })).cast).toEqual([['ソラ', '声 一郎']]);
  });
});

describe('peopleOf', () => {
  it('人ごとに分け、注記を外し、注記の無い人を先にする', () => {
    expect(peopleOf('岡村 明、山崎 和(#70～#78)')).toEqual(['岡村 明', '山崎 和']);
    expect(peopleOf('石上 静(幼少期)、上村 祐')).toEqual(['上村 祐', '石上 静']);
    expect(peopleOf('満島 真(29歳、大人)、土屋 太(10歳)')).toEqual(['満島 真', '土屋 太']);
    expect(peopleOf('')).toEqual([]);
  });
});

describe('mainStaff', () => {
  it('監督・構成・キャラクターデザイン・音楽だけ（音響監督や音楽制作は入れない）', () => {
    const staff: Pair[] = [['監督・シリーズ構成', 'A'], ['音響監督', 'B'], ['キャラクターデザイン・総作画監督', 'C'], ['音楽制作', 'D'], ['音楽', 'E']];
    expect(mainStaff(staff).map(([, name]) => name)).toEqual(['A', 'C', 'E']);
  });
});

describe('見られる所・読める所', () => {
  it('配信サービスのリンクと、名前だけの配信先を合わせる', () => {
    const entry = anime({
      extra: {
        streaming: ['Netflix', 'dアニメストア'],
        links: [['Netflix', 'https://www.netflix.com/title/1'], ['TOKYO MX', 'https://s.mxtv.jp/x'], ['ニコニコチャンネル', 'https://ch.nicovideo.jp/x'], ['悪い', 'javascript:1']],
      },
    });
    expect(watchPlaces(entry)).toEqual([
      { text: 'Netflix', href: 'https://www.netflix.com/title/1' },
      { text: 'ニコニコ動画', href: 'https://ch.nicovideo.jp/x' },
      { text: 'dアニメストア' },
    ]);
  });

  it('漫画は公式サイトと X のほかのリンク', () => {
    const manga = makeEntry({
      source: 'anilist', externalId: '1', kind: 'manga',
      extra: {
        links: [
          ['公式サイト', 'https://a.example/'], ['少年ジャンプ＋', 'https://b.example/'], ['ピッコマ', 'https://c.example/'],
          ['X', 'https://x.com/a'], ['少年ジャンプ＋', 'https://b.example/2'],
        ],
      },
    });
    // 同じ名前は1つだけ（画面は名前を鍵に並べるので、重なると描けない）
    expect(readPlaces(manga)).toEqual([
      { text: '少年ジャンプ＋', href: 'https://b.example/' },
      { text: 'ピッコマ', href: 'https://c.example/' },
    ]);
  });
});

describe('workFacts', () => {
  const manga = makeEntry({ source: 'anilist', externalId: '1', kind: 'manga', creators: ['空野 花'], genres: ['Fantasy'], popularity: 5 });
  const first = anime({
    popularity: 90, studios: ['空スタジオ'], genres: ['Fantasy', 'Drama'], tags: ['Travel'], sourceMaterial: 'MANGA',
    extra: { staff: [['掲載誌', '月刊そら'], ['監督', '監督 一郎'], ['音響監督', 'x']], cast: [['ソラ', '声 一郎'], ['ヨル', '声 二子'], ['アサ', '声 一郎']], streaming: ['Netflix'] },
  });

  it('分かっている項目だけを、作品 → アニメの順に並べる', () => {
    const d = detail({
      origin: 'manga', nextDate: '2027-02-25', nextPrecision: 'day', nextLabel: '18巻',
      entries: [manga, first, book('b', { extra: { kindHint: 'manga', publisher: '空出版' } }), book('n', { extra: { kindHint: 'novel', publisher: '別の会社' } })],
    });
    expect(lines(d)).toEqual([
      '次の予定: 2027/2/25(木) 18巻', '原作: 漫画', '作者: 空野 花', '掲載: 月刊そら', '出版社: 空出版', '監督: 監督 一郎',
      '制作: 空スタジオ', '声優: 声 一郎・声 二子', '配信: Netflix', 'ジャンル: ファンタジー・ドラマ・旅',
    ]);
  });

  it('期を渡すと、アニメの項目はその期のもの（掲載誌はほかの期からでも）', () => {
    const second = anime({ externalId: '3', popularity: 1, studios: ['次のスタジオ'], extra: { staff: [['監督', '監督 二郎']] } });
    const out = lines(detail({ origin: 'manga', entries: [manga, first, second] }), second);
    expect(out).toContain('監督: 監督 二郎');
    expect(out).toContain('制作: 次のスタジオ');
    expect(out).toContain('掲載: 月刊そら');
  });

  it('原作の媒体の呼び方', () => {
    const origin = (over: Partial<CatalogWorkDetail>) => lines(detail(over)).find((l) => l.startsWith('原作'));
    const web = makeEntry({ source: 'narou', externalId: 'n1', kind: 'web-novel', creators: ['宿の人'] });
    expect(origin({ origin: 'novel', entries: [anime({ sourceMaterial: 'LIGHT_NOVEL' })] })).toBe('原作: ライトノベル');
    expect(origin({ origin: 'novel', entries: [anime({ sourceMaterial: 'MANGA' })] })).toBe('原作: 小説');
    expect(origin({ origin: 'novel', entries: [anime({ sourceMaterial: 'LIGHT_NOVEL' }), web] })).toBe('原作: Web 小説');
    expect(origin({ origin: 'anime', entries: [anime({ sourceMaterial: 'ORIGINAL' })] })).toBe('原作: オリジナルアニメ');
    expect(origin({ origin: 'anime', entries: [anime({ sourceMaterial: 'VIDEO_GAME' })] })).toBe('原作: ゲーム');
    expect(lines(detail({ entries: [web] }))).toEqual(['原作: Web 小説', '作者: 宿の人']);
    expect(lines(detail({ entries: [{ ...web, creators: ['宿の人＠書籍版 10月20日発売'] }] }))).toContain('作者: 宿の人');
    expect(lines(detail({ entries: [] }))).toEqual([]);
    // 原作の媒体が分からない（本だけの）作品は、漫画でも小説でも出版社を出す
    expect(lines(detail({ entries: [book('m', { creators: ['空野 花'], extra: { kindHint: 'manga', publisher: '空出版' } })] }))).toEqual(['作者: 空野 花', '出版社: 空出版']);
    // 小説の行に作者が無ければ、漫画の行から
    const novel = makeEntry({ source: 'anilist', externalId: '7', kind: 'novel' });
    expect(lines(detail({ origin: 'novel', entries: [novel, manga] }))).toContain('作者: 空野 花');
  });
});

describe('entryOfRefs', () => {
  it('Edition の参照の行。放送の行だけを持つ時は、同じ期の AniList の行', () => {
    const season = anime({ externalId: '2' });
    const twin = makeEntry({ source: 'syoboi', externalId: '10', kind: 'anime', twinOf: 'anilist:2' });
    const d = { entries: [anime({ externalId: '1' }), season, twin] };
    expect(entryOfRefs(d, [{ source: 'syoboi', externalId: '10' }])).toBe(season);
    expect(entryOfRefs(d, [{ source: 'manual', externalId: 'x' }, { source: 'anilist', externalId: '2' }])).toBe(season);
    expect(entryOfRefs(d, [{ source: 'anilist', externalId: '9' }])).toBeUndefined();
  });
});

describe('officialLinks・introCredit', () => {
  it('見せる期のものを先に、無ければほかの行から', () => {
    const a = anime({ externalId: '1', extra: { officialSite: 'https://one.example/', x: 'https://x.com/one' } });
    const b = anime({ externalId: '2', extra: { officialSite: 'https://two.example/' } });
    expect(officialLinks({ entries: [a, b] }, b).map((l) => l.href)).toEqual(['https://two.example/', 'https://x.com/one']);
    expect(officialLinks({ entries: [anime({ extra: { officialSite: 'javascript:1' } })] })).toEqual([]);
    const magazine = makeEntry({ source: 'anilist', externalId: '7', kind: 'manga', extra: { officialSite: 'https://magazine.example/' } });
    expect(officialLinks({ entries: [magazine, a] })[0].href).toBe('https://one.example/');
  });

  it('紹介文の出どころを書く', () => {
    expect(introCredit({ source: 'author', text: '', entryId: 'kakuyomu:1' })).toBe('作者の紹介（カクヨム）');
    expect(introCredit({ source: 'wikipedia', text: '', entryId: 'anilist:1', title: '空の宿' })).toBe('Wikipedia「空の宿」から（CC BY-SA 4.0）');
  });
});

describe('bookSeries', () => {
  const vol = (id: string, label: string | null, startDate: string, startPrecision: 'day' | 'month', extra = {}) =>
    book(id, { title: `空の宿 ${id}`, startDate, startPrecision, extra: { kindHint: 'manga', series: '空の宿', line: 'そらコミックス', publisher: '空出版', volumeLabel: label, ...extra } });

  it('シリーズごとに、新しい巻から並べる（叢書名の抜けた巻も同じ棚、文庫は別の棚）', () => {
    const out = bookSeries(
      [
        vol('16', '16巻', '2026-07-01', 'month', { line: '' }),
        vol('17', '17巻', '2026-12-01', 'month'),
        vol('18', '18巻', '2027-02-25', 'day', { series: '空の宿！' }),
        vol('n1', '1巻', '2026-01-10', 'day', { kindHint: 'novel', line: 'そら文庫' }),
        vol('n2', '1巻', '2026-01-20', 'day', { kindHint: 'novel', line: '別の文庫' }),
      ],
      TODAY,
    );
    expect(out.map((s) => [s.manga, s.line, s.volumes.map((v) => `${v.name} ${v.date}${v.coming ? ' 予定' : ''}`)])).toEqual([
      [true, 'そらコミックス', ['18巻 2027/2/25(木) 予定', '17巻 2026年12月 予定', '16巻 2026年7月']],
      [false, '別の文庫', ['1巻 1/20(火)']],
      [false, 'そら文庫', ['1巻 1/10(土)']],
    ]);
    expect(out[0].latest.externalId).toBe('18');
    const linked = bookSeries([vol('a', '1巻', '2026-01-10', 'day'), book('b', { title: '空の宿 2', url: 'https://ndl.example/2', extra: { volumeLabel: '2巻' } })], TODAY);
    expect(linked.flatMap((s) => s.volumes.map((v) => v.url))).toContain('https://ndl.example/2');
  });

  it('同じ巻の行は1つにし、日まで分かる方を残す。巻の無い本は題名', () => {
    const [series] = bookSeries([vol('a', '23巻', '2026-12-01', 'month'), vol('b', '23巻', '2026-12-14', 'day'), vol('c', null, '2025-01-01', 'month')], TODAY);
    expect(series.volumes.map((v) => [v.id, v.name])).toEqual([['ndl:b', '23巻'], ['ndl:c', '空の宿 c']]);
    expect(series.entries).toHaveLength(3);
  });
});
