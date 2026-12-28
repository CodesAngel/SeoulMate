"""Writers, origins, end dates, leads' jobs and shared names (issue #4, items 9, 13, 17 and 18). No models or database."""

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "scripts")]

from catalog_facts import attach_screenwriters, described_with_job, drama_origins, has_ended
from find_namesakes import find_namesakes


def test_writers_come_from_the_dataset(tmp_path):
    data = tmp_path / "dataset.csv"
    data.write_text(
        "title,image,screenwriters\nMy Mister,https://i.mydramalist.com/abc.jpg?v=1,Park Hae Young\n"
        "Unknown,https://i.mydramalist.com/xyz.jpg,\n",
        encoding="utf-8",
    )
    dramas = [{"image_id": "abc"}, {"image_id": "xyz"}, {"image_id": "new"}]
    assert attach_screenwriters(dramas, [tmp_path / "missing.csv", data]) == 1
    assert [d["screenwriters"] for d in dramas] == ["Park Hae Young", "", ""]
    assert attach_screenwriters([{}], [tmp_path / "missing.csv"]) == 0


@pytest.mark.parametrize(
    "drama, origins",
    [
        ({"keywords": "Revenge, Adapted from a Webtoon"}, {"webtoon"}),
        ({"Description": '~~ Adapted from the webtoon "True Beauty" (여신강림) by Yaongyi.'}, {"webtoon"}),
        ({"Description": 'Adapted from the web novel "Judge Lee Han Yeong"'}, {"web novel"}),
        ({"Description": "A webtoon writer moves to Seoul."}, set()),
        ({}, set()),
    ],
)
def test_origins(drama, origins):
    assert drama_origins(drama) == origins


@pytest.mark.parametrize(
    "aired, ended",
    [
        ("Nov 1, 2026 - Dec 20, 2026", True),
        ("Dec 5, 2026 - Jan 10, 2027", False),
        ("Dec 5, 2026 - ?", False),
        ("Mar 3, 2020", True),
        ("Jan, 2019 - 2019", True),
        ("", False),
    ],
)
def test_has_ended(aired, ended):
    assert has_ended({"Release Years": aired}, today=date(2026, 12, 28)) is ended


@pytest.mark.parametrize(
    "text, role, found",
    [
        ("The story of a fiery female judge who fights for her brother.", "female", True),
        ("Park Cha Oh Reum is a newly appointed judge. Compared to her, he is cold.", "female", True),
        ("Lee is an elite judge. He is kind.", "female", False),
        ("Lee is an elite judge. He is kind.", "male", True),
        ("She is the daughter of a judge and hates her father.", "female", False),
        ("Ha Jae Yi is suspended for assaulting a judge and pays her father's debts.", "female", False),
    ],
)
def test_job_told_in_the_description(text, role, found):
    assert described_with_job(text, "judge", role) is found


def test_namesakes():
    found = find_namesakes(
        [
            ("Queen of Tears", 100, {"424": "Kim Soo Hyun"}),
            ("A-Teen", 5, {"19696": "Kim Soo Hyun"}),
            ("King the Land", 100, {"71991": "Kim Jae Won"}),
            ("Romance", 60, {"335": "Kim Jae Won"}),
            ("My Mister", 90, {"1": "IU"}),
        ]
    )
    assert found == {"Kim Soo Hyun": {"left_out": ["A-Teen"]}, "Kim Jae Won": {"after": ["Romance"]}}
