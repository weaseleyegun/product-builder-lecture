// promo_pool.mjs - 홍보용 소재(공개 퀴즈 문제) 읽기의 순수·주입형 함수들.
const YT_ID = /^[A-Za-z0-9_-]{11}$/;
const PAGE = 1000;

export function classifyQuestion(q, quiz) {
    void quiz;
    const vid = q.video_id || '';
    const answer = String(q.answer ?? '');
    const expl = String(q.explanation ?? '');
    if (YT_ID.test(vid) && answer.includes(' - ')) return 'song';
    if (/^\d{4}$/.test(answer) && expl.includes('년에 발매')) return 'year';
    if (vid.includes('/storage/v1/object/public/') && expl.includes('CC ')) return 'photo';
    return 'other';
}

export function toPoolQ(q, quiz) {
    return {
        question_id: q.id,
        quiz_id: q.quiz_id,
        quiz_slug: quiz.slug ?? null,
        quiz_title: quiz.title ?? '',
        reveal_mode: quiz.reveal_mode ?? null,
        play_count: quiz.play_count ?? 0,
        correct_rate: quiz.correct_rate ?? null,
        game_count: quiz.game_count ?? null,
        answer: q.answer,
        question_text: q.question_text ?? null,
        explanation: q.explanation ?? null,
        video_id: q.video_id ?? null,
        options: Array.isArray(q.options) ? q.options.map((o) => ({ text: o.text, isCorrect: !!o.isCorrect })) : null,
        kind: classifyQuestion(q, quiz),
    };
}

async function readAll(build) {
    const rows = [];
    for (let from = 0; ; from += PAGE) {
        const { data, error } = await build().range(from, from + PAGE - 1);
        if (error) throw new Error('조회 실패: ' + error.message);
        rows.push(...data);
        if (data.length < PAGE) break;
    }
    return rows;
}

// 공개(published) 퀴즈의 문제만. id 순서로 안정 정렬해 페이지가 겹치거나 빠지지 않는다.
export async function readPool(sb) {
    const quizzes = await readAll(() => sb.from('quizzes').select('id,title,slug,status,reveal_mode,play_count,game_count,correct_rate').eq('status', 'published').order('id', { ascending: true }));
    const byId = new Map(quizzes.map((z) => [z.id, z]));
    const questions = await readAll(() => sb.from('quiz_questions').select('id,quiz_id,video_id,answer,options,question_text,explanation').order('id', { ascending: true }));
    return questions.filter((q) => byId.has(q.quiz_id)).map((q) => toPoolQ(q, byId.get(q.quiz_id)));
}

export async function refstatsCmd({ token, fetchImpl = fetch, api }) {
    const res = await fetchImpl(`${api}/api/admin/stats/ref`, { headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' } });
    if (res.status !== 200) throw new Error(`refstats: HTTP ${res.status}`);
    return res.json();
}
