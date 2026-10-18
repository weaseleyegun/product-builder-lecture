// extend_songs.mjs 가 만든 songs_<set>.json 을 extend_content.mjs 가 쓰는 EXTENSIONS 로 바꾼다.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

export function songExtensions(setName) {
    const data = JSON.parse(readFileSync(join(dirname(fileURLToPath(import.meta.url)), `songs_${setName}.json`), 'utf8'));
    return data.filter((d) => d.rows.length).map((d) => ({
        kind: 'quiz',
        title: d.title,
        add: d.rows.map((raw) => ({ raw })),
        // 설명의 "이 퀴즈에는 N곡이 들어 있고" 문구를 새 곡 수로 고친다
        descriptionFn: (old, total) => String(old || '').replace(/이 퀴즈에는 \d+곡이/, `이 퀴즈에는 ${total}곡이`),
    }));
}
