"""캐시·속도 제한이 있는 HTTP 헬퍼. 오류 응답은 캐시하지 않고 `SourceUnavailable` 로 알린다(호출한 쪽이 강등 처리)."""
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from ..config import UA

# 소스별 최소 호출 간격(초). MusicBrainz 는 초당 1회 이하, iTunes 는 분당 약 20회가 한도.
DEFAULT_MIN_INTERVAL = {"ko_wikipedia": 0.2, "musicbrainz": 1.1, "itunes_kr": 3.0, "youtube_ko": 2.0}


class SourceUnavailable(Exception):
    """이 소스를 지금 쓸 수 없다(차단·오류·형식 이상). 파이프라인은 이 소스 없이 계속한다."""

    def __init__(self, source: str, detail: str = ""):
        super().__init__(f"{source} unavailable" + (f": {detail}" if detail else ""))
        self.source = source


class Http:
    def __init__(self, cache_dir: Path | None = None, min_interval: dict[str, float] | None = None,
                 transport: httpx.BaseTransport | None = None, user_agent: str = UA,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self._client = httpx.Client(headers={"User-Agent": user_agent}, timeout=30.0,
                                    transport=transport, follow_redirects=True)
        self._cache_dir = Path(cache_dir) if cache_dir else None
        self._min_interval = DEFAULT_MIN_INTERVAL if min_interval is None else min_interval
        self._sleep = sleep
        self._clock = clock
        self._last: dict[str, float] = {}

    def _cache_path(self, source: str, url: str, params: dict, headers: dict | None, cache_tag: str = "") -> Path | None:
        if not self._cache_dir:
            return None
        key = [url, sorted((params or {}).items()), sorted((headers or {}).items())]
        raw = json.dumps(key + [cache_tag] if cache_tag else key, ensure_ascii=False)
        return self._cache_dir / source / (hashlib.sha1(raw.encode("utf-8")).hexdigest() + ".txt")

    def _throttle(self, source: str) -> None:
        interval = self._min_interval.get(source, 0.0)
        last = self._last.get(source)
        if last is not None and interval > 0:
            wait = interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last[source] = self._clock()

    def _get(self, source: str, url: str, params: dict, headers: dict | None, parse: Callable[[str], Any],
             extract: Callable[[str], str] | None = None, cache_tag: str = "") -> Any:
        path = self._cache_path(source, url, params, headers, cache_tag)
        if path is not None and path.exists():
            try:
                return parse(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass  # 깨진 캐시는 무시하고 다시 받는다
        self._throttle(source)
        try:
            r = self._client.get(url, params=params, headers=headers)
        except httpx.TransportError as e:
            raise SourceUnavailable(source, type(e).__name__) from e
        if r.status_code >= 400:
            raise SourceUnavailable(source, f"HTTP {r.status_code}")
        try:
            body = extract(r.text) if extract else r.text   # 큰 응답은 필요한 부분만 추려 캐시한다
            value = parse(body)
        except ValueError as e:
            raise SourceUnavailable(source, "unexpected response body") from e
        if path is not None:  # 추출·파싱까지 성공한 응답만 저장
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        return value

    def get_json(self, source: str, url: str, params: dict, headers: dict | None = None,
                 extract: Callable[[str], str] | None = None, cache_tag: str = "") -> Any:
        """`cache_tag`: extract 가 뽑는 형식이 바뀌면 값을 바꿔 옛 캐시를 쓰지 않게 한다."""
        return self._get(source, url, params, headers, json.loads, extract, cache_tag)

    def get_text(self, source: str, url: str, params: dict, headers: dict | None = None,
                 extract: Callable[[str], str] | None = None) -> str:
        return self._get(source, url, params, headers, str, extract)

    def get_bytes(self, source: str, url: str, max_bytes: int) -> bytes:
        """원본 바이트를 받는다(캐시 없음). 오류 응답이거나 `max_bytes` 를 넘으면 `SourceUnavailable`."""
        self._throttle(source)
        try:
            with self._client.stream("GET", url) as r:
                if r.status_code >= 400:
                    raise SourceUnavailable(source, f"HTTP {r.status_code}")
                buf = bytearray()
                for chunk in r.iter_bytes():
                    buf += chunk
                    if len(buf) > max_bytes:
                        raise SourceUnavailable(source, "response too large")
                return bytes(buf)
        except httpx.HTTPError as e:
            raise SourceUnavailable(source, type(e).__name__) from e
