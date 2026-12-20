# Investing App Review Insights

Every week, the Play Store reviews of India's five biggest investing apps become a one-page answer to three questions: what is hurting users most, where does a rival do better, and what should the product team build next.

**Live:** link coming after the first deploy · Unofficial, built on public Play Store reviews.

Apps: Groww (default), Angel One, Zerodha Kite, Upstox and Dhan. Pick any of them and it becomes "you"; the other four become the rivals.

## Why it exists next to Play Console

Play Console already summarises an app's own English reviews over nine generic topics, and benchmarks it against its whole Play category. It cannot show finance topics (withdrawals, KYC, charges, F&O orders, SIPs), named rivals topic by topic, why users switch between apps, or how fast rivals reply. This project is that outside-in view.

## What you get

- **What hurts most** (last 4 weeks): the top 3 pain points, each with a complaint count, how many stars it costs the average rating, a word-for-word quote, the rival that does better there, and a product idea.
- **Unusual days**: a day far from normal (weekdays against weekdays, weekends against weekends), at your app or a rival's.
- **How the five apps compare**: reviews, rating, replies to 1 and 2 star reviews, median reply time, and each topic's share of complaints.
- **What users say about rivals**: reviews that name another app, with switching talk and real quotes.
- **Rating by week**, **AI and new launches** (GR-1, Ask Angel, Fuzz and others) and **product ideas**.
- **A one-page PDF brief** for any app, and a **Share** button that only opens the visitor's own apps.

## How it works

```
Every Monday 08:07 IST, or Run workflow in GitHub Actions, for each app:
  1. Fetch new Play Store reviews          google-play-scraper
  2. Remove personal details               emails, phones, UPI, PAN, IDs; review IDs hashed
  3. Compute every number in code          ratings, shares, unusual days, replies, rival mentions, campaigns
  4. Label each review once                10 fixed topics + praise / complaint / mixed, last 4 weeks (Groq, Gemini backup)
  5. Pick quotes in code                   checked word for word against the reviews
  6. Write summaries and ideas             Gemini, Groq backup; any digit is rejected
Then once: compare the apps, make the PDFs, email the weekly summary, publish to the site.
```

**Fairness rules.** Copied reviews count once in topics, and an app with word-for-word copies in 3% or more of its longer reviews is flagged as a possible campaign. Apps with many reviews use a stable random sample of 600 per 4 weeks. Public quotes skip abuse and anything that looks like a name.

**Trust rules.** Numbers come only from code. A quote that is not word for word in the reviews fails the run. Personal details are removed before any AI call. Complaints count whatever the stars, so "5 stars, but withdrawals are slow" is a withdrawals complaint.

**Failure rules.** Each AI model is retried, then the next one takes over. If an app still fails, its last good report stays up, the site says so, the other apps still update, and you get an email.

**Cost: ₹0.** A public repo on standard GitHub runners, Vercel Hobby, and free Groq and Gemini tiers.

## Limits

- Reviews are fetched in English, which includes Hinglish typed in English letters. Reviews in Hindi script are missed.
- The Play Store shows reviews about a day late, so each report ends at the last complete day.
- Only reviews with three or more words are put into topics; every review counts in the ratings.
- Rival comparisons use each app's share of its own complaints, so they compare focus, not volume.
- Reviews that name a rival are few (a handful per rival per month), so treat them as quotes to read, not a trend.
- Reply rates skip the last 3 days, since a review needs time to get a reply.
- Names typed in a review are only removed after phrases like "my name is".

## Repo map

| Path | What |
|---|---|
| `config/` | The five apps (with colours and launches), the 10 topics, the AI model order |
| `pipeline/` | Fetch, store, numbers, AI labels, insights, comparison, PDF, email (Python) |
| `data/<app>/` | Reviews (personal details removed), labels, weekly reports, spot check, PDF |
| `site/` | The website (static, on Vercel) |
| `tests/` | Pipeline, failure, comparison, PDF and email tests |

Setup steps: [SETUP.md](SETUP.md). Built by Pritesh Vijay Kabra.
