// build_phon_dict.mjs - 공개 중인 퀴즈 정답에 나오는 영어 낱말의 '발음 뼈대'를 js/data/phon-en.js 로 만든다.
//   node scripts/build_phon_dict.mjs
// 주관식에서 영어 제목을 한글 발음으로 쓴 입력("링딩동" = Ring Ding Dong)을 인정하기 위한 데이터다(js/utils/answer-match.js 가 읽는다).
// 뼈대 표기: 영어 낱말을 CMU 발음 사전(cmu-pronouncing-dictionary)으로 발음기호로 바꾼 뒤
//   자음은 한국어에서 구별되는 묶음의 대문자 하나로: P(ㅂㅍ b p f v) T(ㄷㅌ d t) K(ㄱㅋ g k) J(ㅈㅊ z j ch) S(ㅅ s sh th) H(ㅎ) M N L(ㄹ r l) Q(받침 ㅇ ng)
//   모음은 영어 발음기호 하나당 소문자 하나 (a=AA b=AE c=AH d=AO e=AW f=AY g=EH h=ER i=EY j=IH k=IY l=OW m=OY n=UH o=UW)
//   모음 뒤의 r(car, water)은 한국어에서 소리 나지 않으므로 뺀다.
// 사전에 없는 낱말(일본어 로마자·신조어 등)은 브라우저에서 철자 규칙으로 처리한다(answer-match.js 의 spellingSeq).
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { dictionary } from 'cmu-pronouncing-dictionary';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });

const CONS = { B: 'P', P: 'P', F: 'P', V: 'P', D: 'T', T: 'T', DH: 'T', TH: 'S', G: 'K', K: 'K', JH: 'J', CH: 'J', Z: 'J', ZH: 'J', S: 'S', SH: 'S', HH: 'H', M: 'M', N: 'N', NG: 'Q', L: 'L' };
const VOWEL = { AA: 'a', AE: 'b', AH: 'c', AO: 'd', AW: 'e', AY: 'f', EH: 'g', ER: 'h', EY: 'i', IH: 'j', IY: 'k', OW: 'l', OY: 'm', UH: 'n', UW: 'o' };

export function seqFromPhones(str) {
    const ph = str.split(' ').map((p) => p.replace(/\d/g, ''));
    let out = '';
    for (let i = 0; i < ph.length; i++) {
        const p = ph[i];
        if (VOWEL[p]) { out += VOWEL[p]; continue; }
        if (p === 'R') {
            // 모음 앞의 R 은 ㄹ, 모음 뒤(낱말 끝·자음 앞)의 R 은 소리 나지 않는다
            if (ph[i + 1] && VOWEL[ph[i + 1]]) out += 'L';
            continue;
        }
        if (CONS[p]) out += CONS[p];
    }
    return out;
}

const sb = createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY, { auth: { persistSession: false } });
await sb.auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
const { data: quizzes } = await sb.from('quizzes').select('id').eq('status', 'published');
const words = new Set();
for (const q of quizzes) {
    const { data: rows } = await sb.from('quiz_questions').select('answer').eq('quiz_id', q.id);
    for (const r of rows || []) for (const w of String(r.answer).replace(/’/g, "'").match(/[A-Za-z]+(?:'[A-Za-z]+)*/g) || []) words.add(w.toLowerCase());
}
const out = {};
let unknown = 0;
for (const w of [...words].sort()) {
    const d = dictionary[w];
    if (d) out[w] = seqFromPhones(d);
    else unknown++;
}
const body = `// 자동 생성: node scripts/build_phon_dict.mjs  (영어 낱말 → 발음 뼈대; 설명은 그 스크립트 머리말)\n(function (r, d) { if (typeof module === 'object' && module.exports) module.exports = d; else r.AnswerMatchPhon = d; })(typeof self !== 'undefined' ? self : this, ${JSON.stringify(out)});\n`;
writeFileSync(join(root, 'js', 'data', 'phon-en.js'), body);
console.log(`영어 낱말 ${words.size}개 중 사전에 있는 ${Object.keys(out).length}개 저장, 없는 ${unknown}개는 철자 규칙으로 처리 (${Math.round(body.length / 1024)}KB)`);
