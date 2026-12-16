"""계약 검사: run.py 가 보내는 assemble 입력을 실제 Node(scripts/gen_song_quiz.mjs → buildSongDraft → validateQuizDraft)로
조립해 Worker 검사를 통과하는지 본다. LLM 설명을 쓴 경우와 설명이 걸려 보내지 않는 경우 둘 다. 네트워크·DB 는 쓰지 않는다."""
import shutil

import pytest

from alias_pipeline.config import REPO
from alias_pipeline.generate.deps import LocalGenDeps
from test_gen_run import FakeDeps, FakeLLM, one_topic, run, sm_topic  # noqa: F401 — one_topic 은 fixture

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node 가 없다")

SM = {
    "EXO": ["으르렁", "Love Shot", "Monster", "Call Me Baby", "Ko Ko Bop"],
    "Red Velvet": ["빨간 맛", "Psycho", "Bad Boy", "Feel My Rhythm", "Russian Roulette"],
    "aespa": ["Next Level", "Savage", "Spicy", "Supernova", "Black Mamba"],
    "NCT 127": ["영웅", "Sticker", "질주", "Cherry Bomb", "Kick It"],
    "SHINee": ["누난 너무 예뻐", "Ring Ding Dong", "셜록", "View", "Lucifer"],
    "소녀시대": ["Gee", "소원을 말해봐", "I Got a Boy", "Lion Heart", "다시 만난 세계"],
}
SONGS = [{"artist": a, "title": t} for a, ts in SM.items() for t in ts]
LLM_DESC = ("SM 소속 아티스트의 노래를 짧게 듣고 제목을 맞혀 보는 퀴즈예요. 익숙한 멜로디가 들리면 바로 떠올려 보고, "
            "헷갈리는 곡은 보기 네 개를 차근차근 비교해 보세요. EXO, Red Velvet, aespa, SHINee 같은 가수들의 노래가 나와요. "
            "한 곡마다 짧은 구간만 재생되니 집중해서 들어 보세요. 다 풀고 나면 틀린 문제의 정답을 결과 화면에서 확인할 수 있어요. "
            "친구와 같은 라운드를 풀고 누가 더 많이 맞혔는지 비교해 보는 것도 재미있을 거예요. 좋아하는 노래가 나오면 더 반가울 거예요. "
            "처음 듣는 노래가 있다면 이번 기회에 새로 알아 가는 즐거움도 느껴 보세요.")


class RealAssembleDeps(FakeDeps):
    """assemble 만 실제 Node CLI 로, 나머지(곡 목록·영상 찾기·올리기)는 가짜."""

    def __init__(self, tmp, llm):
        ids = {f"{s['artist']}|{s['title']}": f"vid{i:08d}" for i, s in enumerate(SONGS)}
        super().__init__(tmp, llm)
        self._ids = ids
        self._real = LocalGenDeps(REPO, secrets=[])

    def node(self, cmd, payload, out_dir):
        if cmd == "assemble":
            self.calls.append((cmd, payload))
            out = self._real.node(cmd, payload, out_dir)
            self.last_draft = out["draft"]
            self.assembled = out
            return out
        rows = super().node(cmd, payload, out_dir)
        if cmd == "resolve":
            for r in rows:
                r["video_id"] = self._ids[f"{r['artist']}|{r['title']}"]
        return rows


@pytest.mark.parametrize("desc,used_llm", [(LLM_DESC, True), ("1위 최고! 역대 최다 기록", False)])
def test_assemble_output_passes_the_worker_validator(tmp_path, one_topic, desc, used_llm):
    one_topic(sm_topic())
    d = RealAssembleDeps(tmp_path, FakeLLM(SONGS, desc=desc))
    s = run(d, tmp_path)
    assert d.assembled["valid"] is True, d.assembled["errors"]
    assert s.status == "succeeded" and s.songs == 30, s
    sent = d.cmds("assemble")[0]
    assert ("description" in sent) is used_llm
    assert 300 <= len(d.assembled["draft"]["description"]) <= 1200
    assert (d.assembled["draft"]["description"] == LLM_DESC) is used_llm
    assert s.machine_ok is used_llm
