"""A 영상 주제 일정 미리보기(글만). 렌더·업로드·네트워크·DB·상태 파일 쓰기 없음.

python -m alias_pipeline.promo.preview --pool <pool-out.json> [--start YYYY-MM-DD] [--days 6]

운영과 같은 pick_pack 으로 날마다 A1/A2 의 주제·형식·정답 3개·퀴즈 제목을 출력한다.
날을 이어 가며 쓴 문제는 메모리 안에서만 '쓴 것'으로 기록한다(60일 규칙). 의심 문제 목록은 보지 않는다.
"""
import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from .pick import load_deny, load_emoji_table, pick_pack
from .state import PromoState
from .topics import TOPIC_LABEL

CONTENT = Path(__file__).resolve().parents[3] / "content" / "promo"


def preview_days(questions: list[dict], start: date, days: int, table: list[dict],
                 deny: set[str]) -> tuple[list[str], list[str]]:
    """(출력 줄, 쓴 문제 id 순서대로)."""
    st = PromoState()
    lines: list[str] = []
    used_order: list[str] = []
    for i in range(days):
        d = start + timedelta(days=i)
        plan = pick_pack(questions, st, d, set(), deny, table, None)
        lines.append(f"== {d.isoformat()}")
        for k, it in enumerate(plan.a):
            lines.append(f"  A{k + 1} {TOPIC_LABEL.get(it.topic, it.topic)} · {it.format}")
            for q in it.questions:
                song = f" [{q['artist']} - {q['title']}]" if it.format == "year" and q.get("artist") else ""
                lines.append(f"     - {q.get('answer')}{song}  ({q.get('quiz_title')})")
        lines += [f"  알림: {n}" for n in plan.notes] + [f"  부족: {s}" for s in plan.short]
        day_used = [q["question_id"] for it in plan.a for q in it.questions] + [q["question_id"] for q in plan.b]
        day_used += [q["question_id"] for q in plan.cm.questions] if plan.cm else []
        used_order += [q["question_id"] for it in plan.a for q in it.questions]
        st = st.model_copy(update={"used": {**st.used, **{qid: d.isoformat() for qid in day_used}},
                                   "next_cm": plan.next_cm})
    return lines, used_order


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="A 영상 주제 일정 미리보기(글만, 아무것도 쓰지 않음)")
    ap.add_argument("--pool", required=True, type=Path, help="promo_pool.mjs pool 출력(pool-out.json)")
    ap.add_argument("--start", type=date.fromisoformat, default=None, help="첫 날(기본 오늘)")
    ap.add_argument("--days", type=int, default=6)
    ap.add_argument("--content", type=Path, default=CONTENT, help="emoji_songs.json·deny_artists.json 폴더")
    a = ap.parse_args(argv)
    data = json.loads(a.pool.read_text(encoding="utf-8"))
    questions = data.get("questions", []) if isinstance(data, dict) else data
    table = load_emoji_table(a.content / "emoji_songs.json") if (a.content / "emoji_songs.json").exists() else []
    deny = load_deny(a.content / "deny_artists.json") if (a.content / "deny_artists.json").exists() else set()
    lines, _ = preview_days(questions, a.start or date.today(), a.days, table, deny)
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # Windows 콘솔에서도 한글이 깨지지 않게
    except (AttributeError, ValueError):
        pass
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
