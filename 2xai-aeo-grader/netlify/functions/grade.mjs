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
    return { ok: r.ok, status: r.status, url: r.url, type: r.headers.get('content-type') || '', xrobots: r.headers.get('x-robots-tag') || '', text, ms: Date.now() - t0 };
  } catch { return { ok: false, status: 0, text: '', type: '', ms: Date.now() - t0 }; }
}

// Search bots decide whether AI can find and cite the site today. Training bots matter less.
const SEARCH_BOTS = ['Googlebot', 'Bingbot', 'OAI-SearchBot', 'ChatGPT-User', 'PerplexityBot', 'Claude-SearchBot'];
const TRAIN_BOTS = ['GPTBot', 'ClaudeBot', 'Google-Extended'];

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
  let g = groups.filter(x => x.agents.some(a => a.split('/')[0].trim() === b));
  if (!g.length) g = groups.filter(x => x.agents.includes('*'));
  const rules = g.flatMap(x => x.rules);
  const disallowAll = rules.some(r => r.key === 'disallow' && (r.val === '/' || r.val === '/*'));
  const allowRoot = rules.some(r => r.key === 'allow' && (r.val === '/' || r.val === '/$' || r.val === '/*'));
  return disallowAll && !allowRoot;
}

// schema.org types that name a business, organization or product but don't end in an obvious word.
const ORG_TYPES = new Set(('Organization Corporation LocalBusiness Restaurant FoodEstablishment Bakery BarOrPub Brewery CafeOrCoffeeShop Distillery FastFoodRestaurant IceCreamShop Winery '
  + 'Hotel Motel Hostel Resort BedAndBreakfast Campground VacationRental Dentist Physician Hospital MedicalClinic Pharmacy Optician VeterinaryCare Attorney Notary AccountingService InsuranceAgency RealEstateAgent TravelAgency EmploymentAgency '
  + 'Electrician GeneralContractor HVACBusiness HousePainter Locksmith MovingCompany Plumber RoofingContractor AutoRepair AutoDealer AutoBodyShop AutoRental AutoWash GasStation '
  + 'BeautySalon DaySpa HairSalon NailSalon TattooParlor HealthClub ExerciseGym GolfCourse BowlingAlley SkiResort SportsClub StadiumOrArena TennisComplex SportsActivityLocation '
  + 'ArtGallery Casino ComedyClub NightClub MovieTheater AmusementPark Museum Library ChildCare SelfStorage ShoppingCenter Florist BankOrCreditUnion AutomatedTeller '
  + 'School Preschool ElementarySchool MiddleSchool HighSchool CollegeOrUniversity EducationalOrganization NGO Airline Project ResearchOrganization Church PlaceOfWorship '
  + 'SoftwareApplication WebApplication MobileApplication Product Brand Person ProfilePage').split(' '));

