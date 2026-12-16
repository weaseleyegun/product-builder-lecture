// 테스트용 가짜 Supabase 클라이언트: 호출된 쿼리 빌더 연산을 기록하고, 미리 지정한 행을 돌려준다.
//
// makeFake({ rows, rpc, user, insertReturns, insertErrors })
//   rows           : { table: [row, ...] }  select/update 결과의 원본 (eq/neq 필터 적용)
//   rpc            : { fnName: (args) => result }
//   user           : auth.getUser가 돌려줄 사용자. null이면 인증 실패. 기본은 관리자.
//   insertReturns  : { table: [row, ...] }  insert(...).select() 결과. 기본 [{ id: 'new-<table>' }]
//   insertErrors   : { table: { message } } 해당 테이블 insert를 실패시킴
//   updateErrors   : { table: { message } } 해당 테이블 update를 실패시킴
// 반환: { client, log, updates, inserts }
//   sliceRange     : true 면 .range(a, b) 가 실제로 그 구간만 돌려준다(기본은 기록만 하고 전체를 돌려줌)
//   maxRows        : PostgREST 의 max_rows 처럼 한 번에 돌려주는 행 수를 이 값으로 자른다(페이징 없이 읽으면 일부만 온다)
export function makeFake({ rows = {}, rpc = {}, user, insertReturns = {}, insertErrors = {}, updateErrors = {}, sliceRange = false, maxRows = 0 } = {}) {
    const log = [];
    const updates = [];
    const inserts = [];
    const selects = [];
    const authUser = user === undefined ? { id: 'admin-id', email: 'agent@quizrank.com' } : user;

    function builder(table) {
        const ops = [];
        let mode = 'select';
        const q = {
            select(c) { ops.push(['select', c]); selects.push({ table, columns: c }); log.push(`${table}.select`); return q; },
            eq(c, v) { ops.push(['eq', c, v]); log.push(`${table}.eq:${c}=${v}`); return q; },
            neq(c, v) { ops.push(['neq', c, v]); log.push(`${table}.neq:${c}=${v}`); return q; },
            gte(c, v) { ops.push(['gte', c, v]); log.push(`${table}.gte:${c}`); return q; },
            not(c, op, v) { ops.push(['not', c, op, v]); log.push(`${table}.not:${c}`); return q; },
            in(c, vals) { ops.push(['in', c, vals]); log.push(`${table}.in:${c}`); return q; },
            order(c) { log.push(`${table}.order:${c}`); return q; },
            limit(n) { log.push(`${table}.limit:${n}`); return q; },
            range(a, b) { ops.push(['range', a, b]); log.push(`${table}.range:${a}-${b}`); return q; },
            update(payload) { mode = 'update'; updates.push({ table, payload }); log.push(`${table}.update`); return q; },
            insert(payload) { mode = 'insert'; inserts.push({ table, payload }); log.push(`${table}.insert`); return q; },
            single() { const r = result(); return Promise.resolve(r.data.length ? { data: r.data[0], error: null } : { data: null, error: { message: 'not found', code: 'PGRST116' } }); },
            maybeSingle() { const r = result(); return Promise.resolve({ data: r.data && r.data.length ? r.data[0] : null, error: r.error || null }); },
            then(res, rej) { return Promise.resolve(result()).then(res, rej); },
        };
        function result() {
            if (mode === 'insert') {
                if (insertErrors[table]) return { data: null, error: insertErrors[table] };
                return { data: insertReturns[table] || [{ id: `new-${table}` }], error: null };
            }
            if (mode === 'update' && updateErrors[table]) return { data: null, error: updateErrors[table] };
            let data = rows[table] || [];
            for (const [op, c, v, w] of ops) {
                if (op === 'not' && v === 'is') data = data.filter((r) => r[c] !== w && r[c] !== undefined);
                if (op === 'in') data = data.filter((r) => v.includes(r[c]));
                if (op === 'eq') data = data.filter((r) => r[c] === v);
                if (op === 'gte') data = data.filter((r) => r[c] >= v);
                if (op === 'neq') data = data.filter((r) => r[c] !== v);
            }
            const rg = ops.find((o) => o[0] === 'range');
            if (sliceRange && rg) data = data.slice(rg[1], rg[2] + 1);
            if (maxRows) data = data.slice(0, maxRows);
            return { data, error: null };
        }
        return q;
    }

    const client = {
        auth: {
            getUser: async () => (authUser ? { data: { user: authUser }, error: null } : { data: { user: null }, error: { message: 'invalid' } }),
            signInWithPassword: async () => ({ data: {}, error: null }),
        },
        from: (t) => builder(t),
        rpc(name, args) {
            log.push(`rpc:${name}`);
            const out = rpc[name] ? rpc[name](args) : null;
            return { maybeSingle: () => Promise.resolve({ data: out, error: null }), then: (res, rej) => Promise.resolve({ data: out, error: null }).then(res, rej) };
        },
    };
    return { log, updates, inserts, selects, client };
}

export const req = (method, body) => new Request('https://api.test/x', { method, headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
