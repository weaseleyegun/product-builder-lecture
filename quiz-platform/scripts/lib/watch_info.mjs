// watch_info.mjs - YouTube watch 페이지 HTML 에서 공개일(설명의 'Released on: YYYY-MM-DD')·채널명·설명을 읽는다.
import { UA } from './yt_resolve.mjs';

function readPlayerResponse(html) {
    const m = String(html || '').match(/ytInitialPlayerResponse\s*=\s*(\{.*?\})\s*;\s*(?:var\s|<\/script>)/s);
    if (!m) return null;
    try { return JSON.parse(m[1]); } catch { return null; }
}

export function parseWatchInfo(html) {
    const pr = readPlayerResponse(html);
    const vd = (pr && pr.videoDetails) || {};
    const mf = (pr && pr.microformat && pr.microformat.playerMicroformatRenderer) || {};
    const description = typeof vd.shortDescription === 'string' ? vd.shortDescription : '';
    const channel = vd.author || mf.ownerChannelName || null;
    const rel = description.match(/Released on:\s*(\d{4}-\d{2}-\d{2})/);
    return { released: rel ? rel[1] : null, channel, description };
}

export async function fetchWatchInfo(id, fetchImpl = fetch) {
    const res = await fetchImpl('https://www.youtube.com/watch?v=' + encodeURIComponent(id) + '&hl=en', { headers: { 'user-agent': UA, 'accept-language': 'en-US,en;q=0.9' }, signal: AbortSignal.timeout(20000) });
    if (!res.ok) throw new Error('watch ' + res.status);
    return parseWatchInfo(await res.text());
}
