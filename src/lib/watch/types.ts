// Watch API shapes (`/api/watch`). Mirrors backend/watch/dto.py.

import type { SpecialProgramme, StationAiring } from '../catalog/types';

export interface WatchDate {
  date: string; // YYYY-MM-DD（放送日の書き方。24:30 などの時刻は time）
  time: string | null;
}

export interface WatchReminder {
  /** ticket（前売り券）と seat（座席の予約開始）は映画だけ */
  kind: 'reserve' | 'clear' | 'ticket' | 'seat';
  state: 'upcoming' | 'due' | 'done';
  from: string; // YYYY-MM-DD
  fromTime?: string | null;
  until?: WatchDate | null;
  ticketId?: string | null;
  /** 座席の予約開始の映画館。null は登録なし（ふつうの決まりで出す） */
  theater?: string | null;
  /** 特典の無い前売り券。一覧とカレンダーにだけ出し、やることにしない */
  quiet?: boolean;
}

/** 映画の公式サイトから読んだ前売り券（1種類＝1件）。 */
export interface FilmTicket {
  id: string;
  name: string;
  price: number | null;
  /** null は「サイトに発売日が書かれていない」 */
  saleFrom: string | null;
  saleFromTime: string | null;
  saleUntil: string | null;
  saleUntilTime: string | null;
  hasBonus: boolean;
  /** hasBonus で null は「特典はあるが中身を読めなかった」 */
  bonus: string | null;
  limited: boolean;
  page: string | null;
}

export type TicketMark = 'bought' | 'skipped';

export interface WatchTicket extends FilmTicket {
  mark: TicketMark | null;
}

/** 見ている作品の、これから公開される映画。 */
export interface RelatedFilm {
  entryId: string;
  clusterId: string | null;
  title: string;
  cover: string | null;
  releaseDate: string | null;
  releasePrecision: string | null;
  tickets: FilmTicket[];
}

export interface WatchItem {
  entryId: string;
  clusterId: string | null;
  title: string;
  cover: string | null;
  /** 番組表に載ってからは、見る地域で最初に放送する局の日時 */
  firstBroadcast: WatchDate | null;
  stations: StationAiring[];
  specials: SpecialProgramme[];
  reserveFrom: string | null;
  finalEpisode: { date: string; episode: number | null; estimated: boolean } | null;
  episodes: number | null;
  film: boolean;
  /** 映画の公開日（映画は予約・話数の知らせを持たない） */
  releaseDate: string | null;
  /** 収集した時点の次の放送（古いと過去の日付のまま） */
  nextEpisode: (WatchDate & { episode: number }) | null;
  reservedAt: string | null;
  clearedAt: string | null;
  tickets: WatchTicket[];
  reminders: WatchReminder[];
}

/** 映画館と、その日の座席の予約が始まる時（上映日の daysBefore 日前の opensAt）。 */
export interface Theater {
  name: string;
  daysBefore: number;
  opensAt: string; // HH:MM
}

/** 週 1 回までの割引を使った 1 回（`discount` は discounts.ts の id）。 */
export interface DiscountUse {
  discount: string;
  boughtOn: string; // YYYY-MM-DD（JST）
  tickets: number;
}

export interface WatchSettings {
  macNotify: boolean;
  /** よく行く映画館（座席の予約開始を、その決まりで知らせる）。 */
  theaters: Theater[];
  /** 持っている割引（discounts.ts の id）。 */
  discounts: string[];
  /** 週 1 回までの割引を使った日（古い順）。 */
  discountUses: DiscountUse[];
  /** この collector で Mac の通知が使えるか */
  notifier: boolean;
}

export interface WatchPage {
  items: WatchItem[];
  settings: WatchSettings;
}

export interface TestNotificationResult {
  ok: boolean;
  detail: string | null;
}
