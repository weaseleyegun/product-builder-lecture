import { renderPlayPage } from './_lib/play-page.js';

// GET /balance-play?id=<uuid|slug>  → 정적 balance-play.html + 세트별 SEO 메타
export const onRequestGet = (context) => renderPlayPage(context, 'balance');
