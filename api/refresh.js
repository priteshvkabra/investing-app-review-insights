// "Refresh now": starts the report workflow on GitHub, with a cooldown and a daily cap.
// The workflow runs themselves are the record of past refreshes, so no database is needed.
// Needs GITHUB_TOKEN in Vercel: a fine-grained token with Actions read and write on this repo only.

const REPO = process.env.GITHUB_REPO || 'priteshvkabra/Groww-app-review-insights';
const WORKFLOW = 'weekly.yml';
const APPS = ['groww'];
const COOLDOWN_HOURS = 6;
const DAILY_CAP = 10;
const RUNNING = ['queued', 'in_progress', 'waiting', 'pending', 'requested'];

module.exports = async (req, res) => {
  res.setHeader('Cache-Control', 'no-store');
  const token = process.env.GITHUB_TOKEN;
  if (!token) return res.status(200).json({ configured: false });

  const app = String(req.query.app || 'groww');
  if (!APPS.includes(app)) return res.status(400).json({ message: 'Unknown app.' });

  const gh = (path, opts = {}) => fetch(`https://api.github.com/repos/${REPO}${path}`, {
    ...opts,
    headers: {
      Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'review-pulse', ...(opts.headers || {}),
    },
  });

  let runs;
  try {
    const r = await gh(`/actions/workflows/${WORKFLOW}/runs?per_page=30`);
    if (!r.ok) throw new Error(String(r.status));
    runs = (await r.json()).workflow_runs || [];
  } catch (e) {
    return res.status(502).json({ configured: true, message: 'GitHub is not reachable right now. Please try again later.' });
  }

  const now = Date.now();
  const latest = runs[0] || null;
  const next = latest ? new Date(latest.created_at).getTime() + COOLDOWN_HOURS * 3600e3 : 0;
  const today = runs.filter((x) => x.event === 'workflow_dispatch' && now - new Date(x.created_at).getTime() < 24 * 3600e3).length;
  const state = {
    configured: true,
    state: latest ? latest.status : 'none',
    conclusion: latest ? latest.conclusion : null,
    started_at: latest ? latest.created_at : null,
    next_allowed_at: next > now ? new Date(next).toISOString() : null,
  };

  if (req.method === 'GET') return res.status(200).json(state);
  if (req.method !== 'POST') return res.status(405).json({ message: 'Use GET or POST.' });

  const origin = req.headers.origin;
  if (origin && new URL(origin).host !== req.headers.host) return res.status(403).json({ message: 'Not allowed.' });
  if (latest && RUNNING.includes(latest.status)) return res.status(409).json({ ...state, message: 'A refresh is already running.' });
  if (state.next_allowed_at) return res.status(429).json({ ...state, message: 'Refreshed recently.' });
  if (today >= DAILY_CAP) return res.status(429).json({ ...state, message: "Today's refresh limit is reached. Please try again tomorrow." });

  const d = await gh(`/actions/workflows/${WORKFLOW}/dispatches`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: 'main', inputs: { app } }),
  });
  if (d.status !== 204) return res.status(502).json({ message: 'Could not start the refresh. Please try again later.' });
  return res.status(202).json({ ok: true });
};
