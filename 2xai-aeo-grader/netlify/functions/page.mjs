// Reads one more page of the site being graded. The page adds these up into the final score.
import { pageFacts } from './grade.mjs';
export default async (req) => {
  const json = (o, s = 200) => new Response(JSON.stringify(o), { status: s, headers: { 'content-type': 'application/json' } });
  if (req.method !== 'POST') return json({ error: 'method' }, 405);
  let b; try { b = await req.json(); } catch { return json({ error: 'bad_request' }, 400); }
  return json(await pageFacts(b?.url));
};
