// ジャンルとタグの日本語。AniList は英語で返すので、ここに訳のある語だけを出す（筋をばらす語・人を分ける語は訳を持たせない）。

const LABELS: Record<string, string> = {
  // AniList のジャンル
  Action: 'アクション', Adventure: '冒険', Comedy: 'コメディ', Drama: 'ドラマ', Ecchi: 'お色気', Fantasy: 'ファンタジー',
  Horror: 'ホラー', 'Mahou Shoujo': '魔法少女', Mecha: 'ロボット', Music: '音楽', Mystery: 'ミステリー', Psychological: '心理',
  Romance: '恋愛', 'Sci-Fi': 'SF', 'Slice of Life': '日常', Sports: 'スポーツ', Supernatural: '超常', Thriller: 'サスペンス',
  // 舞台・世界
  School: '学園', College: '大学', Isekai: '異世界', 'Reverse Isekai': '逆異世界', 'Urban Fantasy': '現代ファンタジー', Historical: '歴史',
  Medieval: '中世', 'Ancient China': '古代中国', Space: '宇宙', 'Space Opera': 'スペースオペラ', Rural: '田舎', Coastal: '海辺',
  'Post-Apocalyptic': '終末後の世界', Dystopian: 'ディストピア', Cyberpunk: 'サイバーパンク', Steampunk: 'スチームパンク',
  'Virtual World': '仮想世界', Dungeon: 'ダンジョン', Office: '会社', Restaurant: '飲食店', Konbini: 'コンビニ', Inn: '宿',
  // 話の型
  Iyashikei: '癒やし', 'Coming of Age': '成長', 'Family Life': '家族', 'Found Family': '疑似家族', Parenthood: '子育て', Marriage: '結婚',
  Cohabitation: '同居', 'Love Triangle': '三角関係', Reincarnation: '転生', Revenge: '復讐', Survival: 'サバイバル', 'Death Game': 'デスゲーム',
  'Battle Royale': 'バトルロワイヤル', 'Kingdom Management': '国づくり', Politics: '政治', War: '戦争', Military: '軍隊', Philosophy: '哲学',
  'Surreal Comedy': 'シュール', Slapstick: 'ドタバタ', Parody: 'パロディ', Episodic: '一話完結', 'Ensemble Cast': '群像劇', Anthology: '短編集',
  'Cute Girls Doing Cute Things': '女の子の日常', 'Cute Boys Doing Cute Things': '男の子の日常', "Boys' Love": 'BL', Yuri: '百合',
  'Fairy Tale': 'おとぎ話', Mythology: '神話', 'Classic Literature': '古典', Educational: '学び', Kids: '子ども向け', '4-koma': '4コマ',
  // 出てくるもの
  Magic: '魔法', Witch: '魔女', Elf: 'エルフ', Dragons: 'ドラゴン', Demons: '悪魔', Vampire: '吸血鬼', Werewolf: '人狼', Zombie: 'ゾンビ',
  Ghost: '幽霊', Youkai: '妖怪', Gods: '神', Angels: '天使', Fairy: '妖精', Mermaid: '人魚', Kemonomimi: '獣耳', 'Monster Girl': 'モンスター娘',
  Animals: '動物', Dinosaurs: '恐竜', Kaiju: '怪獣', Aliens: '宇宙人', Robots: 'ロボット', 'Real Robot': 'ロボット', 'Super Robot': 'ロボット',
  Cyborg: 'サイボーグ', 'Artificial Intelligence': 'AI', Henshin: '変身', Superhero: 'ヒーロー', Tokusatsu: '特撮', 'Super Power': '特殊能力',
  Samurai: '侍', Ninja: '忍者', Pirates: '海賊', Yakuza: 'ヤクザ', Mafia: 'マフィア', Gangs: 'ギャング', Delinquents: '不良', Assassins: '暗殺者',
  Espionage: 'スパイ', Detective: '探偵', Police: '警察', Crime: '犯罪', Exorcism: '祓い', Alchemy: '錬金術', 'Creature Taming': '魔物使い',
  Villainess: '悪役令嬢', 'Ojou-sama': 'お嬢様', Maids: 'メイド', Butler: '執事', Gyaru: 'ギャル', 'Office Lady': '会社員', Teacher: '教師',
  'Shrine Maiden': '巫女', 'Royal Affairs': '王宮', Chuunibyou: '中二病', Hikikomori: 'ひきこもり', 'Otaku Culture': 'オタク',
  // 仕事・部活・趣味
  Work: '仕事', 'School Club': '部活', Food: '食', Travel: '旅', Idol: 'アイドル', Band: 'バンド', 'Rock Music': 'ロック',
  'Classical Music': 'クラシック音楽', 'Jazz Music': 'ジャズ', 'Musical Theater': 'ミュージカル', 'Vocal Synth': 'ボーカロイド', VTuber: 'VTuber',
  Acting: '演技', Filmmaking: '映画づくり', Dancing: 'ダンス', Ballet: 'バレエ', Rakugo: '落語', Manzai: '漫才', Drawing: '絵', Writing: '執筆',
  Calligraphy: '書道', Photography: '写真', Fashion: 'ファッション', Makeup: 'メイク', Cosplay: 'コスプレ', 'Video Games': 'ゲーム', 'E-Sports': 'eスポーツ',
  'Card Battle': 'カードバトル', 'Board Game': 'ボードゲーム', Shogi: '将棋', Go: '囲碁', Mahjong: '麻雀', Karuta: 'かるた', Gambling: 'ギャンブル',
  Swordplay: '剣', Guns: '銃', Archery: '弓', 'Martial Arts': '格闘', Boxing: 'ボクシング', Wrestling: 'プロレス', Judo: '柔道', Sumo: '相撲',
  Baseball: '野球', Football: 'サッカー', 'American Football': 'アメフト', Rugby: 'ラグビー', Basketball: 'バスケ', Volleyball: 'バレーボール',
  Tennis: 'テニス', 'Table Tennis': '卓球', Badminton: 'バドミントン', Golf: 'ゴルフ', Athletics: '陸上', Swimming: '水泳', Surfing: 'サーフィン',
  'Scuba Diving': 'ダイビング', Cycling: '自転車', 'Ice Sports': '氷上の競技', Skateboarding: 'スケートボード', Fitness: '筋トレ',
  'Outdoor Activities': 'アウトドア', Camping: 'キャンプ', Mountaineering: '登山', Fishing: '釣り', Agriculture: '農業', Horticulture: '園芸',
  Astronomy: '天文', Medicine: '医療', Veterinarian: '獣医', Firefighters: '消防', Economics: '経済', 'Software Development': 'プログラミング',
  Trains: '鉄道', Cars: '車', Motorcycles: 'バイク', Mopeds: '原付', Aviation: '飛行機', Ships: '船', Tanks: '戦車', Bar: '酒場',
  // 投稿サイトの英字のジャンル・タグ（カクヨムの「SF」はジャンルの名前）
  SF: 'SF', VRMMO: 'VRMMO',
};

const JAPANESE = /[ぁ-んァ-ヶ一-龠]/;
/** 投稿サイトの注意書き（どんな話かではない）。 */
const NOTICES = new Set(['R15', '残酷な描写あり', '残酷描写有り', '暴力描写有り', '性描写有り', 'ノンジャンル']);

/**
 * 画面に出すジャンル・タグ（ジャンルが先、重なりなし）。英語は訳のある語だけ、日本語はそのまま
 * （なろうの「ハイファンタジー〔ファンタジー〕」は括弧を外す）。
 */
export function genreLabels(genres: readonly string[], tags: readonly string[] = [], limit = 8): string[] {
  const out = new Set<string>();
  for (const word of [...genres, ...tags]) {
    const label = LABELS[word] ?? (JAPANESE.test(word) ? word.replace(/〔.*$/, '') : undefined);
    if (label && !NOTICES.has(label)) out.add(label);
    if (out.size === limit) break;
  }
  return [...out];
}
