import json
import re

import pytest

from alias_pipeline.cli import batch_id_ok, default_out_dir
from alias_pipeline.llm.base import LLMFormatError, LLMUnavailable
from alias_pipeline.models import (CallMetrics, DroppedAlias, EnrichResult, EvidenceItem, Song, ValidatedAlias,
                                   ValidatedDisplay)
from alias_pipeline.pipeline import enrich_song, load_targets, run_enrich
from alias_pipeline.report import summarize, write_review_sheet
from alias_pipeline.text import norm

WIKI = EvidenceItem(id="wiki:1", source="ko_wikipedia", text="Title0: 안녕 디지몬으로 알려진 곡")
YT1 = EvidenceItem(id="yt:1", source="youtube_ko", text="안녕 디지몬 오프닝 | 채널A")
YT2 = EvidenceItem(id="yt:2", source="youtube_ko", text="안녕디지몬 | 채널B")
GOOD = {"aliases": [{"text": "안녕 디지몬", "kind": "ko_popular", "evidence_ids": ["wiki:1"], "quote": "안녕 디지몬"}]}


def song(i, priority=0):
    return Song(key=f"artist{i}|title{i}", artist=f"Artist{i}", title=f"Title{i}", priority=priority)


class FakeLLM:
    """behaviors: 호출마다 하나씩 소비(dict 면 응답, 예외 객체면 raise). 다 쓰면 마지막 것을 반복."""
    name = "fake-model"

    def __init__(self, *behaviors):
        self.behaviors, self.calls = list(behaviors) or [GOOD], 0

    def chat_json(self, system, user, schema=None):
        b = self.behaviors[min(self.calls, len(self.behaviors) - 1)]
        self.calls += 1
        if isinstance(b, Exception):
            raise b
        return b, CallMetrics(model="fake-model", latency_s=2.0, prompt_tokens=10, completion_tokens=5)


def collect_with(items, unavailable=()):
    return lambda s, http: (list(items), list(unavailable))


# ── enrich_song ─────────────────────────────────────────────
def test_enrich_song_grades_supported_alias_high():
    r = enrich_song(song(0), FakeLLM(), None, {}, collect=collect_with([WIKI, YT1, YT2]))
    assert r.error is None and r.model == "fake-model" and r.metrics.latency_s == 2.0
    assert [(a.text, a.grade) for a in r.aliases] == [("안녕 디지몬", "HIGH")]
    assert [e.id for e in r.evidence] == ["wiki:1", "yt:1", "yt:2"]


def test_llm_unavailable_is_recorded_not_raised():          # Review Focus 5
    r = enrich_song(song(0), FakeLLM(LLMUnavailable("down")), None, {}, collect=collect_with([WIKI]))
    assert r.error.startswith("LLMUnavailable") and r.aliases == []


def test_llm_format_error_is_recorded_not_raised():
    r = enrich_song(song(0), FakeLLM(LLMFormatError("bad json")), None, {}, collect=collect_with([WIKI]))
    assert r.error.startswith("LLMFormatError") and r.aliases == []


def test_youtube_unavailable_never_yields_high():           # Review Focus 4
    r = enrich_song(song(0), FakeLLM(), None, {}, collect=collect_with([WIKI], ["youtube_ko"]))
    assert r.unavailable_sources == ["youtube_ko"]
    assert [a.grade for a in r.aliases] == ["LOW"]


def test_all_sources_down_skips_the_llm_and_does_not_crash():
    llm = FakeLLM()
    r = enrich_song(song(0), llm, None, {}, collect=collect_with([], ["ko_wikipedia", "musicbrainz", "itunes_kr", "youtube_ko"]))
    assert llm.calls == 0 and r.error is None and r.aliases == [] and len(r.unavailable_sources) == 4


