"""A 영상 배경음악: 저작권 무료 곡 폴더에서 곡을 골라 무음 영상에 깐다.

곡은 운영자가 YouTube 스튜디오 오디오 보관함("저작자 표시 필요 없음")에서 받아 폴더에 넣는다.
기본 폴더는 docs/private/promo/bgm (git 에 올라가지 않음), PROMO_BGM_DIR 로 바꿀 수 있다.
합치기는 imageio-ffmpeg 에 든 ffmpeg 를 고정 인자 목록으로 부른다(shell 없음)."""
import subprocess
from datetime import date
from pathlib import Path

import imageio_ffmpeg

AUDIO_EXT = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".flac"}
BGM_VOLUME = 0.5          # 곡 원래 크기의 절반: 말소리가 없어도 귀가 아프지 않게
FADE_IN, FADE_OUT = 0.5, 1.5
TIMEOUT_S = 120


def list_tracks(folder: Path) -> list[Path]:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted((p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT),
                  key=lambda p: p.name.lower())


def pick_track(tracks: list[Path], day: date, slot: int) -> Path | None:
    """날짜와 자리(A1=0, A2=1)로 곡을 고른다. 같은 날 다시 돌려도 같고, A1·A2 는 곡이 2개 이상이면 다르다."""
    if not tracks:
        return None
    return tracks[(day.toordinal() * 2 + slot) % len(tracks)]


def add_bgm(video: Path, track: Path, seconds: float) -> None:
    """`video` 에 `track` 을 깔아 같은 자리에 덮어쓴다. 곡이 짧으면 반복, 길면 자른다. 실패하면 원본을 그대로 두고 RuntimeError."""
    video = Path(video)
    tmp = video.with_name(video.stem + ".tmp.mp4")
    fade_out_at = max(0.0, seconds - FADE_OUT)
    cmd = [
        imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(video),
        "-stream_loop", "-1", "-i", str(track),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy",
        "-af", f"volume={BGM_VOLUME},afade=t=in:st=0:d={FADE_IN},afade=t=out:st={fade_out_at}:d={FADE_OUT}",
        "-c:a", "aac", "-b:a", "128k",
        "-t", str(seconds), "-movflags", "+faststart",
        str(tmp),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=TIMEOUT_S)
        if r.returncode != 0 or not tmp.exists() or tmp.stat().st_size == 0:
            raise RuntimeError(f"ffmpeg 종료 코드 {r.returncode}: {(r.stderr or '').strip()[-200:]}")
        tmp.replace(video)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f"ffmpeg 가 {TIMEOUT_S}초 안에 끝나지 않음") from e
    finally:
        tmp.unlink(missing_ok=True)
