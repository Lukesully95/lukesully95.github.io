// 2x AI AEO Grader: AI visibility check (shown beside the grade, not part of it).
// Gemini answers customer questions WITHOUT knowing which business is being checked; we then look for the business in its answers.
const clip = (v, n) => String(v ?? '').trim().slice(0, n);
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json' } });

export default async (req) => {
  if (req.method !== 'POST') return json({ error: 'method' }, 405);
  let b; try { b = await req.json(); } catch { return json({ error: 'bad_request' }, 400); }
  const name = clip(b.name, 80), cat = clip(b.category, 80), city = clip(b.location, 80);
  if (!name || !cat) return json({ error: 'missing' }, 400);
  try { return json(await check(name, cat, city, b.set === 2 ? 2 : 1)); } catch (e) { return json({ error: String(e.message || e) }); }
};

// ---- Gemini helpers ----
const MODELS = () => [process.env.GEMINI_MODEL, 'gemini-flash-lite-latest', 'gemini-2.5-flash-lite', 'gemini-flash-latest', 'gemini-2.5-flash'].filter(Boolean);
function getKey() {
  const raw = String(process.env.GEMINI_API_KEY || '');
  const m = raw.match(/AQ\.[A-Za-z0-9_\-]+|AIza[0-9A-Za-z_\-]{35}/);
  return m ? m[0] : raw.trim().replace(/^['"]|['"]$/g, '');
}
async function gemini(prompt, temperature = 0.3) {
  const key = getKey();
  if (!key) throw new Error('no_key');
  let last;
  for (const model of MODELS()) {
    const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
      method: 'POST', headers: { 'content-type': 'application/json', 'x-goog-api-key': key },
      body: JSON.stringify({ contents: [{ role: 'user', parts: [{ text: prompt }] }], generationConfig: { responseMimeType: 'application/json', temperature } }),
      signal: AbortSignal.timeout(8000)
    });
    if (r.ok) {
      const d = await r.json();
      const t = (d.candidates?.[0]?.content?.parts || []).map(p => p.text || '').join('');
      const m = t.match(/\{[\s\S]*\}/); if (!m) throw new Error('parse');
      return JSON.parse(m[0]);
    }
    let why = ''; try { const e = await r.json(); why = (e.error?.details?.find(x => x.reason)?.reason || e.error?.status || '') + ''; } catch {}
    last = new Error(r.status === 429 ? 'rate_limited' : 'ai_error_' + r.status + (why ? '_' + why : ''));
    if (![404, 500, 503].includes(r.status)) throw last;
  }
  throw last;
}


const norm = t => String(t || '').normalize('NFD').replace(/[\u0300-\u036f'’]/g, '').toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9 ]/g, ' ')
  .replace(/\b(the|inc|llc|co|corp|company|group|ltd|restaurant|cafe|hq|official)\b/g, ' ').replace(/\s+/g, ' ').trim();
function sameBiz(a, b) {
  const x = norm(a), y = norm(b);
  if (!x || !y) return false;
  if (x === y) return true;
  // One name inside the other, on whole words ("tatte" / "tatte bakery"), or the same name spaced differently.
  if (` ${x} `.includes(` ${y} `) || ` ${y} `.includes(` ${x} `)) return true;
  if (x.replace(/ /g, '') === y.replace(/ /g, '')) return true;
  // Long names may differ by one word; short ones ("Water Street Kitchen" / "Main Street Kitchen") may not.
  const xs = x.split(' ').filter(w => w !== 'and'), ys = y.split(' ').filter(w => w !== 'and');
  const shared = xs.filter(w => ys.includes(w)).length, longest = Math.max(xs.length, ys.length);
  return longest >= 4 && shared >= longest - 1;
}

// The page asks for two sets of 5, side by side, so 10 questions still finish inside the time limit.
const ANGLES = {
  1: 'Make these the broad questions most people start with: the best or top options, the most trusted, who to pick first, good value.',
  2: 'Make these specific: a particular need, occasion, budget, type of customer, or situation. Do not ask a plain "what is the best" question.'
};

async function check(name, cat, city, set) {
  const local = !!city;
  const d = await gemini(`You are a helpful AI assistant answering customers.
What they want: ${cat}
${local ? `Where they are: ${city}` : 'Location: not relevant (online, national or software business)'}

1. Write 5 realistic, different questions a customer would ask an AI assistant when looking for ${cat}${local ? ` in or near ${city}` : ''}.
   If "${cat}" is software, an app, a platform or a tool, ask about the best tools or platforms for that job, not agencies or local shops.
   ${ANGLES[set]}
2. Answer each the way you normally would, recommending up to 5 specific real businesses or products in order, best first.
Only name businesses or products you actually know exist. Never invent names.

Return ONLY JSON: {"prompts":[{"q":"...","top":["...","..."]}]}`, 0.4);
  if (!Array.isArray(d.prompts) || !d.prompts.length) throw new Error('parse');
  const prompts = d.prompts.slice(0, 5).map(p => {
    const top = (Array.isArray(p.top) ? p.top : []).slice(0, 5).map(t => clip(t, 80));
    const i = top.findIndex(t => sameBiz(t, name));
    return { q: clip(p.q, 200), top, mentioned: i >= 0, position: i >= 0 ? i + 1 : null };
  });
  return { prompts, hits: prompts.filter(p => p.mentioned).length };
}
