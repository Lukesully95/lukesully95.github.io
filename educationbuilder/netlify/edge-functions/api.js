import { getStore } from '@netlify/blobs';
import { makeHandler } from '../../lib/handler.js';
let schools;
export default async (req, context) => {
  const origin = new URL(req.url).origin, blobs = getStore({ name: 'educationbuilder', consistency: 'strong' });
  const handle = makeHandler({
    env: n => Netlify.env.get(n),
    store: { get: k => blobs.get(k, { type: 'json' }), set: (k, v) => blobs.setJSON(k, v) },
    seed: async p => { const r = await fetch(`${origin}/seed/${p}.json`); return r.ok && /json/.test(r.headers.get('content-type') || '') ? r.json() : null; },
    schoolsText: () => schools ??= fetch(`${origin}/schools.json`).then(r => r.text()),
    log: (...a) => console.log(...a)
  });
  return handle(req, { ip: context.ip, waitUntil: p => context.waitUntil?.(p) });
};
export const config = { path: '/api', rateLimit: { windowLimit: 60, windowSize: 60, aggregateBy: ['ip', 'domain'] } };
