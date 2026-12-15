import json
import subprocess

import pytest

from alias_pipeline.auto.deps import LocalDeps, read_dev_vars
from alias_pipeline.auto.run import StepFailed


class Runner:
    def __init__(self, *outs):
        self.outs, self.calls = list(outs), []

    def __call__(self, args, **kw):
        self.calls.append(args)
        code, out, err = self.outs.pop(0)
        return subprocess.CompletedProcess(args, code, out, err)


def deps(tmp_path, runner, secrets=("s3cret-pass",)):
    return LocalDeps(repo=tmp_path, run=runner, secrets=list(secrets))


def test_read_dev_vars_parses_simple_lines(tmp_path):
    p = tmp_path / ".dev.vars"
    p.write_text('# c\nA=1\nB="two words"\n\nC = x\n', encoding="utf-8")
    assert read_dev_vars(p) == {"A": "1", "B": "two words", "C": "x"}


def test_failure_message_hides_secrets(tmp_path):
    d = deps(tmp_path, Runner((1, "", "login failed for s3cret-pass\nHTTP 503")))
    with pytest.raises(StepFailed) as e:
        d.rollback_sql("auto-20261216-040000")
    assert "s3cret-pass" not in e.value.detail and "***" in e.value.detail and "503" in e.value.detail


def test_apply_builds_fixed_args_and_reads_newest_report(tmp_path):
    out = tmp_path / "docs" / "private" / "alias-runs" / "auto-1"
    out.mkdir(parents=True)
    (out / "apply-apply-2026-12-16T01.json").write_text('{"items":[1]}', encoding="utf-8")
    (out / "apply-apply-2026-12-16T02.json").write_text('{"items":[2]}', encoding="utf-8")
    r = Runner((0, "ok", ""))
    rep = deps(tmp_path, r).apply(out, apply=True, approve=None)
    assert rep == {"items": [2]}
    assert r.calls[0] == ["node", "scripts/alias_apply.mjs", str(out), "--live", "--apply"]


def test_dryrun_with_approve_file(tmp_path):
    out = tmp_path / "auto-1"
    out.mkdir()
    (out / "apply-dryrun-x.json").write_text('{"items":[]}', encoding="utf-8")
    r = Runner((0, "", ""))
    deps(tmp_path, r).apply(out, apply=False, approve=out / "approve.dryrun.json")
    assert r.calls[0] == ["node", "scripts/alias_apply.mjs", str(out), "--live", "--approve", str(out / "approve.dryrun.json")]


def test_verify_returns_report_even_when_checks_fail(tmp_path):
    line = json.dumps({"batch_id": "b", "checked": 2, "failed": [{"question_id": "q", "problems": ["x"]}]})
    assert deps(tmp_path, Runner((1, "noise\n" + line + "\n", ""))).verify("auto-1")["failed"][0]["question_id"] == "q"


def test_verify_without_report_is_step_failure(tmp_path):
    with pytest.raises(StepFailed):
        deps(tmp_path, Runner((1, "", "관리자 로그인 실패"))).verify("auto-1")


def test_audit_videos_calls_node_with_fixed_args(tmp_path):
    from alias_pipeline.auto.audit import VideoQ
    seen = {}

    def fake_run(args, **kw):
        seen["args"], seen["shell"] = args, kw.get("shell")
        (tmp_path / "audit-output.json").write_text('[{"question_id":"q","status":"ok"}]', encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, '{"checked":1}\n', "")

    items = [VideoQ(question_id="q", quiz_id="z", quiz_title="t", video_id="v", answer="a - b")]
    rows = LocalDeps(repo=tmp_path, run=fake_run, secrets=[]).audit_videos(items, tmp_path)
    assert seen["args"] == ["node", "scripts/answer_audit.mjs", str(tmp_path / "audit-input.json"), str(tmp_path / "audit-output.json")]
    assert seen["shell"] is False and rows == [{"question_id": "q", "status": "ok"}]
    assert json.loads((tmp_path / "audit-input.json").read_text(encoding="utf-8")) == [
        {"question_id": "q", "video_id": "v", "answer": "a - b"}]
