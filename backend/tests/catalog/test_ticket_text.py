"""Reading advance tickets out of official pages: the wordings seen on real sites (2026-12), shortened."""

from __future__ import annotations

from datetime import date

import pytest

from backend.catalog import ticket_text as T

TODAY = date(2026, 12, 14)


def page(*lines: str) -> str:
    return "<html><head><title>x</title><script>前売券 1,000円</script></head><body>" + "".join(f"<p>{l}</p>" for l in lines) + "</body></html>"


def read(*lines: str) -> list[T.Ticket]:
    return T.merge(T.read_page(page(*lines), TODAY))


def test_labels_on_their_own_lines():
    [t] = read("ムビチケ第1弾", "発売開始", "11月6日(金)～", "価格", "各1,600円(税込)", "特典", "イラストステッカー（2種）", "販売場所", "映画館",
               "※特典は数量限定のため、なくなり次第ムビチケカードのみの販売になります。")
    assert (t.name, t.price, t.sale_from, t.sale_until, t.bonus, t.limited) == (
        "ムビチケ第1弾", 1600, "2026-11-06", None, "イラストステッカー（2種）", True)


def test_labels_with_their_value_on_the_line_and_an_end():
    plain, framed = read(
        "ムビチケ前売券", "価格：1,600円（税込）", "発売日：2026年10月30日(金)より",
        "フレーム入り複製原画（ムビチケ）", "『作品』の前売券（ムビチケ）と、描き下ろしの複製原画がセットになった商品が登場。",
        "価格：7,650円（税込み）", "発売期間：10月25日(日)19時～11月29日(日)23:59", "ムビチケ：紙",
    )
    assert (plain.price, plain.sale_from, plain.has_bonus) == (1600, "2026-10-30", False)
    assert (framed.price, framed.sale_from, framed.sale_from_time, framed.sale_until, framed.sale_until_time, framed.bonus) == (
        7650, "2026-10-25", "19:00", "2026-11-29", "23:59", "フレーム入り複製原画")


def test_a_present_told_in_a_sentence_and_tickets_said_to_have_none():
    theater, card = read(
        "2026.12.7", "プレゼント付き前売券発売決定！", "プレゼント付きの前売券が12月11日(金)より全国の映画館（※一部劇場を除く）にて販売開始！",
        "劇場前売券を購入すると、全国合計10万名様に「ぷっくりシール」を1枚プレゼント！", "★発売日：12月11日（金）",
        "★料金：一般券1,500円、ジュニア券900円（全て税込）", "※プレゼントは劇場により数に限りがあります。",
        "【ムビチケ情報】", "※前売特典はございません。", "●ムビチケ前売券（カード）", "税込価格：一般 1,500円＋送料",
        "販売期間：2026年12月11日（金）10:00～2027年3月4日（木）23:59",
    )
    assert (theater.name, theater.price, theater.sale_from, theater.bonus, theater.limited) == (
        "プレゼント付きの前売券", 1500, "2026-12-11", "ぷっくりシール", True)
    assert (card.sale_from_time, card.sale_until, card.has_bonus) == ("10:00", "2027-03-04", False)


def test_items_under_one_sale_take_its_date():
    towel, stand = read(
        "セブンネット限定グッズ付きムビチケ前売券", "予約受付開始", "2026年12月3日（木）14:00～", "※予約販売・数量限定となります",
        "バナータオル付きムビチケ前売券（全2種）", "グッズ付き前売券（一般）：4780.60円（税込）",
        "アクリルスタンド（デザインA）付きムビチケ前売券", "グッズ付き前売券（一般）：4780.60円（税込）",
    )
    assert (towel.bonus, towel.price, towel.sale_from, towel.sale_from_time, towel.limited) == ("バナータオル", 4780, "2026-12-03", "14:00", True)
    assert (stand.bonus, stand.sale_from) == ("アクリルスタンド（デザインA）", "2026-12-03")


def test_a_bonus_that_is_not_named_is_said_to_exist_only():
    [t] = read("2026.11.28", "特典付きムビチケカード12/4(金)より販売開始")
    assert (t.name, t.sale_from, t.has_bonus, t.bonus) == ("特典付きムビチケカード", "2026-12-04", True, None)


def test_the_ticket_page_and_the_news_make_one_row():
    tickets = T.read_page(page("特製クリアファイル付きムビチケカード：第1弾ver.", "※数量限定になります。", "価格", "1,600円（税込）"), TODAY)
    tickets += T.read_page(page("特典付きムビチケカード12/4(金)より販売開始"), TODAY)
    tickets += T.read_page(page("【ムビチケカード】", "発売日：12月4日(金)", "価格：1,600円（税込）", "特典：特製クリアファイル（A4サイズ）"), TODAY)
    [t] = T.merge(tickets)
    assert (t.price, t.sale_from, t.bonus, t.limited) == (1600, "2026-12-04", "特製クリアファイル（A4サイズ）", True)


def test_the_weekday_settles_an_unwritten_year():
    [t] = read("ムビチケカード型前売券", "3月7日（金）劇場OPEN時より発売予定", "一般券：1,500円(税込)")
    assert t.sale_from == "2025-03-07"  # a Friday in 2025, not in 2026 or 2027


