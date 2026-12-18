"""주제 일정 미리보기(글만): 렌더·업로드·상태 쓰기 없이 날마다 A1/A2 주제·형식·정답을 보여 준다."""
import json
from datetime import date

from alias_pipeline.promo import preview
from alias_pipeline.promo.topics import topic_of


def pic(qid, quiz, title):
    return {"question_id": qid, "quiz_id": quiz, "quiz_title": title, "kind": "photo", "answer": f"답{qid}",
            "question_text": "이건?", "explanation": "이미지: X, CC BY", "video_id": f"https://x/{qid}.jpg",
            "options": None, "play_count": 1}


def pool():
    out = [pic(f"c{i}", f"qc{i % 3}", "남자 아이돌 얼굴 블러 퀴즈") for i in range(12)]
    out += [pic(f"f{i}", "qf", "한국 음식 사진 줌 인 퀴즈") for i in range(6)]
    out += [pic(f"p{i}", "qp", "한국 명소 모자이크 퀴즈") for i in range(6)]
    return out


def test_preview_lists_each_day_and_never_repeats_questions(tmp_path):
    lines, used = preview.preview_days(pool(), date(2026, 12, 18), 3, [], set())
    text = "\n".join(lines)
    assert "2026-12-18" in text and "2026-12-20" in text
    assert "A1 연예인 사진" in text
    assert "A2 음식" in text                      # 12-19 A2 = 음식 칸
    assert len(used) == len(set(used))           # 날을 이어 가며 쓴 문제는 다시 쓰지 않는다
    for qid in used:
        q = next(x for x in pool() if x["question_id"] == qid)
        assert topic_of(q)


def test_cli_reads_pool_file_and_writes_nothing_else(tmp_path, capsys):
    p = tmp_path / "pool-out.json"
    p.write_text(json.dumps({"questions": pool()}, ensure_ascii=False), encoding="utf-8")
    before = sorted(x.name for x in tmp_path.iterdir())
    assert preview.main(["--pool", str(p), "--start", "2026-12-18", "--days", "2"]) == 0
    out = capsys.readouterr().out
    assert "2026-12-18" in out and "2026-12-19" in out
    assert sorted(x.name for x in tmp_path.iterdir()) == before
