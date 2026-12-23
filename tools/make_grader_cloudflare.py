"""Builds the Cloudflare Pages copy of the AEO grader: python3 tools/make_grader_cloudflare.py OUT_DIR
Upload OUT_DIR/2xai-aeo-grader.zip in Cloudflare > Workers & Pages > 2xai-aeo-grader > Create deployment.
The scoring runs on Cloudflare. The AI questions and the email list still go through the Netlify copy, so no key is needed here."""
import re, sys, zipfile, pathlib
root = pathlib.Path(__file__).resolve().parent.parent / '2xai-aeo-grader'
out = pathlib.Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
g = (root / 'netlify/functions/grade.mjs').read_text(encoding='utf-8')
a = g.index('export default async'); b = g.index('function toUrl(')
g = g[:a] + g[b:]
g = g[:g.index('const MODELS = ')].replace('export async function pageFacts', 'async function pageFacts')
worker = g + r"""
const HOME = 'https://2xai-aeo-grader.netlify.app';
const send = (path, body, type, ms) => fetch(HOME + path, { method: 'POST', headers: { 'content-type': type }, body, signal: AbortSignal.timeout(ms) });
async function readProfile(site) {
  try { const r = await send('/.netlify/functions/grade', JSON.stringify({ site }), 'application/json', 12000); return r.ok ? (await r.json()).profile || null : null; } catch { return null; }
}
export default {
  async fetch(req, env) {
    const path = new URL(req.url).pathname;
    if (req.method !== 'POST') return path.startsWith('/.netlify/') ? json({ error: 'method' }, 405) : env.ASSETS.fetch(req);
    const from = req.headers.get('sec-fetch-site');
    if (from && from !== 'same-origin') return json({ error: 'origin' }, 403);
    const text = await req.text();
    if (text.length > 5000) return json({ error: 'too_big' }, 413);
    if (path === '/.netlify/functions/grade') {
      let b; try { b = JSON.parse(text) || {}; } catch { return json({ error: 'bad_request' }, 400); }
      const site = clip(b.site, 300);
      if (!site) return json({ error: 'missing' }, 400);
      const [audit, profile] = await Promise.all([auditSite(site), readProfile(site)]);
      delete audit.page;
      return json(audit.ok ? { audit, profile } : { audit });
    }
    if (path === '/.netlify/functions/page') {
      let b; try { b = JSON.parse(text) || {}; } catch { return json({ error: 'bad_request' }, 400); }
      return json(await pageFacts(b.url));
    }
    if (path === '/.netlify/functions/ai') {
      try { const r = await send(path, text, 'application/json', 25000); return new Response(await r.text(), { status: r.status, headers: { 'content-type': 'application/json' } }); }
      catch { return json({ error: 'ai_error' }); }
    }
    if (path === '/') {
      if (new URLSearchParams(text).get('form-name') !== 'aeo-leads') return json({ error: 'bad_request' }, 400);
      try { const r = await send('/', text, 'application/x-www-form-urlencoded', 10000); return json({ ok: r.ok }, r.ok ? 200 : 502); } catch { return json({ ok: false }, 502); }
    }
    return json({ error: 'not_found' }, 404);
  }
};
"""
assert 'process.env' not in worker and worker.count('export default') == 1
(out / '_worker.js').write_text(worker, encoding='utf-8')
(out / 'index.html').write_text((root / 'index.html').read_text(encoding='utf-8'), encoding='utf-8')
with zipfile.ZipFile(out / '2xai-aeo-grader.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    for f in ('index.html', '_worker.js'): z.write(out / f, f)
