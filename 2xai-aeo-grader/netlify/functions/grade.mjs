// 2x AI AEO Grader: website audit.
// The score comes only from measurable checks on the site itself (same site in, same score out).
// It also asks Gemini (free key in GEMINI_API_KEY) to read what the business is, for the separate AI check.
const clip = (v, n) => String(v ?? '').trim().slice(0, n);
const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json' } });
const decode = t => String(t || '').replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n)).replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCharCode(parseInt(n, 16)))
  .replace(/&amp;/g, '&').replace(/&quot;/g, '"').replace(/&apos;|&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&nbsp;/g, ' ');
const UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 2xAI-AEO-Grader';

export default async (req) => {
  if (req.method !== 'POST') return json({ error: 'method' }, 405);
  let b; try { b = await req.json(); } catch { return json({ error: 'bad_request' }, 400); }
  const site = clip(b.site, 300);
  if (!site) return json({ error: 'missing' }, 400);
  const audit = await auditSite(site);
  if (!audit.ok) return json({ audit });
  // Netlify functions stop at 10s, so the profile read gets a short leash.
  const profile = await Promise.race([readProfile(audit.page).catch(() => null), new Promise(r => setTimeout(() => r(null), 3500))]);
  delete audit.page;
  return json({ audit, profile });
};

