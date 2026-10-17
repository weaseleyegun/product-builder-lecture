// deploy_frontend.mjs - 프론트엔드(Cloudflare Pages `quizrank`)를 안전하게 직접 배포한다.
//
// 왜 필요한가: Pages 프로젝트 quizrank는 Git 연동이 없어 `git push`로는 배포되지 않는다.
// 프로젝트 폴더를 통째로 올리면 .dev.vars·docs/private·sql 같은 비공개 파일이 함께 공개될 수 있으므로,
// 공개해도 되는 파일만 임시 폴더에 복사하고 비밀 문자열이 섞였는지 검사한 뒤에만 배포한다.
//
// 사용: node scripts/deploy_frontend.mjs [--dry] [--keep]   (--dry: 검사만 하고 배포하지 않음, --keep: 임시 폴더 유지)

import { cpSync, mkdirSync, rmSync, readdirSync, readFileSync, statSync, mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve, dirname, extname, basename } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const dry = process.argv.includes('--dry');
const keep = process.argv.includes('--keep');   // 검사를 통과한 공개 복사본을 지우지 않고 경로를 알려 준다 (wrangler pages dev 로 로컬 확인용)

const PUBLIC_ROOT_FILES = (f) => /\.(html|css)$/.test(f) || f === 'app.js' || f === 'ads.txt' || f === 'robots.txt' || f === 'og-image.png';
const PUBLIC_DIRS = ['js', 'images'];
const FORBIDDEN_NAMES = /(^|[\\/])(\.dev\.vars|\.env.*|wrangler\.toml|package(-lock)?\.json|.*\.sql|.*\.md)$/i;
const SECRET_PATTERNS = [/ADMIN_PASSWORD/, /AGENT_PASSWORD/, /service_role/, /sb_secret_/, /BEGIN (RSA |EC )?PRIVATE KEY/];

const stage = mkdtempSync(join(tmpdir(), 'quizrank-site-'));
// 배포 직후 핵심 페이지가 정상(200, 오류 문구 없음)인지 확인한다. Pages Function 예외(1101 등)를 바로 알아챈다.
async function smokeTest() {
    await new Promise((r) => setTimeout(r, 6000));   // 배포 반영 대기
    const API = 'https://quiz-platform-worker.rlaehrjs03.workers.dev';
    const urls = ['https://quiz-rank.com/', 'https://quiz-rank.com/quiz-list', 'https://quiz-rank.com/balance-list', 'https://quiz-rank.com/sitemap.xml'];
    try {
        const list = await (await fetch(API + '/api/daily-quiz?sort=latest')).json();
        if (list[0]) urls.push('https://quiz-rank.com/quiz-play?id=' + encodeURIComponent(list[0].slug || list[0].id));
        const wc = await (await fetch(API + '/api/worldcups?sort=latest')).json();
        if (wc[0]) urls.push('https://quiz-rank.com/worldcup-play?id=' + encodeURIComponent(wc[0].slug || wc[0].id));
        const bal = await (await fetch(API + '/api/balance-games')).json();
        if (bal[0]) urls.push('https://quiz-rank.com/balance-play?id=' + encodeURIComponent(bal[0].slug || bal[0].id));
    } catch { /* API 조회 실패 시 정적 페이지만 확인 */ }
    let bad = 0;
    for (const u of urls) {
        try {
            const res = await fetch(u, { redirect: 'follow' });
            const full = await res.text();
            const text = full.slice(0, 400);
            if (res.status !== 200 || /^error code: \d+/.test(text)) { bad++; console.error(`❌ 배포 점검 실패: ${u} → ${res.status} ${text.slice(0, 40)}`); }
            // 애드센스 '콘텐츠 없는 화면' 방지: 원본 HTML에 자리표시·로딩 문구가 남아 있으면 안 된다 (목록·상세는 서버가 내용을 미리 넣는다)
            else if (!/sitemap/.test(u) && /AdSense \(|Google AdSense \(|불러오는 중입니다|퀴즈를 불러오는 중/.test(full.replace(/<script[\s\S]*?<\/script>/g, ''))) { bad++; console.error(`❌ 배포 점검 실패: ${u} → 원본 HTML에 자리표시/로딩 문구가 남아 있음`); }
        } catch (e) { bad++; console.error(`❌ 배포 점검 실패: ${u} → ${e.message}`); }
    }
    console.log(bad ? `⚠️ 배포 점검: ${bad}개 페이지 이상` : `✅ 배포 점검 통과 (${urls.length}개 페이지)`);
    if (bad) process.exitCode = 2;
}

try {
    for (const f of readdirSync(root)) {
        if (statSync(join(root, f)).isFile() && PUBLIC_ROOT_FILES(f)) cpSync(join(root, f), join(stage, f));
    }
    // images/ 에는 사이트가 쓰는 파일만 공개한다. 수집 도구가 만든 임시 파일(카테고리_검색어_날짜_번호_해시)과 _incoming/ 은 공개하지 않는다.
    const SCRAPED = /^(anime_|celebrity_|general_)|^_incoming$/i;
    for (const d of PUBLIC_DIRS) cpSync(join(root, d), join(stage, d), { recursive: true, filter: (src) => !(d === 'images' && SCRAPED.test(basename(src))) });

    const files = [];
    (function walk(dir) {
        for (const e of readdirSync(dir, { withFileTypes: true })) {
            const p = join(dir, e.name);
            e.isDirectory() ? walk(p) : files.push(p);
        }
    })(stage);

    const bad = [];
    for (const p of files) {
        const rel = p.slice(stage.length + 1);
        if (FORBIDDEN_NAMES.test(rel)) bad.push(`${rel} (금지된 파일 이름)`);
        if (/\.(html|js|css|txt|json|svg)$/i.test(extname(p) ? p : '')) {
            const text = readFileSync(p, 'utf8');
            for (const re of SECRET_PATTERNS) if (re.test(text)) bad.push(`${rel} (비밀 패턴 ${re})`);
        }
    }
    if (bad.length) {
        console.error('❌ 배포 중단 — 공개하면 안 되는 내용이 섞였습니다:\n  ' + bad.join('\n  '));
        process.exitCode = 1;
    } else if (!files.some((p) => p.endsWith('index.html'))) {
        console.error('❌ 배포 중단 — index.html이 없습니다.');
        process.exitCode = 1;
    } else {
        console.log(`✅ 검사 통과: 파일 ${files.length}개 (${stage})`);
        if (dry) {
            console.log('--dry: 배포하지 않았습니다.');
        } else {
            const r = spawnSync('npx', ['wrangler', 'pages', 'deploy', stage, '--project-name', 'quizrank', '--branch', 'master', '--commit-dirty=true'], { stdio: 'inherit', shell: true, cwd: root });
            process.exitCode = r.status ?? 1;
            if (r.status === 0) await smokeTest();
        }
    }
} finally {
    if (keep) console.log(`KEPT_STAGE=${stage}`);
    else rmSync(stage, { recursive: true, force: true });
}
