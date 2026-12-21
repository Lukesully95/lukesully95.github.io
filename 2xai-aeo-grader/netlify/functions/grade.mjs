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

async function askAI({ name, city, cat, site }) {
  const prompt = `You are auditing how AI assistants (ChatGPT, Gemini, Perplexity) answer local customers.
Business: ${name}
Category: ${cat}
Area: ${city}
Website: ${site || 'not given'}

1. Write 5 realistic questions a customer in ${city} would ask an AI assistant when looking for a ${cat}. Do not name the business.
2. Answer each the way a helpful AI assistant would from what you know, recommending specific real businesses in order (up to 5).
3. For each, say whether "${name}" appears in that answer and at what position.
Be honest: if this business would not normally come up, mentioned is false. Never invent businesses.

Return ONLY JSON, no other text:
{"prompts":[{"q":"...","top":["..."],"mentioned":false,"position":null}],"sentiment":"positive|neutral|negative|unknown","summary":"two plain sentences on how AI sees this business and its competition"}`;
  const parse = t => { const m = String(t).match(/\{[\s\S]*\}/); if (!m) throw new Error('parse'); const d = JSON.parse(m[0]); if (!Array.isArray(d.prompts) || !d.prompts.length) throw new Error('parse'); return d; };
  // Free tier: no Google Search grounding, so ask once in JSON mode (one call per grade).
  const out = await gemini({ contents: [{ role: 'user', parts: [{ text: prompt }] }], generationConfig: { responseMimeType: 'application/json', temperature: 0.4 } });
  let data;
  try { data = parse(out.text); } catch { const again = await gemini({ contents: [{ role: 'user', parts: [{ text: prompt }] }], generationConfig: { responseMimeType: 'application/json', temperature: 0.2 } }); data = parse(again.text); }
  const searched = false;
  data.prompts = (Array.isArray(data.prompts) ? data.prompts : []).slice(0, 6).map(p => ({
    q: clip(p.q, 200), top: (Array.isArray(p.top) ? p.top : []).slice(0, 5).map(t => clip(t, 80)),
    mentioned: !!p.mentioned, position: Number.isFinite(+p.position) && p.mentioned ? +p.position : null
  }));
  data.sources = out.sources.slice(0, 6);
  data.searched = searched && out.sources.length > 0;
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
