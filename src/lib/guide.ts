// 画面ごとの短い説明。はじめて開いた時に出し、いつでも飛ばせる。ヘッダーの「?」でまた開ける。純関数で vitest 固定。

import type { Features } from './features';
import type { RouteMatch } from './router.svelte';

export type GuideId = 'home' | 'search' | 'library' | 'work' | 'catalog' | 'entry' | 'season' | 'calendar' | 'settings';

export interface GuidePoint {
  /** 画面に出ている言葉。 */
  term: string;
  text: string;
  /** collector にこの機能がある時だけ出す。 */
  feature?: keyof Features;
}

export interface Guide {
  id: GuideId;
  lead: string;
  points: readonly GuidePoint[];
}

const GUIDES: Record<GuideId, Omit<Guide, 'id'>> = {
  home: {
    lead: '追いかけている作品の、これからの予定がまとまる画面です。',
    points: [
      { term: 'やること', text: '「絶対見る」にした作品の録画予約など、いま済ませたいことが出ます。', feature: 'anilist' },
      { term: '今日・直近', text: '今日から7日以内の、放送・配信・発売の予定です。' },
      { term: '新着', text: '新しく見つかった予定です。押すと作品が開きます。' },
      { term: '気になる', text: '「気になる」を付けた作品が、新しく付けた順に並びます。' },
    ],
  },
  search: {
    lead: '題名で探して、LIBRARY に足す画面です。',
    points: [
      { term: 'URL・ISBN', text: '小説家になろうやカクヨムの URL、本の ISBN（978 で始まる番号）を入れると、その作品を直接探せます。' },
      { term: '見つからない時', text: 'LIBRARY の「新規作品」から、題名を入れて自分で作れます。' },
    ],
  },
  library: {
    lead: '印を付けた作品と、自分で足した作品が並ぶ棚です。',
    points: [
      { term: '状態', text: '「気になる」だけ、「見ている・読んでいる」だけ、のように絞れます。数字は件数です。' },
      { term: '並び', text: '次の予定が近い順や、追加した順に変えられます。' },
      { term: '右上の切り替え', text: '表紙の棚と、進み具合も見える一覧を選べます。' },
    ],
  },
  work: {
    lead: '1つの作品の、小説・漫画・アニメをまとめて見る画面です。',
    points: [
      { term: '印', text: '「見ている」「読んでいる」「気になる」を変えられます。もう一度押すと外れて、LIBRARY からも消えます。' },
      { term: 'タブ', text: '小説・漫画・アニメごとに、進み具合と予定を分けてあります。' },
      { term: '予定', text: '自動で入らない予定は、自分で足せます。' },
    ],
  },
  catalog: {
    lead: '作品を探して、印を付ける画面です。',
    points: [
      { term: '作品を押す', text: '「気になる」「見ている」「読んでいる」を付けられます。付けた作品は LIBRARY に入ります。' },
      { term: '絞り込み', text: '媒体やジャンル、年などで絞れます。' },
      { term: '来期のアニメ', text: '次の期に始まるアニメと、これから公開の映画を見られます。', feature: 'anilist' },
    ],
  },
  entry: {
    lead: '作品の紹介と、出ている本やアニメの一覧です。',
    points: [
      { term: '印', text: '小説・漫画・アニメごとに付けられます。付けると LIBRARY に入り、放送や発売の予定を自動で集めます。' },
    ],
  },
  season: {
    lead: 'これから始まるアニメと、公開予定の映画の一覧です。',
    points: [
      { term: '気になる・見ている', text: '付けると LIBRARY に入り、放送の予定がカレンダーに出ます。' },
      { term: '絶対見る', text: '見逃したくない作品に付けます。録画予約や前売り券の時期を、ホームとベルで知らせます。' },
      { term: '第1話', text: '見る地域の放送局と、テレビで押す番号です。放送の約3週間前から出ます。地域は SETTINGS で変えられます。', feature: 'syoboi' },
      { term: '〜だけ', text: '「絶対見る」や「気になる」を付けた作品だけに絞れます。' },
    ],
  },
  calendar: {
    lead: '放送・配信・発売の予定を、日付で見る画面です。',
    points: [
      { term: 'カタログ', text: 'オンにすると、LIBRARY に入れていない作品の予定も出ます。' },
      { term: '配信', text: 'ネットの一挙配信です。押すと番組のページが開きます。有料のものは、SETTINGS でオンにすると出ます。' },
      { term: '書き出す', text: 'これからの予定を、スマホや PC のカレンダーに入れられるファイルにします。' },
    ],
  },
  settings: {
    lead: '予定の集め方・通知・見た目を変える画面です。',
    points: [
      { term: 'データ', text: '作品と印は、このブラウザの中だけにあります。「JSONエクスポート」で、ときどき控えを取ってください。' },
      { term: '同期', text: '予定を自動で集めるタイミングと、集める先のサイトを選べます。' },
      { term: '放送', text: '見る地域を選ぶと、その地域の放送局と番号が出ます。', feature: 'syoboi' },
      { term: '表示', text: '明るさ、はじめに開く画面、週の始まりなどを変えられます。' },
    ],
  },
};

export const GUIDE_IDS = Object.keys(GUIDES) as GuideId[];

export function guideId(route: Pick<RouteMatch, 'name' | 'params'>): GuideId {
  return route.name === 'catalog' && route.params.id ? 'entry' : route.name;
}

export function guideFor(route: Pick<RouteMatch, 'name' | 'params'>, features: Features): Guide {
  const id = guideId(route);
  const { lead, points } = GUIDES[id];
  return { id, lead, points: points.filter((p) => !p.feature || features[p.feature]) };
}
