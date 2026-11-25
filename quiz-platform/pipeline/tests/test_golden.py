import json

from alias_pipeline.eval.golden import (GoldenSong, SongScore, aggregate, labeled, load_golden, render_comparison,
                                        sample_golden_candidates, score_song)
from alias_pipeline.eval.run_eval import evaluate_models
from alias_pipeline.models import (CallMetrics, DroppedAlias, EnrichResult, EvidenceItem, Song, ValidatedAlias)

SONG = Song(key="와다코지|butterfly", artist="와다 코지", title="Butter-Fly", priority=2)
G = GoldenSong(artist="와다 코지", title="Butter-Fly", accept=["안녕 디지몬", "디지몬 오프닝"], reject=["오프닝"])


def res(aliases=(), dropped=(), error=None, latency=1.0):
    return EnrichResult(song=SONG, model="m", error=error, metrics=CallMetrics(model="m", latency_s=latency, prompt_tokens=10, completion_tokens=5),
                        aliases=[ValidatedAlias(text=t, grade=g, sources=["ko_wikipedia"], yt_hits=2) for t, g in aliases],
                        dropped=[DroppedAlias(text=t, reason=r) for t, r in dropped])


def test_score_song_counts_tp_fp_fn_with_normalized_comparison():
    s = score_song(res(aliases=[("안녕디지몬", "HIGH"), ("지어낸 이름", "LOW")]), G)
    assert (s.tp, s.fp, s.fn, s.high_fp, s.reject_hits, s.high_reject_hits) == (1, 1, 1, 0, 0, 0)


def test_high_alias_in_reject_is_flagged_for_the_hard_gate():
    s = score_song(res(aliases=[("오프닝", "HIGH")]), G)
    assert (s.reject_hits, s.high_reject_hits, s.high_fp) == (1, 1, 1)


def test_raw_hallucinations_count_only_evidence_related_drops():
    s = score_song(res(dropped=[("a", "not_in_evidence"), ("b", "quote_not_in_evidence"), ("c", "generic"), ("d", "cap")]), G)
    assert s.raw_hallucinations == 2


def test_errored_song_counts_every_accepted_alias_as_missed():
    s = score_song(res(error="LLMFormatError: x"), G)
    assert (s.error, s.fn, s.tp) == (True, 2, 0)


def test_aggregate_computes_rates_and_leaves_undefined_ones_none():
    scores = [SongScore(tp=2, fp=1, fn=0, high_fp=0, reject_hits=0, high_reject_hits=0, raw_hallucinations=1),
              SongScore(tp=0, fp=0, fn=2, high_fp=0, reject_hits=0, high_reject_hits=0, raw_hallucinations=0, error=True)]
    results = [res(aliases=[("a", "HIGH"), ("b", "HIGH"), ("c", "LOW")], dropped=[("x", "not_in_evidence")], latency=2.0), res(error="e", latency=4.0)]
    r = aggregate("m", scores, results)
    assert r.songs == 2 and abs(r.precision - 2 / 3) < 1e-9 and abs(r.recall - 0.5) < 1e-9
    assert r.high_precision == 1.0 and r.high_reject_hits == 0
    assert abs(r.hallucination_rate - 1 / 4) < 1e-9 and r.error_rate == 0.5
    assert r.latency_mean_s == 3.0 and r.prompt_tokens == 20
    none = aggregate("m", [SongScore(tp=0, fp=0, fn=0, high_fp=0, reject_hits=0, high_reject_hits=0, raw_hallucinations=0)], [res()])
    assert none.precision is None and none.recall is None and none.high_precision is None


def test_render_comparison_shows_models_na_and_gate_failures():
    ok = aggregate("good-model", [SongScore(tp=1, fp=0, fn=0, high_fp=0, reject_hits=0, high_reject_hits=0, raw_hallucinations=0)], [res(aliases=[("안녕 디지몬", "HIGH")])])
    bad = aggregate("bad-model", [SongScore(tp=0, fp=1, fn=1, high_fp=1, reject_hits=1, high_reject_hits=1, raw_hallucinations=0)], [res(aliases=[("오프닝", "HIGH")])])
    md = render_comparison({"good-model": ok, "bad-model": bad})
    assert "good-model" in md and "bad-model" in md and "100.0%" in md
    assert "관문 실패" in md.split("bad-model")[1].splitlines()[0]
    assert "관문 실패" not in md.split("good-model")[1].split("bad-model")[0].splitlines()[0]


