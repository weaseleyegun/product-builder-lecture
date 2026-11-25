import json
from pathlib import Path

import pytest

from alias_pipeline.text import contains_norm, has_hangul, has_kana_or_han, norm

VECTORS = json.loads((Path(__file__).parent / "norm_vectors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("raw,expected", VECTORS)
def test_norm_matches_shared_vectors(raw, expected):
    assert norm(raw) == expected


def test_has_hangul():
    assert has_hangul("안녕 디지몬") and not has_hangul("Butter-Fly")


def test_has_kana_or_han():
    assert has_kana_or_han("時代を越える想い") and not has_kana_or_han("Für Elise")


def test_contains_norm():
    assert contains_norm("Butter-Fly (안녕 디지몬) OP", "안녕디지몬")