function toUrl(site) {
  let u; try { u = new URL(/^https?:\/\//i.test(site) ? site : 'https://' + site); } catch { return null; }
  if (!/^https?:$/.test(u.protocol) || !u.hostname.includes('.') ||
      /^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.|172\.(1[6-9]|2\d|3[01])\.)/.test(u.hostname)) return null;
  return u;
}

async function get(url, ms = 6000) {
  const t0 = Date.now();
  try {
    const r = await fetch(url, { redirect: 'follow', headers: { 'user-agent': UA, accept: 'text/html,application/xhtml+xml,text/plain,application/xml;q=0.9,*/*;q=0.8' }, signal: AbortSignal.timeout(ms) });
    const text = r.ok ? (await r.text()).slice(0, 2000000) : '';
    return { ok: r.ok, status: r.status, url: r.url, type: r.headers.get('content-type') || '', text, ms: Date.now() - t0 };
  } catch { return { ok: false, status: 0, text: '', type: '', ms: Date.now() - t0 }; }
}

const AI_BOTS = ['GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'ClaudeBot', 'PerplexityBot', 'Google-Extended'];

// Is bot fully blocked from the site root by robots.txt?
function robotsBlocks(robots, bot) {
  const groups = []; let cur = null;
  for (const raw of robots.split(/\r?\n/)) {
    const line = raw.replace(/#.*/, '').trim(); if (!line) continue;
    const [k, ...rest] = line.split(':'); const key = k.trim().toLowerCase(); const val = rest.join(':').trim();
    if (key === 'user-agent') { if (!cur || cur.rules.length) { cur = { agents: [], rules: [] }; groups.push(cur); } cur.agents.push(val.toLowerCase()); }
    else if ((key === 'disallow' || key === 'allow') && cur) cur.rules.push({ key, val });
  }
  const b = bot.toLowerCase();
  let g = groups.filter(x => x.agents.some(a => a !== '*' && b.includes(a)));
  if (!g.length) g = groups.filter(x => x.agents.includes('*'));
  const rules = g.flatMap(x => x.rules);
  const disallowAll = rules.some(r => r.key === 'disallow' && r.val === '/');
  const allowRoot = rules.some(r => r.key === 'allow' && (r.val === '/' || r.val === '/$'));
  return disallowAll && !allowRoot;
}

async function auditSite(site) {
  const u = toUrl(site);
  if (!u) return { ok: false, reason: 'bad_url' };
  const origin = u.origin;
  const [home, robots, llms, sitemap] = await Promise.all([
    get(u.href, 6000), get(origin + '/robots.txt', 4000), get(origin + '/llms.txt', 4000), get(origin + '/sitemap.xml', 4000)
  ]);
  if (!home.ok || !/html/i.test(home.type || 'text/html')) return { ok: false, reason: home.status ? 'status_' + home.status : 'unreachable' };

  const html = home.text, low = html.toLowerCase();
  const body = html.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<noscript[\s\S]*?<\/noscript>|<svg[\s\S]*?<\/svg>/gi, ' ');
  const text = body.replace(/<[^>]+>/g, ' ').replace(/&[a-z#0-9]+;/gi, ' ').replace(/\s+/g, ' ').trim();
  const words = text ? text.split(' ').filter(w => /[a-z]/i.test(w)).length : 0;
  const metas = [...html.matchAll(/<meta\b[^>]*>/gi)].map(m => m[0]);
  const metaVal = (re) => { const t = metas.find(m => re.test(m)); const c = t && t.match(/content\s*=\s*("([^"]*)"|'([^']*)')/i); return c ? decode(c[2] ?? c[3] ?? '').trim() : ''; };
  const title = decode(((html.match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || '')).replace(/\s+/g, ' ').trim();
  const desc = metaVal(/name\s*=\s*["']?description["'\s>]/i);
  const ogTitle = metaVal(/property\s*=\s*["']?og:title/i), ogDesc = metaVal(/property\s*=\s*["']?og:description/i), ogSite = metaVal(/property\s*=\s*["']?og:site_name/i);
  const heads = [...body.matchAll(/<h([1-4])\b[^>]*>([\s\S]*?)<\/h\1>/gi)].map(m => ({ lvl: +m[1], text: decode(m[2].replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim() })).filter(h => h.text);
  const h1 = heads.filter(h => h.lvl === 1), sub = heads.filter(h => h.lvl > 1);
  const qHeads = heads.filter(h => /\?\s*$/.test(h.text)).length + ((low.match(/<summary\b[^>]*>[^<]*\?/g) || []).length);
  const ld = [...html.matchAll(/<script[^>]+application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi)].map(m => m[1]).join(' ');
  const types = [...ld.matchAll(/"@type"\s*:\s*(\[[^\]]*\]|"[^"]+")/g)].flatMap(m => m[1].replace(/[\[\]"]/g, '').split(',').map(s => s.trim())).filter(Boolean);
  const microdata = /itemtype\s*=\s*["'][^"']*schema\.org/i.test(html);
  const orgTypes = /^(Organization|Corporation|LocalBusiness|ProfessionalService|FinancialService|Restaurant|FoodEstablishment|Store|MedicalBusiness|LegalService|HomeAndConstructionBusiness|AutomotiveBusiness|HealthAndBeautyBusiness|LodgingBusiness|SportsActivityLocation|EducationalOrganization|NGO|SoftwareApplication|WebApplication|Product|Brand|Dentist|Physician|Attorney|Hotel|.*Business)$/;
  const hasOrg = types.some(t => orgTypes.test(t));
  const hasFaqSchema = types.some(t => /^(FAQPage|QAPage|HowTo)$/.test(t));
  const linkHrefs = [...html.matchAll(/<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)].map(m => (m[1] + ' ' + m[2].replace(/<[^>]+>/g, ' ')).toLowerCase());
  const hasAbout = linkHrefs.some(l => /about|our[- ]story|who[- ]we[- ]are|team/.test(l));
  const hasContact = linkHrefs.some(l => /contact|tel:|mailto:|get[- ]in[- ]touch|book|locations?/.test(l)) || /\(\d{3}\)\s?\d{3}-\d{4}|\b\d{3}[-.]\d{3}[-.]\d{4}\b/.test(text);
  const hasFaqText = /\bfaqs?\b|frequently asked/i.test(text) || linkHrefs.some(l => /faq/.test(l));

  // robots / sitemap / llms
  const robotsTxt = robots.ok && !/html/i.test(robots.type) ? robots.text : '';
  const blocked = AI_BOTS.filter(bot => robotsTxt && robotsBlocks(robotsTxt, bot));
  const sitemapInRobots = /^\s*sitemap\s*:/im.test(robotsTxt);
  const hasSitemap = (sitemap.ok && /<(urlset|sitemapindex)\b/i.test(sitemap.text)) || sitemapInRobots;
  const hasLlms = llms.ok && !/html/i.test(llms.type) && llms.text.trim().length > 20 && !/<html/i.test(llms.text);

  const C = [];
  const add = (group, id, label, max, frac, fix, detail) => C.push({ group, id, label, max, pts: Math.round(max * Math.max(0, Math.min(1, frac)) * 10) / 10, ok: frac >= 1, fix, detail });

  add('AI crawler access', 'ai_bots', 'AI crawlers allowed in robots.txt', 15, (AI_BOTS.length - blocked.length) / AI_BOTS.length,
    `Your robots.txt blocks ${blocked.join(', ')}. Those are the crawlers ChatGPT, Claude, Perplexity and Google's AI use to read your site. Unblock them or AI can't learn about you.`,
    blocked.length ? `Blocked: ${blocked.join(', ')}` : 'All major AI crawlers allowed');
  add('AI crawler access', 'sitemap', 'Sitemap', 5, hasSitemap ? 1 : 0, 'Add a sitemap.xml (and list it in robots.txt) so crawlers can find every page.');
  add('AI crawler access', 'llms', 'llms.txt file', 5, hasLlms ? 1 : 0, 'Add an llms.txt file: a short plain-text summary of who you are and your key pages, written for AI.');

  add('Structured data', 'schema', 'Structured data (schema)', 10, ld || microdata ? 1 : 0, 'Add schema.org structured data (JSON-LD) so AI can read your business facts without guessing.');
  add('Structured data', 'schema_org', 'Business type in schema', 5, hasOrg ? 1 : 0, 'Mark up your business with Organization or LocalBusiness schema: name, address, phone, hours, services.',
    types.length ? `Found: ${[...new Set(types)].slice(0, 6).join(', ')}` : '');
  add('Structured data', 'schema_faq', 'FAQ schema', 5, hasFaqSchema ? 1 : 0, 'Add FAQPage schema to your FAQ content so AI can lift your answers directly.');

  add('Answer-ready content', 'depth', 'Enough readable text', 10, words / 500,
    words < 150 ? 'AI crawlers found almost no readable text on your homepage, usually because it only appears after JavaScript runs. Put your key content in the page HTML.' : 'Add more plain text to your homepage: what you do, who for, where, prices, and why you. Aim for 500+ words.',
    `${words} words readable`);
  add('Answer-ready content', 'questions', 'Question-style headings / FAQ', 10, qHeads >= 2 ? 1 : (qHeads === 1 || hasFaqText) ? 0.5 : 0,
    'Add an FAQ section with real customer questions as headings ("How much does X cost?") and short direct answers. This is the format AI quotes most.');
  add('Answer-ready content', 'headings', 'Clear heading structure', 5, (h1.length >= 1 ? 0.5 : 0) + (sub.length >= 3 ? 0.5 : 0),
    'Use one clear H1 that says what you do, plus H2/H3 sections for each topic, so AI can follow the page.', `${h1.length} H1, ${sub.length} subheadings`);
  add('Answer-ready content', 'trust', 'About and contact info', 5, (hasAbout ? 0.5 : 0) + (hasContact ? 0.5 : 0),
    'Link to an About page and show clear contact details (phone, address, booking). AI trusts businesses it can verify.');

  add('Technical basics', 'https', 'Secure (https)', 5, (home.url || u.href).startsWith('https://') ? 1 : 0, 'Move your site to https.');
  add('Technical basics', 'title', 'Page title', 5, title.length >= 10 && title.length <= 70 ? 1 : title ? 0.5 : 0,
    'Write a homepage title of 10 to 70 characters that says what you do and where.', title ? `"${clip(title, 70)}"` : 'Missing');
  add('Technical basics', 'desc', 'Meta description', 5, desc.length >= 50 && desc.length <= 170 ? 1 : desc ? 0.5 : 0,
    'Add a meta description of 50 to 170 characters: one plain sentence on what you do, where, and for whom. AI often quotes it.', desc ? `${desc.length} characters` : 'Missing');
  add('Technical basics', 'og', 'Social preview tags', 5, (ogTitle ? 0.5 : 0) + (ogDesc ? 0.5 : 0), 'Add Open Graph tags (og:title, og:description) so your pages preview cleanly wherever they are shared or cited.');
  add('Technical basics', 'speed', 'Loads quickly', 5, home.ms <= 2500 ? 1 : home.ms <= 5000 ? 0.5 : 0, 'Speed up your homepage. Slow pages get crawled less.', `${(home.ms / 1000).toFixed(1)}s`);

  const score = Math.round(C.reduce((a, c) => a + c.pts, 0));
  return {
    ok: true, url: home.url || u.href, score, checks: C,
    page: { title, desc, ogSite, h1: h1.map(h => h.text).slice(0, 2), text: text.slice(0, 2500), host: u.hostname.replace(/^www\./, '') }
  };
}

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

async function readProfile(page) {
  const fallbackName = clip((page.ogSite || page.title.split(/\s[|\-–—:]\s/)[0] || page.host), 60);
  const p = await gemini(`Read this homepage and say what the business is. Use only what the page says.
Site: ${page.host}
Title: ${page.title}
Description: ${page.desc}
Main heading: ${page.h1.join(' / ')}
Text: ${page.text.slice(0, 1800)}

Return ONLY JSON: {"name":"business or brand name","category":"the plain, generic type of business a customer would search for, 1 to 4 words, with no brand-specific adjectives or slogans, e.g. 'pizza restaurant', 'CRM software', 'family office', 'dentist'","location":"the city (and state or country) if the page clearly says they serve a specific local area, e.g. 'New York, NY'; otherwise an empty string. No neighborhoods or street names."}`, 0.1);
  return { name: clip(p.name || fallbackName, 60), category: clip(p.category, 60), location: clip(p.location, 60) };
}
