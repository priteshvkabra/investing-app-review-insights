# Review Pulse

Every week, Groww's public Play Store reviews become a one-page answer to three questions: what is hurting users most, what changed, and what should the product team build next.

**Live:** link coming after the first deploy · Unofficial, built on public Play Store reviews.

## What you get

- **Top 3 pain points** with real complaint counts, a word-for-word user quote and a product idea for each.
- **Unusual days**: a day whose 1-star share, rating or volume is far from the 4 weeks before, with what went wrong.
- **AI and new launches**: how users react to GR-1, MF Prime and other launches.
- **All 10 categories** and the **rating by week**, building up week after week.
- **A one-page PDF brief** to download or share, and a **Share** button that only opens your own apps.

## How it works

```
Every Monday 08:07 IST (or the Refresh button, or Run in GitHub Actions)
  1. Fetch new Play Store reviews          google-play-scraper
  2. Remove personal details               emails, phones, UPI, PAN, IDs; review IDs hashed
  3. Compute every number in code          ratings, shares, unusual days
  4. Label each review once                10 fixed categories + praise / complaint / mixed (Groq, Gemini backup)
  5. Pick quotes in code                   checked word for word against the reviews
  6. Write summaries and ideas             Gemini, Groq backup; digits are rejected
  7. Publish                               JSON in this repo → Vercel site, PDF brief, your email
```

**Trust rules.** Numbers come only from code. A quote that is not word for word in the reviews fails the run. Personal details are removed before any AI call. Complaints count whatever the stars, so "5 stars, but withdrawals are slow" counts as a withdrawals complaint.

**Failure rules.** Each AI model is retried, then the next model takes over. If a run still fails, the last good report stays up, the site says so, and you get an email.

**Cost: ₹0.** A public repo on standard GitHub runners, Vercel Hobby, and free Groq and Gemini tiers. About a dozen AI calls a week.

## Limits

- Reviews are fetched in English, which includes Hinglish typed in English letters. Reviews in Hindi script are missed.
- The Play Store shows reviews about a day late, so each report ends at the last complete day.
- About a third of reviews have three or more words; only those are categorised. Every review counts in the ratings.
- Names typed in a review are only removed after phrases like "my name is".

## Repo map

| Path | What |
|---|---|
| `pipeline/` | Fetch, store, numbers, AI labels, insights, PDF, email (Python) |
| `config/` | The app list, the 10 categories, the AI model order |
| `data/groww/` | Reviews (personal details removed), labels, weekly reports, spot check |
| `site/`, `api/refresh.js` | The website and the Refresh button (Vercel) |
| `tests/` | Pipeline, failure, PDF, email and refresh tests |

Setup steps: [SETUP.md](SETUP.md). Built by Pritesh Vijay Kabra.
