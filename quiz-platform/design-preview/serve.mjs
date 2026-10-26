// 디자인 시안을 로컬에서 열어 보는 작은 서버. 이 폴더(design-preview)만, 내 컴퓨터(127.0.0.1)에서만 열립니다.
// 사용: node design-preview/serve.mjs   → 브라우저에서 http://127.0.0.1:8766/ 를 엽니다. 끄려면 Ctrl+C.
// (노래는 YouTube 플레이어로 재생되는데, 파일을 직접 여는 file:// 주소에서는 YouTube 가 재생을 막기 때문에 서버가 필요합니다.)
import { createServer } from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { dirname, extname, join, normalize, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)));
const port = Number(process.env.PORT) || 8766;
const types = {
    '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8',
    '.json': 'application/json; charset=utf-8', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png',
    '.webp': 'image/webp', '.webm': 'video/webm', '.svg': 'image/svg+xml',
};

createServer(async (req, res) => {
    try {
        let path = decodeURIComponent(new URL(req.url, 'http://x').pathname);
        if (path.endsWith('/')) path += 'index.html';
        const file = normalize(join(root, path));
        const rel = file.slice(root.length + 1);
        // 폴더 밖, 점(.)으로 시작하는 파일, 허용하지 않는 확장자는 열어 주지 않는다.
        if (!file.startsWith(root) || rel.split(/[\\/]/).some((p) => p.startsWith('.')) || !types[extname(file).toLowerCase()]) throw new Error('blocked');
        if (!(await stat(file)).isFile()) throw new Error('not a file');
        res.writeHead(200, { 'content-type': types[extname(file).toLowerCase()], 'cache-control': 'no-store' });
        res.end(await readFile(file));
    } catch {
        res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
        res.end('not found');
    }
}).listen(port, '127.0.0.1', () => console.log(`시안 미리보기: http://127.0.0.1:${port}/  (끄려면 Ctrl+C)`));
