"""Korean-script searches rewritten in English (issue #4, item 6). No models or database."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from korean import KoreanSearch, romanize_name, sound_key

DRAMAS = [
    {"Title": "Crash Landing on You", "Also Known As": "Love's Crash Landing, Sarangui Bulsichak", "watchers": 9},
    {"Title": "Guardian: The Lonely and Great God", "Also Known As": "Sseulsseulhago Chalranhashin: Dokkaebi", "watchers": 8},
    {"Title": "Squid Game", "Also Known As": "Ojingeo Geim, 오징어게임, イカゲーム", "watchers": 7},
    {"Title": "Reply 1988", "Also Known As": "Eungdabhara 1988", "watchers": 6},
    {"Title": "Reply 1997", "Also Known As": "Eungdabhara 1997", "watchers": 5},
    {"Title": "The Glory", "Also Known As": "", "watchers": 4},
]
CREDITS = {
    "Park Bo Young": 9, "Kim Soo Hyun": 9, "Kim Seo Hyun": 2, "Lee Dong Wook": 9, "Han So Hee": 5,
    "Im Ji Yeon": 5, "Shin Min Ah": 5, "Rain": 9, "IU": 9, "Yoo Da In": 1,
}


@pytest.fixture(scope="module")
def search():
    return KoreanSearch(DRAMAS, CREDITS, {"Shin Won Ho": 6}, lambda d: d["watchers"])


@pytest.mark.parametrize(
    "query, english",
    [
        ("사랑의 불시착", "Crash Landing on You"),
        ("사랑의불시착", "Crash Landing on You"),
        ("도깨비", "Guardian: The Lonely and Great God"),
        ("오징어 게임", "Squid Game"),
        ("イカゲーム", "Squid Game"),
        ("응답하라 1988", "Reply 1988"),
        ("응답하라 1997", "Reply 1997"),
        ("응답하라 2002", None),  # the number has to match
        ("더 글로리", "The Glory"),
        ("박보영", "Park Bo Young"),
        ("박보영 드라마", "Park Bo Young"),
        ("김수현", "Kim Soo Hyun"),
        ("김서현", "Kim Seo Hyun"),
        ("이동욱", "Lee Dong Wook"),
        ("한소희", "Han So Hee"),
        ("임지연", "Im Ji Yeon"),
        ("신민아", "Shin Min Ah"),
        ("유아인", None),  # not in this catalog; "Yoo Da In" is someone else
        ("아이유", "IU"),
        ("비", "Rain"),
        ("신원호 감독", "Shin Won Ho director"),
        ("도깨비 같은 드라마", "like Guardian: The Lonely and Great God"),
        ("도깨비 같은 사극", "like Guardian: The Lonely and Great God but sageuk"),
        ("2024년 로맨스 드라마 추천", "2024 romance drama"),
        ("tvN 로맨스", "tvN romance"),
        ("로맨스 없는 스릴러", "thriller without romance"),
        ("슬프지 않은 로맨스", "romance not sad"),
        ("Goblin", None),
        ("오늘 날씨", None),
    ],
)
def test_translate(search, query, english):
    assert search.translate(query) == english


def test_romanizations_share_a_key():
    assert sound_key("Sarangui Bulsichag") == sound_key("Sarangui Boolshichak")
    assert romanize_name("김수현") == "kimsoohyun"
    assert romanize_name("박보영") == "parkboyoung"
