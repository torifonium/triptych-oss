import { describe, expect, it } from 'vitest'
import {
  broadcastLine,
  dayHeading,
  groupByStart,
  manualDate,
  seasonFor,
  seasonLabel,
  seasonEditions,
  sourceMaterialLabel,
  splitVideos,
} from './season'
import type { SeasonItem } from './types'

const item = (over: Partial<SeasonItem>): SeasonItem => ({
  entryId: 'a', clusterId: null, title: 't', cover: null, format: 'TV', startDate: null, startPrecision: null,
  broadcast: null, studios: [], sourceMaterial: null, popularity: 0, officialSite: null, streaming: [], videos: [], site: null,
  ...over,
})

describe('seasonFor', () => {
  it('12月は翌年の冬が来期、春が再来期', () => {
    expect(seasonFor('2026-12-07', 'next')).toEqual({ year: 2027, season: 'WINTER' })
    expect(seasonFor('2026-12-07', 'after')).toEqual({ year: 2027, season: 'SPRING' })
  })
  it('年内の繰り上がり', () => {
    expect(seasonFor('2026-05-01', 'next')).toEqual({ year: 2026, season: 'SUMMER' })
    expect(seasonFor('2026-08-01', 'after')).toEqual({ year: 2027, season: 'WINTER' })
  })
  it('ラベル', () => expect(seasonLabel({ year: 2027, season: 'WINTER' })).toBe('2027年 冬'))
})

describe('groupByStart', () => {
  it('日ごと・古い順・同日は人気順、未定は最後', () => {
    const groups = groupByStart([
      item({ entryId: 'u', popularity: 99 }),
      item({ entryId: 'b', startDate: '2027-01-10', startPrecision: 'day', popularity: 1 }),
      item({ entryId: 'a', startDate: '2027-01-09', startPrecision: 'day', popularity: 1 }),
      item({ entryId: 'c', broadcast: { date: '2027-01-10', time: '23:30' }, popularity: 5 }),
      item({ entryId: 'm', startDate: '2027-01', startPrecision: 'month' }),
    ])
    expect(groups.map((g) => g.heading)).toEqual(['1/9（土）', '1/10（日）', '時期未定'])
    expect(groups[1].items.map((i) => i.entryId)).toEqual(['c', 'b'])
    expect(groups[2].items.map((i) => i.entryId)).toEqual(['u', 'm'])
  })
})

describe('表示の文字', () => {
  it('見出し・放送の行', () => {
    expect(dayHeading('2027-01-09')).toBe('1/9（土）')
    expect(dayHeading('2027-01')).toBeNull()
    expect(broadcastLine(item({ broadcast: { date: '2027-01-10', time: '23:30' } }))).toBe('1/10（日） 23:30〜')
    expect(broadcastLine(item({}))).toBe('')
  })
  it('原作の媒体', () => {
    expect(sourceMaterialLabel('WEB_NOVEL')).toBe('Web 小説')
    expect(sourceMaterialLabel('VIDEO_GAME')).toBe('ゲーム')
    expect(sourceMaterialLabel('DOUJINSHI')).toBe('その他')
    expect(sourceMaterialLabel(null)).toBeNull()
  })
  it('手で集めた日は JST', () => expect(manualDate('2026-12-06T16:00:00+00:00')).toBe('12/7'))
  it('映像を現在と前の期に分ける', () => {
    const v = (id: string, current: boolean) => ({ id, title: null, kind: 'PV', origin: 'auto' as const, current })
    expect(splitVideos([v('a', true), v('b', false)])).toEqual({ current: [v('a', true)], earlier: [v('b', false)] })
  })
})

describe('seasonEditions', () => {
  const ed = (mediaType: string, refs: [string, string][], status = 'plan') => ({
    mediaType, status, sourceRefs: refs.map(([source, externalId]) => ({ source, externalId })),
  }) as never;
  it('来期のカードの印は、その期の行の Edition だけで決める（第1期や原作の印を混ぜない）', () => {
    const first = ed('anime', [['anilist', '100']], 'done');
    const second = ed('anime', [['anilist', '200']], 'active');
    const novel = ed('light-novel', [['anilist', '200']], 'plan');
    expect(seasonEditions('anilist:200', [first, second, novel])).toEqual([second]);
    expect(seasonEditions('anilist:300', [first, second, novel])).toEqual([]);
  });
});
