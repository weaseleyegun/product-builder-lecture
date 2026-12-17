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
    assert nxt("생성 아직 실행 중?", 1) == ["생성 알릴 것 있음?"]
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


# ---- P6: 생성 뒤 홍보 ----

def test_promo_follows_every_generate_ending():
    # 생성 알림 뒤, 생성 skipped(409) 갈래, 알릴 것 없이 끝나는 생성(already_today)이 모두 홍보 요청으로 이어진다.
    assert nxt("생성 디스코드 알림") == ["홍보 요청"]
    assert nxt("생성 실패?", 1) == ["홍보 요청"]
    assert nxt("생성 아직 실행 중?", 1) == ["생성 알릴 것 있음?"]
    assert nxt("생성 알릴 것 있음?", 0) == ["생성 디스코드 알림"]
    assert nxt("생성 알릴 것 있음?", 1) == ["홍보 요청"]
    assert names["생성 결과 판단"].get("alwaysOutputData") is True
    assert names["생성 디스코드 알림"].get("onError") == "continueRegularOutput"


def test_promo_nodes_poll_like_generate():
    assert nxt("홍보 요청") == ["홍보 응답 판단"]
    assert nxt("홍보 응답 판단") == ["홍보 시작됨?"]
    assert nxt("홍보 시작됨?", 0) == ["홍보 30초 대기"]
    assert nxt("홍보 시작됨?", 1) == ["홍보 실패?"] and nxt("홍보 실패?", 0) == ["홍보 디스코드 알림"]
    assert nxt("홍보 30초 대기") == ["홍보 진행 확인"]
    assert nxt("홍보 진행 확인") == ["홍보 결과 판단"]
    assert nxt("홍보 결과 판단") == ["홍보 아직 실행 중?"]
    assert nxt("홍보 아직 실행 중?", 0) == ["홍보 30초 대기"]
    assert nxt("홍보 아직 실행 중?", 1) == ["홍보 디스코드 알림"]
    req = names["홍보 요청"]["parameters"]
    assert req["method"] == "POST" and req["url"] == "http://127.0.0.1:8765/promo"
    assert req["headerParameters"]["parameters"][0]["value"] == "=Bearer {{ $env.PIPELINE_TOKEN }}"
    assert "$('홍보 시작됨?')" in names["홍보 진행 확인"]["parameters"]["url"]
    assert names["홍보 진행 확인"]["parameters"]["url"].startswith("=http://127.0.0.1:8765/runs/")
    assert names["홍보 디스코드 알림"]["parameters"]["url"] == "={{ $env.DISCORD_WEBHOOK_URL }}"
    assert names["홍보 30초 대기"]["parameters"]["amount"] == 30


def _promo_items(code: int, body: dict, node: str = "홍보 결과 판단", run_index: int = 0) -> list:
    import shutil
    import subprocess
    import pytest
    if shutil.which("node") is None:
        pytest.skip("node 가 없다")
    js = names[node]["parameters"]["jsCode"]
    prog = ("const $input = { first: () => ({ json: { statusCode: " + str(code) + ", body: " + json.dumps(body) + " } }) };\n"
            "const $runIndex = " + str(run_index) + ";\nconst $ = () => ({ first: () => ({ json: { run_id: 'promo-1' } }) });\n"
            "const out = (function () {\n" + js + "\n})();\nprocess.stdout.write(JSON.stringify(out));")
    p = subprocess.run(["node", "-e", prog], capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def test_promo_skip_sends_no_discord():
    assert _promo_items(200, {"run_id": "promo-1", "status": "skipped", "reason": "already_today"}) == []


def test_promo_success_and_failure_messages():
    ok = {"run_id": "promo-1", "status": "succeeded", "day_dir": "docs/private/promo/20261217",
          "videos": ["a.mp4", "b.mp4"], "community": "cm_kpop", "short": ["영상 1개 부족"], "synced_to": "G:/x"}
    (item,) = _promo_items(200, ok)
    m = item["json"]["message"]
    assert item["json"]["route"] == "done"
    for needle in ("📦 오늘 홍보 묶음 준비됨", "영상 2개", "커뮤니티: cm_kpop", "docs/private/promo/20261217/pack.md", "영상 1개 부족", "드라이브에도 복사됨"):
        assert needle in m
    (item,) = _promo_items(200, {**ok, "synced_to": None, "short": [], "day_dir": None})
    m = item["json"]["message"]
    assert "드라이브" not in m and "docs/private/promo/YYYYMMDD/pack.md" in m
    (item,) = _promo_items(200, {"run_id": "promo-1", "status": "failed", "reason": "no_pool", "error": "boom"})
    assert item["json"]["message"].startswith("⚠️ 홍보 묶음 실패: no_pool")
    (item,) = _promo_items(200, {"run_id": "promo-1", "status": "running", "step": "render"})
    assert item["json"]["route"] == "wait"


def test_promo_start_conflict_or_unconfigured_is_a_failure_notice_not_a_loop():
    for code, body in ((409, {"error": "running", "run_id": "x"}), (503, {"error": "promoter_not_configured"})):
        (item,) = _promo_items(code, body, node="홍보 응답 판단")
        assert item["json"]["route"] == "fail" and item["json"]["message"].startswith("⚠️ 홍보 묶음 실패: ")
    (item,) = _promo_items(202, {"run_id": "promo-1"}, node="홍보 응답 판단")
    assert item["json"] == {"route": "poll", "run_id": "promo-1"}


def test_promo_result_node_cannot_emit_an_empty_item_into_discord():
    # alwaysOutputData 가 켜지면 skipped(항목 없음)가 빈 항목으로 바뀌어 message 없는 알림이 나간다.
    assert not names["홍보 결과 판단"].get("alwaysOutputData")
    assert not names["홍보 진행 확인"].get("alwaysOutputData")
