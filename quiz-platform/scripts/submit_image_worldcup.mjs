// submit_image_worldcup.mjs - 이미지가 있는 월드컵 초안을 JSON 파일에서 읽어 제출한다.
//   node scripts/submit_image_worldcup.mjs content/worldcup_korean_food.json [--dry]
// JSON: { "title": "...", "description": "...", "items": [{ "name": "...", "image_url": "https://..." }] }
import dotenv from 'dotenv';
import { createClient } from '@supabase/supabase-js';
import { readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { validateWorldcupDraft } from '../src/quality/validate.js';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const file = process.argv.find((a, i) => i >= 2 && !a.startsWith('--'));
const dry = process.argv.includes('--dry');
if (!file) { console.error('사용: node scripts/submit_image_worldcup.mjs <json> [--dry]'); process.exit(1); }
const draft = JSON.parse(readFileSync(resolve(file), 'utf8'));
const r = validateWorldcupDraft(draft, {});
console.log(r.ok ? `✅ 검증 통과: ${draft.title} (후보 ${draft.items.length}개, 설명 ${draft.description.length}자)` : '❌ ' + r.errors.join('\n   '));
if (!r.ok || dry) process.exit(r.ok ? 0 : 1);
dotenv.config({ path: join(root, '.dev.vars'), quiet: true });
const { data, error } = await createClient(process.env.SUPABASE_URL, process.env.SUPABASE_ANON_KEY).auth.signInWithPassword({ email: process.env.ADMIN_EMAIL, password: process.env.ADMIN_PASSWORD });
if (error) { console.error('관리자 로그인 실패'); process.exit(1); }
const API = process.env.QUIZRANK_API || 'https://quiz-platform-worker.rlaehrjs03.workers.dev';
const res = await fetch(`${API}/api/admin/drafts`, { method: 'POST', headers: { Authorization: `Bearer ${data.session.access_token}`, 'Content-Type': 'application/json' }, body: JSON.stringify({ kind: 'worldcup', draft, source: 'curated' }) });
const body = await res.json().catch(() => ({}));
console.log(res.status === 201 ? `✅ 초안 등록 (id ${body.id}) — 대시보드에서 검수 후 공개하세요.` : `❌ ${res.status} ${JSON.stringify(body.errors || body.error || body)}`);
process.exit(res.status === 201 ? 0 : 1);
