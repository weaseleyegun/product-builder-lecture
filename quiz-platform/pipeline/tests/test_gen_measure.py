from datetime import date

from alias_pipeline.auto.run import StepFailed
from alias_pipeline.generate import __main__ as gen_main
from alias_pipeline.generate.measure import default_topics, measure
from test_gen_run import FakeDeps, FakeLLM, gen3_topic, sm_topic, songs


class Deps(FakeDeps):
    def node(self, cmd, payload, out_dir):
        if cmd == "resolve" and self.fail_resolve:
            raise StepFailed("resolve", "boom")
        return super().node(cmd, payload, out_dir)

    fail_resolve = False


def test_table_has_one_row_per_topic(tmp_path):
    deps = Deps(tmp_path, FakeLLM(songs(45)), ok=lambda a, t: int(t[4:]) < 35)
    out = tmp_path / "gen-measure-20261216.md"
    rows = measure(deps, [sm_topic(), gen3_topic()], out)
    assert len(rows) == 2
    text = out.read_text(encoding="utf-8")
    table = [ln for ln in text.splitlines() if ln.startswith("|")]
    assert len(table) == 2 + 2   # 머리글 + 구분선 + 주제 2개
    assert "SM 아티스트 노래 맞히기" in text and "3세대 아이돌 노래 맞히기" in text
    assert table[0].split("|")[1:5] == [" title ", " raw ", " after_dedupe ", " proposed "]
    assert rows[0]["raw"] == 45 and rows[0]["after_dedupe"] == 45
    assert rows[0]["proposed"] == 45 and rows[0]["video_ok"] == 35 and rows[0]["usable"] == 35 and rows[0]["confirmed"] + rows[0]["none"] == 35
    assert "usable ≥ 30: 2/2" in text


def test_measure_never_calls_submit(tmp_path):
    deps = Deps(tmp_path, FakeLLM(songs(45)))
    measure(deps, [sm_topic()], tmp_path / "m.md")
    names = {c for c, _ in deps.calls}
    assert names == {"resolve"}
    assert not deps.cmds("submit") and not deps.cmds("assemble")


def test_topic_error_makes_row_and_run_continues(tmp_path):
    deps = Deps(tmp_path, FakeLLM(songs(45)))
    deps.fail_resolve = True
    out = tmp_path / "m.md"
    rows = measure(deps, [sm_topic(), gen3_topic()], out)
    assert len(rows) == 2 and all("StepFailed" in r["error"] for r in rows)
    down = measure(Deps(tmp_path, FakeLLM([], down=True)), [sm_topic()], tmp_path / "d.md")
    assert down[0]["llm_unavailable"] and "LLMUnavailable" in down[0]["error"]


def test_default_topics_are_eight_and_deterministic():
    t = default_topics(date(2026, 12, 16))
    assert len(t) == 8 and t == default_topics(date(2026, 12, 16))
    assert [x.template for x in t[::2]] == ["year_hits", "agency_hits", "generation_idols", "mood"]


def test_measure_cmd_exit_code(tmp_path, monkeypatch):
    from alias_pipeline.generate import measure as m
    monkeypatch.setattr(gen_main, "_runs_dir", lambda: tmp_path)
    seen = {}

    def fake(deps, topics, out, run_dir=None):
        seen["out"] = out
        return [{"llm_unavailable": True}]
    monkeypatch.setattr(m, "measure", fake)
    monkeypatch.setattr("alias_pipeline.generate.deps.LocalGenDeps", lambda: object())
    assert gen_main.main(["measure"]) == 1
    assert seen["out"].parent == tmp_path and seen["out"].name.startswith("gen-measure-")
