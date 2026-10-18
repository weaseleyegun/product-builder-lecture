// 발매 연도 맞추기 퀴즈에 곡을 덧붙인다. extend_years.mjs 가 만든 years_<set>.json 을 읽는다.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const data = JSON.parse(readFileSync(join(here, `years_kpop.json`), 'utf8'));

export const EXTENSIONS = data.filter((d) => d.rows.length).map((d) => ({
    kind: 'quiz',
    title: d.title,
    dedupeBy: 'video',
    add: d.rows.map((raw) => ({ raw })),
    // 설명의 "…곡의 영상 일부" 문구를 새 곡 수로 고친다
    descriptionFn: (old, total) => String(old || '').replace(/\d+곡의 영상/, `${total}곡의 영상`),
}));
