// 2x AI AEO Grader: live check. Asks Gemini customer-style questions and checks the business's website.
// Needs env var GEMINI_API_KEY (free key from aistudio.google.com). Optional GEMINI_MODEL.
const clip = (v, n) => String(v ?? '').trim().slice(0, n);
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json' } });

export default async (req) => {
  if (req.method !== 'POST') return json({ error: 'method' }, 405);
  let b; try { b = await req.json(); } catch { return json({ error: 'bad_request' }, 400); }
  const info = { name: clip(b.name, 80), city: clip(b.city, 80), cat: clip(b.cat, 80), site: clip(b.site, 200) };
  if (!info.name || !info.city || !info.cat) return json({ error: 'missing' }, 400);
  const [ai, web] = await Promise.all([askAI(info).catch(e => ({ error: String(e.message || e) })), checkSite(info).catch(() => null)]);
  return json({ ai, web });
};

const MODELS = () => [process.env.GEMINI_MODEL, 'gemini-flash-lite-latest', 'gemini-2.5-flash-lite', 'gemini-flash-latest', 'gemini-2.5-flash'].filter(Boolean);
// Pull the key out even if extra text (quotes, spaces, a pasted code sample) came with it.
function getKey() {
  const raw = String(process.env.GEMINI_API_KEY || '');
  const m = raw.match(/AQ\.[A-Za-z0-9_\-]+|AIza[0-9A-Za-z_\-]{35}/);
  return m ? m[0] : raw.trim().replace(/^['"]|['"]$/g, '');
}
async function gemini(body) {
  const key = getKey();
  if (!key) throw new Error('no_key');
  let last;
  for (const model of MODELS()) {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': key }, body: JSON.stringify(body),
      signal: AbortSignal.timeout(22000)
    });
    if (r.ok) {
      const d = await r.json();
      const text = (d.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join('');
      const sources = (d.candidates?.[0]?.groundingMetadata?.groundingChunks || []).map(c => c.web).filter(Boolean).map(w => ({ title: w.title, url: w.uri }));
      return { text, sources };
    }
    let why = ''; try { const e = await r.json(); why = (e.error?.details?.find(x => x.reason)?.reason || e.error?.status || '') + ''; } catch {}
    last = new Error(r.status === 429 ? 'rate_limited' : 'ai_error_' + r.status + (why ? '_' + why : ''));
    if (![404, 500, 503].includes(r.status)) throw last; // model missing or overloaded: try the next one
  }
  throw last;
}

// Blind check: the AI never sees which business is being graded. We look for it in the answers ourselves.
const norm = t => String(t || '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9 ]/g, ' ')
  .replace(/\b(the|inc|llc|co|corp|company|group|ltd|restaurant|cafe)\b/g, ' ').replace(/\s+/g, ' ').trim();
function sameBiz(a, b) {
  const x = norm(a), y = norm(b);
  if (!x || !y) return false;
  if (x === y || x.includes(y) || y.includes(x)) return true;
  const xc = x.replace(/ /g, ''), yc = y.replace(/ /g, '');
  if (xc.length > 3 && yc.length > 3 && (xc.includes(yc) || yc.includes(xc))) return true;
  const xs = x.split(' '), ys = new Set(y.split(' '));
  const common = xs.filter(w => w.length > 2 && ys.has(w)).length;
  return common >= Math.max(2, Math.ceil(xs.length * 0.6));
}
async function askAI({ name, city, cat }) {
  const prompt = `You are a helpful AI assistant answering local customers.
Category: ${cat}
Area: ${city}

1. Write 5 realistic, different questions a customer in ${city} would ask an AI assistant when looking for a ${cat}.
2. Answer each the way you normally would, recommending up to 5 specific real businesses or providers in order, best first.
Only name businesses you actually know exist. Never invent names.

Return ONLY JSON:
{"prompts":[{"q":"...","top":["...","..."]}]}`;
  const parse = t => { const m = String(t).match(/\{[\s\S]*\}/); if (!m) throw new Error('parse'); const d = JSON.parse(m[0]); if (!Array.isArray(d.prompts) || !d.prompts.length) throw new Error('parse'); return d; };
  const cfg = t => ({ contents: [{ role: 'user', parts: [{ text: prompt }] }], generationConfig: { responseMimeType: 'application/json', temperature: t } });
  const out = await gemini(cfg(0.4));
  let data;
  try { data = parse(out.text); } catch { data = parse((await gemini(cfg(0.2))).text); }
  data.prompts = data.prompts.slice(0, 6).map(p => {
    const top = (Array.isArray(p.top) ? p.top : []).slice(0, 5).map(t => clip(t, 80));
    const i = top.findIndex(t => sameBiz(t, name));
    return { q: clip(p.q, 200), top, mentioned: i >= 0, position: i >= 0 ? i + 1 : null };
  });
  const hits = data.prompts.filter(p => p.mentioned).length;
  data.sentiment = hits ? 'positive' : 'unknown';
  data.summary = hits
    ? `AI recommended ${name} in ${hits} of ${data.prompts.length} answers about ${cat} in ${city}.`
    : `AI didn't recommend ${name} in any of ${data.prompts.length} answers about ${cat} in ${city}.`;
  data.sources = [];
  data.searched = false;
  return data;
}

async function checkSite({ site, city }) {
  if (!site) return null;
  let url = site.startsWith('http') ? site : 'https://' + site;
  let u; try { u = new URL(url); } catch { return { ok: false, reason: 'bad_url' }; }
  if (!/^https?:$/.test(u.protocol) || /^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(u.hostname) || !u.hostname.includes('.')) return { ok: false, reason: 'bad_url' };
  let r;
  try { r = await fetch(u, { redirect: 'follow', headers: { 'user-agent': 'Mozilla/5.0 (2x AI AEO Grader)' }, signal: AbortSignal.timeout(9000) }); }
  catch { return { ok: false, reason: 'unreachable' }; }
  if (!r.ok) return { ok: false, reason: 'status_' + r.status };
  const html = (await r.text()).slice(0, 1500000);
  const low = html.toLowerCase();
  const text = low.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<[^>]+>/g, ' ');
  const ld = [...html.matchAll(/<script[^>]+application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi)].map(x => x[1]).join(' ');
  const cityWord = (city || '').toLowerCase().split(/[,\s]+/).find(w => w.length > 3);
  return {
    ok: true,
    checks: {
      https: r.url.startsWith('https://'),
      title: /<title>[^<]{5,}<\/title>/i.test(html),
      description: [...html.matchAll(/<meta\b[^>]*>/gi)].some(t => /(name|property)\s*=\s*["']?(description|og:description)["'\s>]/i.test(t[0]) && /content\s*=\s*("[^"]{30,}"|'[^']{30,}')/i.test(t[0])),
      schema: /"@type"\s*:\s*"[^"]*(LocalBusiness|Restaurant|Organization|Store|Service|Dentist|Physician|Attorney|Hotel)/i.test(ld) || /itemtype=["'][^"']*schema\.org/i.test(html),
      faq: /faqpage/i.test(ld) || /href=["'][^"']*faq/i.test(low) || /frequently asked|\bfaqs?\b/.test(text),
      location: cityWord ? text.includes(cityWord) : true
    }
  };
}
