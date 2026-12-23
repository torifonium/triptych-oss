"""Reading the story out of an official page (`backend.catalog.intro_text`). The texts are made up."""

from backend.catalog.intro_text import description, introduction

STORY = ["見本の町に暮らす主人公は、ある日ふしぎな扉を見つける。", "扉の先に待つものとは――", "見本の冒険が、いま始まる！" * 6]


def page(*parts: str) -> str:
    return "<nav><a>STORY</a><a>NEWS</a><a>CHARACTER</a></nav>" + "".join(f"<div>{p}</div>" for p in parts)


def test_the_passage_under_the_heading_up_to_the_next_part():
    html = page("STORY / ストーリー", *STORY, "もっと見る", "CHARACTER登場人物", "主人公は見本の町に暮らすふつうの人です。" * 9)
    assert introduction(html) == "\n".join(STORY)


def test_news_is_passed_over_and_an_introduction_runs_on_into_the_story():
    catch = "見本の扉がひらく。だれも見たことのない冒険が、ここから始まる。さあ、旅に出よう。"
    html = page(
        "ABOUT", "見本のブルーレイが2027年3月に発売決定！くわしくはこちらのページをごらんください。", "NEWS",
        "INTRODUCTION", catch, "あらすじ", *STORY, "©見本製作委員会",
    )
    assert introduction(html) == "\n".join([catch, *STORY])


def test_a_page_without_a_story_heading_has_none():
    assert introduction(page("NEWS", "見本のページを公開しました。くわしくはこちらをごらんください。" * 5)) == ""


def test_a_short_passage_with_news_in_it_is_news():
    assert introduction(page("STORY", "TVアニメ『見本の扉』PV第1弾｜ふしぎな冒険のはじまり", "ティザービジュアルとティザーPVを公開！くわしくはこちら")) == ""


def test_the_pages_own_description_counts_only_when_it_tells_something():
    meta = '<meta property="og:description" content="{}">'
    told = "15センチの相棒と紡ぐ、きずなの物語をえがいたふしぎな冒険譚です。"
    assert description(meta.format("TVアニメ「見本」2027年1月放送決定！" + told)).endswith(told)
    assert description(meta.format("TVアニメ「見本」公式サイト。2027年1月8日より放送開始！")) == ""