# ── run_enrich ──────────────────────────────────────────────
def lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_resume_skips_done_songs_and_limit_counts_the_whole_folder(tmp_path):
    targets = [song(i) for i in range(3)]
    llm = FakeLLM()
    c = collect_with([WIKI, YT1, YT2])
    s1 = run_enrich(targets, llm, None, tmp_path, limit=2, collect=c)
    assert s1["processed"] == 2 and llm.calls == 2 and len(lines(tmp_path / "results.jsonl")) == 2
    s2 = run_enrich(targets, llm, None, tmp_path, limit=2, collect=c)
    assert s2["processed"] == 0 and llm.calls == 2 and len(lines(tmp_path / "results.jsonl")) == 2
    s3 = run_enrich(targets, llm, None, tmp_path, collect=c)
    assert s3["processed"] == 1 and len(lines(tmp_path / "results.jsonl")) == 3
    assert (tmp_path / "summary.json").exists() and (tmp_path / "review.md").exists() and (tmp_path / "approve.template.json").exists()


def test_no_resume_starts_over(tmp_path):
    targets = [song(0)]
    c = collect_with([WIKI, YT1, YT2])
    run_enrich(targets, FakeLLM(), None, tmp_path, collect=c)
    s = run_enrich(targets, FakeLLM(), None, tmp_path, resume=False, collect=c)
    assert s["processed"] == 1 and len(lines(tmp_path / "results.jsonl")) == 1


def test_run_aborts_after_three_consecutive_unavailable_and_retries_later(tmp_path):   # Review Focus 5
    targets = [song(i) for i in range(5)]
    c = collect_with([WIKI, YT1, YT2])
    down = FakeLLM(LLMUnavailable("down"))
    s = run_enrich(targets, down, None, tmp_path, collect=c)
    assert down.calls == 3 and s["aborted"] and s["processed"] == 0
    assert not (tmp_path / "results.jsonl").exists() or lines(tmp_path / "results.jsonl") == []   # 인프라 오류는 기록하지 않는다
    healthy = FakeLLM()
    s2 = run_enrich(targets, healthy, None, tmp_path, collect=c)
    assert s2["processed"] == 5 and s2["aborted"] is None


def test_a_success_resets_the_consecutive_failure_counter(tmp_path):
    llm = FakeLLM(LLMUnavailable("x"), LLMUnavailable("x"), GOOD, LLMUnavailable("x"), GOOD)
    s = run_enrich([song(i) for i in range(4)], llm, None, tmp_path, collect=collect_with([WIKI, YT1, YT2]))
    assert s["aborted"] is None


def test_format_errors_are_recorded_and_the_run_continues(tmp_path):
    llm = FakeLLM(LLMFormatError("bad"), GOOD)
    s = run_enrich([song(0), song(1)], llm, None, tmp_path, collect=collect_with([WIKI, YT1, YT2]))
    rows = lines(tmp_path / "results.jsonl")
    assert s["processed"] == 2 and rows[0]["error"].startswith("LLMFormatError") and rows[1]["error"] is None


def test_priority_max_filters_targets(tmp_path):
    targets = [song(0, 0), song(1, 1), song(2, 2)]
    s = run_enrich(targets, FakeLLM(), None, tmp_path, priority_max=1, collect=collect_with([WIKI, YT1, YT2]))
    assert s["processed"] == 2


def test_known_titles_come_from_all_targets_not_only_processed_ones(tmp_path):
    a, b = song(0, 0), Song(key="other|안녕디지몬", artist="Other", title="안녕 디지몬", priority=2)
    run_enrich([a, b], FakeLLM(), None, tmp_path, priority_max=0, collect=collect_with([WIKI, YT1, YT2]))
    row = lines(tmp_path / "results.jsonl")[0]
    assert row["aliases"][0]["grade"] == "LOW" and "same_as_other_song_title" in row["aliases"][0]["warnings"]


def test_load_targets_reads_the_node_export(tmp_path):
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"generated_at": "x", "count": 1, "songs": [
        {"key": "a|b", "artist": "A", "title": "B", "priority": 1, "questions": [{"id": "q1", "quiz_id": "z1"}]}]}), encoding="utf-8")
    songs = load_targets(p)
    assert songs[0].key == "a|b" and songs[0].questions[0].quiz_id == "z1"


