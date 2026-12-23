// Cloudflare version of the server. The page itself is served from public/, and only /api comes here.
import { makeHandler } from './lib/handler.js';
let ready, schools;
const hits = new Map(); // light per-visitor brake; the daily limit lives in the database
export default {
  async fetch(req, env, ctx) {
    const url = new URL(req.url);
    if (url.pathname !== '/api') return env.ASSETS.fetch(req);
    const ip = req.headers.get('cf-connecting-ip') || '', now = Math.floor(Date.now() / 60000), h = hits.get(ip);
    if (hits.size > 5000) hits.clear();
    if (h?.[0] === now) { if (++h[1] > 60) return new Response('{"error":"rate"}', { status: 429 }); } else hits.set(ip, [now, 1]);
    await (ready ??= env.DB.prepare('CREATE TABLE IF NOT EXISTS docs (k TEXT PRIMARY KEY, v TEXT NOT NULL, at INTEGER NOT NULL)').run().catch(e => { ready = null; throw e; }));
    const file = p => env.ASSETS.fetch(new URL(p, url.origin));
    const handle = makeHandler({
      env: n => env[n],
      store: {
        get: async k => { const r = await env.DB.prepare('SELECT v FROM docs WHERE k=?').bind(k).first(); return r ? JSON.parse(r.v) : null; },
        set: (k, v) => env.DB.prepare('INSERT INTO docs (k,v,at) VALUES (?1,?2,?3) ON CONFLICT(k) DO UPDATE SET v=?2, at=?3').bind(k, JSON.stringify(v), Date.now()).run()
      },
      seed: async p => { const r = await file(`/seed/${p}.json`); return r.ok && /json/.test(r.headers.get('content-type') || '') ? r.json() : null; },
      schoolsText: () => schools ??= file('/schools.json').then(r => r.text()).catch(e => { schools = null; throw e; }),
      log: (...a) => console.log(...a)
    });
    return handle(req, { ip, waitUntil: p => ctx.waitUntil(p) });
  }
};
