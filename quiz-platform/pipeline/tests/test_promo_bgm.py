"""A 영상 배경음악: 곡 고르기와 실제 ffmpeg 합치기."""
import math
import struct
import subprocess
import wave
from datetime import date
from pathlib import Path

import imageio.v2 as imageio
import imageio_ffmpeg
import numpy as np
import pytest

from alias_pipeline.promo.bgm import add_bgm, list_tracks, pick_track


def _touch(p: Path) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
    return p


def test_list_tracks_keeps_audio_files_sorted(tmp_path):
    for n in ("b.mp3", "a.m4a", "c.wav", "notes.txt", "d.ogg", "e.MP3"):
        _touch(tmp_path / n)
    (tmp_path / "sub").mkdir()
    assert [p.name for p in list_tracks(tmp_path)] == ["a.m4a", "b.mp3", "c.wav", "d.ogg", "e.MP3"]


def test_list_tracks_missing_folder_is_empty(tmp_path):
    assert list_tracks(tmp_path / "없음") == []


def test_pick_track_differs_for_a1_a2_and_rotates_daily(tmp_path):
    tracks = [_touch(tmp_path / f"{i}.mp3") for i in range(5)]
    d = date(2026, 12, 17)
    assert pick_track(tracks, d, 0) != pick_track(tracks, d, 1)
    assert pick_track(tracks, d, 0) != pick_track(tracks, date(2026, 12, 18), 0)
    assert pick_track(tracks, d, 0) == pick_track(tracks, d, 0)   # 같은 날 다시 돌려도 같은 곡


def test_pick_track_none_without_tracks():
    assert pick_track([], date(2026, 12, 17), 0) is None


def _silent_video(path: Path, seconds: int) -> None:
    w = imageio.get_writer(str(path), fps=30, codec="libx264", pixelformat="yuv420p", macro_block_size=8)
    for _ in range(seconds * 30):
        w.append_data(np.zeros((64, 64, 3), dtype=np.uint8))
    w.close()


def _tone(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(22050)
        f.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 22050)))
                               for i in range(int(22050 * seconds))))


def _probe(path: Path) -> str:
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(path)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stderr


def test_add_bgm_loops_short_track_to_video_length(tmp_path):
    video, track = tmp_path / "A1.mp4", tmp_path / "t.wav"
    _silent_video(video, 4)
    _tone(track, 1.5)   # 영상보다 짧은 곡은 반복해서 채운다
    add_bgm(video, track, 4)
    info = _probe(video)
    assert "Audio: aac" in info
    assert "Video: h264" in info
    secs = imageio_ffmpeg.count_frames_and_secs(str(video))[1]
    assert 3.9 <= secs <= 4.2
    assert not list(tmp_path.glob("*.tmp.mp4"))


def test_add_bgm_failure_keeps_original_video(tmp_path):
    video, track = tmp_path / "A1.mp4", tmp_path / "broken.mp3"
    _silent_video(video, 2)
    before = video.read_bytes()
    track.write_bytes(b"not audio")
    with pytest.raises(RuntimeError):
        add_bgm(video, track, 2)
    assert video.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp.mp4"))