# ── report ──────────────────────────────────────────────────
def result(i, grade="HIGH", latency=1.0, error=None, display=None, aliases=None, unavailable=(), metrics=True):
    aliases = aliases if aliases is not None else [ValidatedAlias(text=f"별칭{i}", grade=grade, sources=["ko_wikipedia"], yt_hits=2)]
    return EnrichResult(song=song(i), model="m", aliases=aliases, display=display, error=error, unavailable_sources=list(unavailable),
                        evidence=[EvidenceItem(id="wiki:1", source="ko_wikipedia", text=f"별칭{i} 라는 이름으로 불린다")],
                        dropped=[DroppedAlias(text="x", reason="not_in_evidence")],
                        metrics=CallMetrics(model="m", latency_s=latency, prompt_tokens=10, completion_tokens=4) if metrics else None)


def test_summarize_reports_counts_latency_p95_and_token_totals():
    rs = [result(i, latency=float(i + 1)) for i in range(20)]        # 지연 1..20초
    rs[0] = result(0, grade="LOW", latency=1.0)
    rs.append(result(99, error="LLMFormatError: x", aliases=[], unavailable=["youtube_ko"], metrics=False))
    s = summarize(rs)
    assert s["songs"] == 21 and s["errors"] == 1 and s["high"] == 19 and s["low"] == 1
    assert s["dropped"] == {"not_in_evidence": 21} and s["unavailable_sources"] == {"youtube_ko": 1}
    assert s["latency_mean_s"] == 10.5 and s["latency_p95_s"] == 19.0      # 최근접 순위법: ceil(0.95 * 20) = 19번째
    assert s["prompt_tokens"] == 200 and s["completion_tokens"] == 80


def test_review_sheet_lists_only_low_aliases_and_display_with_approve_false(tmp_path):
    rs = [result(1, grade="HIGH"), result(2, grade="LOW", display=ValidatedDisplay(text="안녕 디지몬", sources=["ko_wikipedia"]))]
    write_review_sheet(rs, tmp_path)
    tpl = json.loads((tmp_path / "approve.template.json").read_text(encoding="utf-8"))
    assert tpl == [{"song_key": "artist2|title2", "alias": "별칭2", "approve": False},
                   {"song_key": "artist2|title2", "display": "안녕 디지몬", "approve": False}]
    md = (tmp_path / "review.md").read_text(encoding="utf-8")
    review, spot = md.split("자동 적용 예정(HIGH)")
    assert "별칭2" in review and "별칭1" not in review and "안녕 디지몬" in review
    assert "별칭1" in spot and "별칭2" not in spot          # HIGH 는 승인 대상이 아니라 눈으로 훑어보는 용도(템플릿에는 없다)


# ── cli helpers ─────────────────────────────────────────────
def test_default_out_dir_is_a_valid_batch_id_even_for_ollama_model_names(tmp_path):
    d = default_out_dir("exaone3.5:7.8b", tmp_path)
    assert d.parent == tmp_path and batch_id_ok(d.name) and re.fullmatch(r"\d{8}-\d{6}-exaone3-5-7-8b", d.name)


def test_batch_id_ok_matches_the_worker_rule():
    assert batch_id_ok("20261125-143012-qwen3-8b") and not batch_id_ok("a:b") and not batch_id_ok("abc") and not batch_id_ok("x" * 65)


# ── 리뷰 수정 패스 ───────────────────────────────────────────
def test_known_titles_from_the_export_cover_songs_outside_the_targets(tmp_path):      # I2
    known = {norm("안녕 디지몬"): "other|key"}                                          # 한글 곡·이미 처리한 곡은 대상 목록에 없다
    run_enrich([song(0)], FakeLLM(), None, tmp_path, known_titles=known, collect=collect_with([WIKI, YT1, YT2]))
    row = lines(tmp_path / "results.jsonl")[0]
    assert row["aliases"][0]["grade"] == "LOW" and "same_as_other_song_title" in row["aliases"][0]["warnings"]


