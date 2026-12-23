// Runs the AI for the Roadmap Builder site, using the free Gemini key this project already has.
import { makeAI } from '../lib/roadmap-ai.js';
import { readForm, build } from '../lib/roadmap-engine.js';
const SITES = /^https:\/\/([a-z0-9-]+--)?(roadmapbuilder|roadmap-builder|2xai-roadmap-builder|2xai-roadmapbuilder)\.netlify\.app$/;
const SAY = { rate_limited: 'Too many people are using it right now. Wait a minute and try again.', day_limit: 'The site has used up its free AI for today. Try again tomorrow.', bad: 'The answer came back incomplete, so nothing is shown. Try again.', slow: 'That took too long. Try again.' };
export default async (req, context) => {
  const origin = req.headers.get('origin') || '', ok = SITES.test(origin);
  const cors = ok ? { 'access-control-allow-origin': origin, 'access-control-allow-headers': 'content-type', 'access-control-allow-methods': 'POST', vary: 'origin' } : {};
  const json = (o, s) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...cors } });
  if (!ok) return json({ error: 'origin' }, 403);
  if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors });
  if (req.method !== 'POST') return json({ error: 'method' }, 405);
  const text = await req.text(); if (text.length > 30000) return json({ error: 'too_big' }, 413);
  let form; try { form = readForm(JSON.parse(text) || {}); } catch (e) { return json({ error: e.code || 'bad_request', say: e.say || 'Something was missing. Check the form.' }, 400); }
  // Plans take a minute or two, so the reply stays open: blank lines while working, {step} notes, then {ok} or {error}
  const enc = new TextEncoder(), { readable, writable } = new TransformStream(), w = writable.getWriter();
  const put = s => w.write(enc.encode(s + '\n')).catch(() => {});
  const job = (async () => {
    const beat = setInterval(() => put(''), 4000); put('');
    try { put(JSON.stringify({ ok: await build(makeAI(n => Netlify.env.get(n), { log: (...a) => console.log('roadmap', ...a.slice(0, 9)) }), form.q, form.done, s => put(JSON.stringify({ step: s }))) })); }
    catch (e) { console.log('roadmap failed', e?.code || e?.message, e?.detail || ''); put(JSON.stringify({ error: e?.code || 'error', say: e?.say || SAY[e?.code] || 'Something went wrong. Try again.' })); }
    clearInterval(beat); await w.close().catch(() => {});
  })();
  context.waitUntil?.(job);
  return new Response(readable, { headers: { 'content-type': 'application/x-ndjson', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff', ...cors } });
};
export const config = { path: '/api/roadmap', rateLimit: { windowLimit: 6, windowSize: 60, aggregateBy: ['ip', 'domain'] } };
