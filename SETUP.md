# Setup: the only steps left for you

Everything else is built. These steps add your keys and put the site online. There is no GitHub token to create. Never paste a key into a chat or a file.

## 1. AI keys in GitHub (needed for summaries)

On github.com in a browser (the mobile app can't do this):

1. Open **github.com/priteshvkabra/investing-app-review-insights**.
2. Tap **Settings**, then **Secrets and variables**, then **Actions**.
3. Tap **New repository secret** for each one below, then **Add secret**.

| Name | Where to get it |
|---|---|
| `GROQ_API_KEY` | console.groq.com → **API Keys** → **Create API Key** |
| `GEMINI_API_KEY` | aistudio.google.com → **Get API key** → **Create API key** |

## 2. Gmail for your weekly and alert emails

1. Go to **myaccount.google.com** → **Security** and turn on **2-Step Verification** if it's off.
2. Search for **App passwords** at the top, name it `Review Pulse`, tap **Create**, and copy the 16 letters.
3. Add two more repository secrets, the same way as in step 1:
   - `SMTP_USER`: your Gmail address
   - `SMTP_PASSWORD`: the 16 letters, without spaces

Emails go to that Gmail address. To send them somewhere else, add `ALERT_EMAIL` too. To add a backup sender, add `BREVO_API_KEY` from brevo.com → **SMTP & API** → **API keys** (optional).

## 3. Put the site online with Vercel (free)

1. On **vercel.com**, tap **Add New** → **Project**, find `investing-app-review-insights`, then tap **Import**.
2. Leave every setting as it is (`vercel.json` already has them), then tap **Deploy**.
3. Optional: in **Settings** → **General**, rename the project to `review-pulse` for a shorter link.
4. Copy your site link, for example `https://review-pulse.vercel.app`.
5. Back in GitHub (step 1's page), open the **Variables** tab → **New repository variable**: name `SITE_URL`, value your site link. The weekly email uses it.

## 4. First run

GitHub → **Actions** → **Weekly review report** → **Run workflow** → **Run workflow**. It covers all five apps. The first run takes about 20 minutes, because it sorts 4 weeks of reviews; later runs take about 10. Then open the site, and open `data/groww/spotcheck.md` in the repo to check the 50 categories.

To run again later, use the same button. Runs also happen on their own every Monday at 08:07 IST.