def test_load_known_titles_reads_the_export_or_returns_empty(tmp_path):              # I2
    from alias_pipeline.pipeline import load_known_titles
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"songs": [], "known_titles": {"봄날": "bts|봄날"}}), encoding="utf-8")
    assert load_known_titles(p) == {"봄날": "bts|봄날"}
    p.write_text(json.dumps({"songs": []}), encoding="utf-8")
    assert load_known_titles(p) == {}


def test_abort_message_tells_how_to_resume_with_the_same_folder(tmp_path):           # I3
    s = run_enrich([song(i) for i in range(5)], FakeLLM(LLMUnavailable("down")), None, tmp_path, collect=collect_with([WIKI, YT1, YT2]))
    assert "--out" in s["aborted"] and str(tmp_path) in s["aborted"]


def test_three_consecutive_format_errors_abort_the_run(tmp_path):                    # I4
    llm = FakeLLM(LLMFormatError("bad"))
    s = run_enrich([song(i) for i in range(5)], llm, None, tmp_path, collect=collect_with([WIKI, YT1, YT2]))
    assert llm.calls == 3 and s["aborted"] and "--retry-errors" in s["aborted"]


def test_retry_errors_reprocesses_failed_and_source_degraded_songs(tmp_path):        # I4
    degraded = [True]

    def collect(s, http):
        return [WIKI, YT1, YT2], (["youtube_ko"] if degraded[0] and s.key == "artist2|title2" else [])

    targets = [song(0), song(1), song(2)]
    run_enrich(targets, FakeLLM(GOOD, LLMFormatError("bad"), GOOD), None, tmp_path, collect=collect)
    assert len(lines(tmp_path / "results.jsonl")) == 3
    degraded[0] = False
    assert run_enrich(targets, FakeLLM(), None, tmp_path, collect=collect)["processed"] == 0      # 일반 이어하기는 건드리지 않는다
    healthy = FakeLLM()
    s = run_enrich(targets, healthy, None, tmp_path, retry_errors=True, collect=collect)
    assert s["processed"] == 2 and healthy.calls == 2
    rows = lines(tmp_path / "results.jsonl")
    assert len(rows) == 3 and all(r["error"] is None and r["unavailable_sources"] == [] for r in rows)


def test_read_results_ignores_a_truncated_last_line_and_repairs_the_file(tmp_path):  # PC 가 꺼져 쓰다 만 줄
    from alias_pipeline.pipeline import read_results
    good = enrich_song(song(0), FakeLLM(), None, {}, collect=collect_with([WIKI, YT1, YT2])).model_dump_json()
    p = tmp_path / "results.jsonl"
    p.write_text(good + "\n" + '{"song": {"key": "x', encoding="utf-8")
    assert len(read_results(p)) == 1
    assert p.read_text(encoding="utf-8") == good + "\n"
    p.write_text('{"broken"\n' + good + "\n", encoding="utf-8")                      # 중간 줄 손상은 조용히 넘기지 않는다
    with pytest.raises(ValueError):
        read_results(p)


def test_run_resumes_after_a_crash_left_a_truncated_line(tmp_path):
    good = enrich_song(song(0), FakeLLM(), None, {}, collect=collect_with([WIKI, YT1, YT2])).model_dump_json()
    (tmp_path / "results.jsonl").write_text(good + "\n" + '{"song": {"key"', encoding="utf-8")
    s = run_enrich([song(0), song(1)], FakeLLM(), None, tmp_path, collect=collect_with([WIKI, YT1, YT2]))
    assert s["processed"] == 1 and len(lines(tmp_path / "results.jsonl")) == 2


def test_ensure_utf8_output_prevents_cp949_crashes_when_piped(monkeypatch):           # I5
    import io
    import sys
    from alias_pipeline.cli import ensure_utf8_output
    buf = io.BytesIO()
    stream = io.TextIOWrapper(buf, encoding="cp949")
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr(sys, "stderr", stream)
    ensure_utf8_output()
    print("YOASOBI - 夜に駆ける")
    stream.flush()
    assert "夜に駆ける" in buf.getvalue().decode("utf-8")