// Everything AI could read from one page.
function parsePage(r) {
  const html = r.text, low = html.toLowerCase();
  const body = html.replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>|<noscript[\s\S]*?<\/noscript>|<svg[\s\S]*?<\/svg>/gi, ' ');
  const text = body.replace(/<[^>]+>/g, ' ').replace(/&[a-z#0-9]+;/gi, ' ').replace(/\s+/g, ' ').trim();
  const words = text ? text.split(' ').filter(w => /\p{L}/u.test(w)).length : 0;
  const metas = [...html.matchAll(/<meta\b[^>]*>/gi)].map(m => m[0]);
  const metaVal = (re) => { const t = metas.find(m => re.test(m)); const c = t && t.match(/content\s*=\s*("([^"]*)"|'([^']*)')/i); return c ? decode(c[2] ?? c[3] ?? '').trim() : ''; };
  const title = decode(((html.match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || '')).replace(/\s+/g, ' ').trim();
  const desc = metaVal(/name\s*=\s*["']?description["'\s>]/i);
  const ogSite = metaVal(/property\s*=\s*["']?og:site_name/i);
  const robotsMeta = metas.filter(m => /name\s*=\s*["']?(robots|googlebot)["'\s>]/i.test(m)).join(' ') + ' ' + r.xrobots;
  const noindex = /\b(noindex|none)\b/i.test(robotsMeta), nosnippet = /\bnosnippet\b|max-snippet\s*:\s*0\b/i.test(robotsMeta);
  const heads = [...body.matchAll(/<h([1-4])\b[^>]*>([\s\S]*?)<\/h\1>/gi)].map(m => ({ lvl: +m[1], text: decode(m[2].replace(/<img\b[^>]*\balt\s*=\s*["']([^"']+)["'][^>]*>/gi, ' $1 ').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ').trim() })).filter(h => h.text);
  const h1 = heads.filter(h => h.lvl === 1), sub = heads.filter(h => h.lvl > 1);
  const qHeads = heads.filter(h => /\?\s*$/.test(h.text)).length + ((low.match(/<summary\b[^>]*>[^<]*\?/g) || []).length);
  const ld = [...html.matchAll(/<script[^>]+application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi)].map(m => m[1]).join(' ');
  const types = [...ld.matchAll(/"@type"\s*:\s*(\[[^\]]*\]|"[^"]+")/g)].flatMap(m => m[1].replace(/[\[\]"]/g, '').split(',').map(s => s.trim())).filter(Boolean);
  types.push(...[...html.matchAll(/itemtype\s*=\s*["']https?:\/\/schema\.org\/([A-Za-z]+)/gi)].map(m => m[1]));
  const hasOrg = types.some(t => ORG_TYPES.has(t.replace(/^(https?:\/\/schema\.org\/|schema:)/, '')) || /(Business|Organization|Store|Shop|Restaurant|Service)$/.test(t));
  const linkHrefs = [...html.matchAll(/<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi)].map(m => (m[1] + ' ' + m[2].replace(/<[^>]+>/g, ' ')).toLowerCase());
  const hasAbout = linkHrefs.some(l => /about|our[- ]story|who[- ]we[- ]are|\bteam\b|founder/.test(l));
  const hasContact = linkHrefs.some(l => /contact|tel:|mailto:|get[- ]in[- ]touch|\bbook(ing)?s?\b|locations?|directions/.test(l)) || /\(\d{3}\)\s?\d{3}-\d{4}|\b\d{3}[-.]\d{3}[-.]\d{4}\b/.test(text);
  const hasFaqText = /\bfaqs?\b|frequently asked/i.test(text) || linkHrefs.some(l => /faq/.test(l));
  return { html, title, desc, ogSite, noindex, nosnippet, h1, sub, qHeads, types, hasOrg, hasAbout, hasContact, hasFaqText, words, text };
}

// Up to 9 more pages worth reading: the ones that tell customers (and AI) about the business come first.
const SKIP = /\.(pdf|jpe?g|png|gif|svg|webp|zip|mp4|mp3|docx?|xlsx?|css|js|xml|json|ico)$|\/(cart|checkout|login|log-in|signin|sign-in|signup|sign-up|register|account|my-account|search|privacy[^/]*|terms[^/]*|cookies?[^/]*|legal|wp-admin|wp-login|wp-json|cdn-cgi|feed|tag|author)(\/|\.|$)/i;
const BEST = [/about|our-story|who-we-are/i, /faq|questions/i, /contact|locations?|visit|hours/i, /services?|menu|pricing|plans|products?|shop|solutions|features|what-we-do|programs?/i, /team|reviews|testimonials|case-stud|customers/i];
const bare = h => h.toLowerCase().replace(/^www\./, '');
function pickPages(html, baseUrl, sitemapXml) {
  const base = new URL(baseUrl), seen = new Set(['/', base.pathname.replace(/\/+$/, '') || '/']), out = [];
  const take = href => {
    let u; try { u = new URL(decode(href), base); } catch { return; }
    if (!/^https?:$/.test(u.protocol) || bare(u.hostname) !== bare(base.hostname) || (u.search && !/^\?page_id=/.test(u.search))) return;
    const key = u.pathname.replace(/\/+$/, '') + u.search;
    if (!key || seen.has(key) || SKIP.test(u.pathname)) return;
    seen.add(key); const r = BEST.findIndex(b => b.test(u.pathname));
    out.push({ url: u.origin + u.pathname + u.search, rank: (r < 0 ? 9 : r) + Math.min(4, u.pathname.split('/').filter(Boolean).length - 1) * 3, n: out.length });
  };
  let looked = 0;
  for (const m of html.matchAll(/<a\b[^>]*href\s*=\s*["']([^"'#]+)/gi)) { if (out.length > 150 || looked++ > 600) break; take(m[1]); }
  if (out.length < 9 && /<urlset\b/i.test(sitemapXml || '')) for (const m of sitemapXml.matchAll(/<loc>\s*([^<\s]+)\s*<\/loc>/gi)) { if (out.length > 60) break; take(m[1]); }
  return out.sort((a, b) => a.rank - b.rank || a.n - b.n).slice(0, 9).map(x => x.url);
}

// Short facts about one more page of the same site.
export async function pageFacts(url) {
  const u = toUrl(clip(url, 600)); if (!u) return { ok: false, reason: 'bad_url' };
  const r = await get(u.href, 6000), path = u.pathname + u.search;
  if (!r.ok || !/html/i.test(r.type || 'text/html') || (r.url && bare(new URL(r.url).hostname) !== bare(u.hostname))) return { ok: false, path, status: r.status };
  const p = parsePage(r);
  return { ok: true, path, words: p.words, title: clip(p.title, 90), desc: p.desc.length, noindex: p.noindex, h1: p.h1.length, q: p.qHeads, types: [...new Set(p.types)].slice(0, 8), org: p.hasOrg, contact: p.hasContact };
}

async function auditSite(site) {
  const u = toUrl(site);
  if (!u) return { ok: false, reason: 'bad_url' };
  const origin = u.origin;
  const [home, robots, sitemap] = await Promise.all([
    get(u.href, 6000), get(origin + '/robots.txt', 4000), get(origin + '/sitemap.xml', 4000)
  ]);
  if (!home.ok || !/html/i.test(home.type || 'text/html')) return { ok: false, reason: home.status ? 'status_' + home.status : 'unreachable' };

  const { html, title, desc, ogSite, noindex, nosnippet, h1, sub, qHeads, types, hasOrg, hasAbout, hasContact, hasFaqText, words, text } = parsePage(home);

  // robots / sitemap / llms
  const robotsTxt = robots.ok && !/html/i.test(robots.type) ? robots.text : '';
  const isBlocked = bot => !!robotsTxt && robotsBlocks(robotsTxt, bot);
  const blockedSearch = SEARCH_BOTS.filter(isBlocked), blockedTrain = TRAIN_BOTS.filter(isBlocked), blocked = [...blockedSearch, ...blockedTrain];
  const sitemapInRobots = /^\s*sitemap\s*:/im.test(robotsTxt);
  const hasSitemap = (sitemap.ok && /<(urlset|sitemapindex)\b/i.test(sitemap.text)) || sitemapInRobots;

  const C = [];
  const add = (group, id, label, max, frac, fix, detail) => C.push({ group, id, label, max, pts: Math.round(max * Math.max(0, Math.min(1, frac)) * 10) / 10, ok: frac >= 1, fix, detail });

  add('AI can reach you', 'ai_bots', 'AI and search crawlers allowed', 15,
    0.8 * (1 - blockedSearch.length / SEARCH_BOTS.length) + 0.2 * (1 - blockedTrain.length / TRAIN_BOTS.length),
    blockedSearch.length
      ? `Your robots.txt blocks ${blockedSearch.join(', ')}. AI assistants use these to find and cite sites. Unblock them first.`
      : `Your robots.txt blocks ${blockedTrain.join(', ')}. AI search can still find you, but these help AI models learn about you over time. Unblock them if you're comfortable with that.`,
    blocked.length ? `Blocked: ${blocked.join(', ')}` : 'None of the main ones are blocked');
  add('AI can reach you', 'indexable', 'Allowed to show up in search', 5, noindex ? 0 : nosnippet ? 0.4 : 1,
    noindex ? 'Your homepage is set to "noindex", which tells search engines to leave it out. Remove that tag.' : 'Your homepage tells search engines not to show any of its text (nosnippet). Remove that so AI can quote you.',
    noindex ? 'Set to noindex' : nosnippet ? 'Set to nosnippet' : '');
  add('AI can reach you', 'sitemap', 'Sitemap', 5, hasSitemap ? 1 : 0, 'Add a sitemap.xml (and list it in robots.txt) so crawlers can find every page.');

  add('Business facts in code', 'schema', 'Structured data (schema)', 5, types.length ? 1 : 0, 'Add schema.org structured data (JSON-LD) so search engines can read your business facts without guessing.');
  add('Business facts in code', 'schema_org', 'Business type in schema', 5, hasOrg ? 1 : 0, 'Mark up your business with Organization or LocalBusiness schema: name, address, phone, hours, services.',
    types.length ? `Found: ${[...new Set(types)].slice(0, 6).join(', ')}` : '');

  add('Content AI can use', 'depth', 'Enough readable text', 25, words / 300,
    words < 100 ? 'We found almost no readable text on your homepage. That usually means it only appears after JavaScript runs, and many AI crawlers don\'t run JavaScript. Put your key content in the page HTML.' : 'Add more plain text to your homepage: what you do, who for, where, prices, and why you. Aim for 300+ words.',
    `${words} words readable`);
  add('Content AI can use', 'questions', 'Answers common questions', 10, qHeads >= 2 ? 1 : (qHeads === 1 || hasFaqText) ? 0.5 : 0,
    'Add an FAQ section with real customer questions ("How much does X cost?") and short direct answers.');
  add('Content AI can use', 'headings', 'Clear headings', 5, (h1.length >= 1 ? 0.5 : 0) + (sub.length >= 2 ? 0.5 : 0),
    'Use one clear main heading (H1) that says what you do, plus a subheading for each section.', `${h1.length} main, ${sub.length} subheadings`);
  add('Content AI can use', 'trust', 'About and contact info', 10, (hasAbout ? 0.5 : 0) + (hasContact ? 0.5 : 0),
    !hasAbout && !hasContact ? 'Link to an About page and show clear contact details (phone, address, booking).' : hasAbout ? 'Show clear contact details on your homepage: phone, address, email or booking.' : 'Link to an About page that says who you are and what you do.',
    !hasAbout && !hasContact ? 'Neither found' : !hasAbout ? 'No About link found' : !hasContact ? 'No contact info found' : '');

  const lazyTitle = /^(home|home ?page|welcome|index|untitled)\b/i.test(title);
  add('Technical basics', 'title', 'Page title', 4, !title ? 0 : lazyTitle || title.length < 10 || title.length > 70 ? 0.5 : 1,
    'Write a homepage title of 10 to 70 characters that starts with your name and says what you do and where.', title ? `"${clip(title, 70)}"` : 'Missing');
  add('Technical basics', 'desc', 'Meta description', 5, desc.length >= 50 && desc.length <= 170 ? 1 : desc ? 0.5 : 0,
    'Add a meta description of 50 to 170 characters: one plain sentence on what you do, where, and for whom.', desc ? `${desc.length} characters` : 'Missing');
  add('Technical basics', 'https', 'Secure (https)', 3, (home.url || u.href).startsWith('https://') ? 1 : 0, 'Move your site to https.');
  add('Technical basics', 'speed', 'Server responds quickly', 3, home.ms <= 3000 ? 1 : 0.5, 'Your homepage was slow to respond. Ask your host about speeding it up.', `${(home.ms / 1000).toFixed(1)}s`);

  // If AI search can't use the site at all, good basics shouldn't earn a passing grade.
  const cap = noindex ? 'Your homepage tells search engines to leave it out, so your score is capped at 39 until that changes.'
    : blockedSearch.length === SEARCH_BOTS.length ? 'Your site blocks the main AI and search crawlers, so your score is capped at 39 until that changes.' : '';
  const raw = Math.round(C.reduce((a, c) => a + c.pts, 0)), score = cap ? Math.min(39, raw) : raw;
  return {
    ok: true, url: home.url || u.href, score, cap, checks: C, more: pickPages(html, home.url || u.href, sitemap.ok ? sitemap.text : ''),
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