def test_load_golden_and_labeled(tmp_path):
    p = tmp_path / "g.json"
    p.write_text(json.dumps([{"artist": "A", "title": "T", "accept": ["x"]}, {"artist": "B", "title": "U", "accept": [], "reject": []}]), encoding="utf-8")
    g = load_golden(p)
    assert len(g) == 2 and len(labeled(g)) == 1 and labeled(g)[0].title == "T"


def test_sample_golden_candidates_is_deterministic_and_mixes_priorities():
    songs = [Song(key=f"k{i}", artist=f"A{i}", title=f"T{i}", priority=p) for i, p in enumerate([0] + [1] * 40 + [2] * 40)]
    a = sample_golden_candidates(songs, n=11, seed=7)
    b = sample_golden_candidates(songs, n=11, seed=7)
    assert a == b and len(a) == 11
    assert {"artist": "A0", "title": "T0", "accept": [], "reject": [], "note": ""} in a          # priority 0 은 전부 포함
    keys = {(x["artist"], x["title"]) for x in a}
    assert any(s.priority == 1 and (s.artist, s.title) in keys for s in songs) and any(s.priority == 2 and (s.artist, s.title) in keys for s in songs)


def test_cli_golden_draft_writes_an_unlabeled_draft_file(tmp_path):
    from alias_pipeline.cli import main
    targets = tmp_path / "targets.json"
    targets.write_text(json.dumps({"generated_at": "x", "count": 6, "songs": [
        {"key": f"k{i}", "artist": f"A{i}", "title": f"T{i}", "priority": 1 + i % 2, "questions": []} for i in range(6)]}), encoding="utf-8")
    out = tmp_path / "draft.json"
    assert main(["golden-draft", "--targets", str(targets), "--n", "4", "--seed", "1", "--out", str(out)]) == 0
    draft = json.loads(out.read_text(encoding="utf-8"))
    assert len(draft) == 4 and all(d["accept"] == [] and d["reject"] == [] for d in draft)
    assert labeled(load_golden(out)) == []                      # 라벨 전에는 평가 대상이 아니다


# ── evaluate_models ─────────────────────────────────────────
class CannedLLM:
    def __init__(self, name, aliases):
        self.name, self.aliases = name, aliases

    def chat_json(self, system, user, schema=None):
        return {"aliases": [{"text": t, "kind": "ko_popular", "evidence_ids": ["wiki:1"], "quote": t} for t in self.aliases]}, \
            CallMetrics(model=self.name, latency_s=1.0, prompt_tokens=10, completion_tokens=5)


def test_evaluate_models_collects_evidence_once_and_scores_each_model(tmp_path):
    calls = []
    evidence = [EvidenceItem(id="wiki:1", source="ko_wikipedia", text="Butter-Fly: 안녕 디지몬 으로 알려짐"),
                EvidenceItem(id="yt:1", source="youtube_ko", text="안녕 디지몬 오프닝 | a"), EvidenceItem(id="yt:2", source="youtube_ko", text="안녕 디지몬 | b")]

    def collect(song, http):
        calls.append(song.key)
        return list(evidence), []

    reports = evaluate_models([G], {"good": CannedLLM("good", ["안녕 디지몬"]), "liar": CannedLLM("liar", ["해킹"])}, collect, tmp_path)
    assert len(calls) == 1                                           # 모델이 둘이어도 근거는 한 번만 모은다(공정한 비교)
    assert reports["good"].precision == 1.0 and reports["good"].recall == 0.5
    assert reports["liar"].precision is None and reports["liar"].hallucination_rate == 1.0   # 근거에 없는 별칭은 전부 탈락 → 환각률 100%
