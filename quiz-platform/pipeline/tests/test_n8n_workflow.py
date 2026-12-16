"""n8n 워크플로 JSON 검사: 생성 단계가 별칭 단계 뒤에 이어지고, 비밀값이 파일에 없다."""
import json
import re
from pathlib import Path

WF = Path(__file__).resolve().parents[1] / "n8n" / "alias-pipeline-daily.json"
wf = json.loads(WF.read_text(encoding="utf-8"))
names = {n["name"]: n for n in wf["nodes"]}


def nxt(name: str, out: int = 0) -> list[str]:
    outs = wf["connections"].get(name, {}).get("main", [])
    return [c["node"] for c in outs[out]] if out < len(outs) else []


def test_connections_reference_existing_nodes_and_ids_are_unique():
    for src, v in wf["connections"].items():
        assert src in names
        for outs in v["main"]:
            assert all(c["node"] in names for c in outs)
    ids = [n["id"] for n in wf["nodes"]]
    assert len(ids) == len(set(ids))


def test_generation_chain_follows_alias_chain_in_order():
    assert nxt("디스코드 알림") == ["생성 요청"]
    assert nxt("생성 요청") == ["생성 응답 판단"]
    assert nxt("생성 응답 판단") == ["생성 시작됨?"]
    assert nxt("생성 시작됨?", 0) == ["생성 30초 대기"]
    assert nxt("생성 30초 대기") == ["생성 진행 확인"]
    assert nxt("생성 진행 확인") == ["생성 결과 판단"]
    assert nxt("생성 결과 판단") == ["생성 아직 실행 중?"]
    assert nxt("생성 아직 실행 중?", 0) == ["생성 30초 대기"]
    assert nxt("생성 아직 실행 중?", 1) == ["생성 디스코드 알림"]
    assert nxt("생성 시작됨?", 1) == ["생성 실패?"] and nxt("생성 실패?", 0) == ["생성 디스코드 알림"]


def test_generation_starts_on_every_alias_ending():
    # 별칭 실행이 알림으로 끝나든(성공·실패·시작 실패), 오늘은 이미 했거나 다른 실행이 돌아 알림 없이 끝나든 생성으로 이어진다.
    assert "생성 요청" in nxt("실패?", 1)
    assert "디스코드 알림" in nxt("실패?", 0) and "디스코드 알림" in nxt("아직 실행 중?", 1)


def test_generate_request_body_and_auth_come_from_env():
    req = names["생성 요청"]["parameters"]
    assert req["method"] == "POST" and req["url"].endswith("/generate")
    assert "song_quiz" in req["jsonBody"] and "force: false" in req["jsonBody"]
    assert req["headerParameters"]["parameters"][0]["value"] == "=Bearer {{ $env.PIPELINE_TOKEN }}"
    assert names["생성 디스코드 알림"]["parameters"]["url"] == "={{ $env.DISCORD_WEBHOOK_URL }}"
    assert names["생성 30초 대기"]["parameters"]["amount"] == 30


def test_result_message_covers_reasons_and_warnings():
    js = names["생성 결과 판단"]["parameters"]["jsCode"]
    for needle in ("s.title", "s.songs", "machine_why", "s.streak", "/20", "자동 공개", "s.reason", "unpublish_failed", "switch_disabled"):
        assert needle in js


def test_no_webhook_or_token_literals():
    text = WF.read_text(encoding="utf-8")
    assert not re.search(r"discord(app)?\.com/api/webhooks", text, re.I)
    assert not re.search(r"Bearer\s+(?!\{\{)\S", text)
    assert not re.search(r"[A-Za-z0-9_\-]{32,}", re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}", "", text.replace("a1000000", "")))


def test_alias_discord_node_continues_on_error_so_generation_still_starts():
    assert names["디스코드 알림"].get("onError") == "continueRegularOutput"


def _result_items(summary: dict) -> list:
    """'생성 결과 판단' 코드를 실제 node 로 돌려 나오는 항목 목록을 돌려준다($input·$runIndex·$() 는 흉내)."""
    import shutil
    import subprocess
    import pytest
    if shutil.which("node") is None:
        pytest.skip("node 가 없다")
    js = names["생성 결과 판단"]["parameters"]["jsCode"]
    prog = ("const $input = { first: () => ({ json: { statusCode: 200, body: " + json.dumps(summary) + " } }) };\n"
            "const $runIndex = 0;\nconst $ = () => ({ first: () => ({ json: { run_id: 'gen-1' } }) });\n"
            "const out = (function () {\n" + js + "\n})();\nprocess.stdout.write(JSON.stringify(out));")
    p = subprocess.run(["node", "-e", prog], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_already_today_skip_is_silent_but_other_endings_still_notify():
    base = {"run_id": "gen-1", "unpublished": [], "unpublish_failed": [], "switch_disabled": None}
    assert _result_items({**base, "status": "skipped", "reason": "already_today"}) == []
    for s in ({**base, "status": "skipped", "reason": "pending_backlog"},
              {**base, "status": "failed", "reason": "topics_failed"},
              {**base, "status": "skipped", "reason": "already_today", "unpublished": ["A"]},
              {**base, "status": "skipped", "reason": "already_today", "unpublish_failed": ["A"]},
              {**base, "status": "skipped", "reason": "already_today", "switch_disabled": "x"}):
        items = _result_items(s)
        assert len(items) == 1 and items[0]["json"]["route"] == "done" and items[0]["json"]["message"], s