def test_several_shops_make_one_span_and_an_open_end_stays_open():
    [t] = read("限定カード付きムビチケカード", "価格：一般3,140円（税込）", "予約期間：2026年11月13日(金)午前10:00～2027年1月21日(木)23:59まで",
               "販売期間：2027年1月22日(金)午前10:00～2027年2月10日(水)23:59まで")
    assert (t.sale_from, t.sale_from_time, t.sale_until) == ("2026-11-13", "10:00", "2027-02-10")
    [t] = read("ムビチケカード", "価格：1,600円", "販売期間：2026年3月29日（日）", "販売期間：2026年4月1日（水）～")
    assert (t.sale_from, t.sale_until) == ("2026-03-29", None)


@pytest.mark.parametrize("line", ["前売券", "※ムビチケ、各種招待券はご使用いただけません。", "サイン入りムビチケ…2名様", "Widgets by ムビチケ"])
def test_menus_notes_and_prizes_are_not_tickets(line):
    assert read(line, "公開劇場", "グッズ 1,000円") == []


def test_a_sold_out_heading_marks_the_same_ticket_told_in_the_news():
    tickets = T.read_page(page("ムビチケ前売券第1弾 ※販売終了", "発売日", "11月6日（金）", "発売価格", "1,900円(税込)"), TODAY)
    tickets += T.read_page(page("ムビチケ前売券第1弾", "発売日：2026年11月6日（金）18時", "【料金（税込）】一般：1,900円"), TODAY)
    [t] = T.merge(tickets)
    assert t.ended


def test_tickets_of_another_film_on_the_same_site_are_dropped():
    def mine(ticket, title="作品 第2作", opens=None, siblings=()):
        return T.of_film(ticket, title, opens, list(siblings), TODAY)

    first_opened = [("作品", date(2026, 11, 20))]
    assert mine(T.Ticket("第2作 ムビチケカード", 1900, "2026-11-20"), siblings=first_opened)
    assert not mine(T.Ticket("第1作 ムビチケカード", 1900, "2026-08-21"), siblings=first_opened)
    assert not mine(T.Ticket("第1作・第2作 セット券 ムビチケ", 3800, "2026-05-16"), siblings=first_opened)
    # no number in the name: sold before the earlier film opened = the earlier film's, undated on a fresh site too
    assert not mine(T.Ticket("ムビチケカード", 1600, "2026-08-07"), siblings=first_opened)
    assert not mine(T.Ticket("ムビチケカード", 1600), siblings=first_opened)
    assert mine(T.Ticket("ムビチケカード", 1600, "2026-12-01"), siblings=first_opened)
    assert mine(T.Ticket("ムビチケカード", 1600), siblings=[("作品 昔", date(2015, 8, 22))])
    # the text names the other film
    named = T.Ticket("ムビチケ前売券", 1900, "2026-10-15", excerpt="『作品 青の章』ムビチケ前売券")
    assert not mine(named, title="作品 第3作", siblings=[("作品 青の章", date(2026, 1, 30))])
    assert not mine(T.Ticket("ムビチケ", 1600, "2025-03-07"))  # more than a year ago


@pytest.mark.parametrize("label", ["特典", "購入特典", "特典情報"])
def test_a_bonus_shown_only_as_a_picture_is_said_to_exist(label):
    [t] = read("ムビチケカード", "価格：1,600円", "発売日：12月18日(金)", label, "販売場所：上映劇場")
    assert (t.has_bonus, t.bonus) == (True, None)


@pytest.mark.parametrize("label", ["前売り特典", "先着購入特典", "数量限定特典", "劇場限定特典", "ムビチケ特典", "前売券購入特典", "オリジナル特典"])
def test_the_many_names_of_the_bonus_label(label):
    [t] = read("ムビチケカード", "価格：1,600円", "発売日：12月18日(金)", f"{label}：特製クリアファイル")
    assert (t.name, t.bonus) == ("ムビチケカード", "特製クリアファイル")


def test_a_present_for_the_buyers_without_brackets():
    [t] = read("ムビチケカード", "価格：1,600円", "発売日：12月18日(金)", "ご購入の方に特製ポストカードをプレゼント")
    assert t.bonus == "特製ポストカード"


@pytest.mark.parametrize("line", ["2027年3月5日(金)公開！特典付きムビチケ発売中！", "3月5日(金)全国公開！特典付き前売券発売中！"])
def test_the_opening_day_is_not_the_sale_day(line):
    assert all(t.sale_from is None for t in read(line, "価格：1,600円"))


@pytest.mark.parametrize("line", ["入場者特典として描き下ろしミニ色紙を配布", "抽選で5名様に「サイン入りポスター」をプレゼント"])
def test_gifts_of_other_sections_are_not_the_tickets_bonus(line):
    [t] = read("ムビチケカード", "価格：1,600円", "発売日：12月18日(金)", line)
    assert not t.has_bonus


def test_an_exhibitions_ticket_is_not_the_films():
    assert read("『作品展』開催決定！", "グッズ付き前売券", "価格：3,500円", "発売日：12月18日(金)") == []


def test_a_bonus_named_only_in_the_announcement_is_kept():
    tickets = read("特製クリアファイル付きムビチケカード 12月18日(金)より発売決定！", "ムビチケカード", "価格：1,600円")
    assert ("特製クリアファイル", "2026-12-18") in [(t.bonus, t.sale_from) for t in tickets]


def test_a_later_film_of_the_series_does_not_claim_the_earlier_ones_tickets():
    ticket = T.Ticket("ムビチケカード", 1600, "2026-12-11")
    assert T.of_film(ticket, "作品 前編", date(2027, 1, 15), [("作品 後編", date(2027, 3, 12))], TODAY)
