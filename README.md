# Investing App Review Insights

Every week, the Play Store reviews of India's five biggest investing apps become a one-page answer to three questions: what is hurting users most, where does a rival do better, and what should the product team build next.

**Live:** [investing-app-review-insights.vercel.app](https://investing-app-review-insights.vercel.app) · Unofficial, built on public Play Store reviews.

Apps: Groww (default), Angel One, Zerodha Kite, Upstox and Dhan. Pick any of them and it becomes "you"; the other four become the rivals.

## Why it exists next to Play Console

Play Console already summarises an app's own English reviews over nine generic topics, and benchmarks it against its whole Play category. It cannot show finance topics (withdrawals, KYC, charges, F&O orders, SIPs), named rivals topic by topic, why users switch between apps, or how fast rivals reply. This project is that outside-in view.

## What you get

- **What hurts most** (last 4 weeks): the exact problems, such as "Portfolio value is visible to people nearby", not a broad topic. All five apps share one list of problems, so the same problem has the same name everywhere and every week. The top 3 show first and the rest open on tap. Each one shows its reviews in each of the 4 weeks, how strong the signal is, the app version it is mostly on when that link is clear, a word-for-word quote, the rival that does better, and a product idea.
- **Unusual days**: days far from normal (weekdays against weekdays, weekends against weekends), at your app or a rival's, and what users complained about on them.
- **How the five apps compare**: reviews, rating, replies to 1 and 2 star reviews, median reply time, and each topic's share of complaints.
- **What users say about rivals**: reviews that name another app, with switching talk and real quotes.
- **Rating by week**: your app's line, and every rival on its own row. An arrow appears only when the change is bigger than chance.
- **AI and new launches** (GR-1, Ask Angel, Fuzz and others) and **product ideas**, each with the number of reviews behind it.
- **A one-page PDF brief** for any app, and a **Share** button that only opens the visitor's own apps.

## How it works

```
Every Monday morning IST, or Run workflow in GitHub Actions, for each app:
  1. Read the last 5 weeks of reviews      google-play-scraper, so late replies and edits are included
  2. Remove personal details               emails, phones, UPI, PAN, IDs; review IDs hashed
  3. Compute every number in code          ratings, real changes, unusual days, replies, campaigns
  4. Label each new review once (AI)       topic, praise or complaint, and exact problems from the shared list
  5. Explain the biggest problems (AI)     one sentence and one product idea each, no numbers allowed
  6. Count, order and quote in code        reviews per week, signal, trend, app version, word-for-word quotes
Then once: compare the apps, make the PDFs, email the weekly summary, publish to the site.
```

**One week for everyone.** Every report covers the last full Sunday to Saturday week in India. It comes from the calendar, so late runs, manual runs and quiet apps all describe the same seven days.

**What the AI reads.** Every 1 to 3 star review, every longer 4 and 5 star review (those often hide a complaint), and a small random sample of short happy ones. Topic shares are weighted, so the sample does not tilt them. Copied reviews count once, and an app with word-for-word copies in 3% or more of its longer reviews is flagged as a possible campaign.

**The list of problems.** `config/problems.json` holds it. The AI picks from the list and never adds to it. A clear problem that is not on the list is marked "new" and the page says how many there are. To add one, put it at the end of the list and raise `version` by 1. Only the reviews marked "new" are then read again.

**What counts as real.** A change in the rating gets an arrow only at 95% confidence. A slow fall over four weeks is mentioned at the top of the page only at 99% confidence and only from 0.1 stars. A problem is growing when at least 5 reviews mention it this week, and that is clearly more than in each of the 3 weeks before. A signal is strong when 20 or more reviews mention the problem in 4 weeks, fair for 10 to 19, and early below 10. An app version is named only at 99% confidence, when its users report the problem at least twice as often as users of other versions in the same days. That is a strong clue and not proof.

**Trust rules.** Numbers come only from code, and AI text with a digit in it is rejected. The summary sentence is written by code, so it cannot claim more than the numbers show. A quote that is not word for word in the reviews fails the run. Public quotes skip abuse and anything that looks like a name. Personal details are removed before any AI call.

**Checking the AI.** `tests/gold/problems.json` holds 640 reviews that were read and sorted under the shared problems. `python -m pipeline.grade` compares them with the labels the AI saved. It needs no AI calls. The target is at least 80% found and 80% right. On 1 Jan 2027 the stricter check, where any extra pick counts as wrong, gave 84% and 88% on reviews of September 2026, and 81% and 83% on reviews of November 2026. The list of problems was made from December reviews. The answers were sorted by Claude, not by an outside person.

**Failure rules.** Each AI model is retried, then the next one takes over. Finished labels are saved, so the next run continues from there. If an app still fails, its last good report stays up with its date, the site says so, the other apps still update, and you get an email. A backup run on Monday afternoon retries only what failed.

**Cost: ₹0.** A public repo on standard GitHub runners, Vercel Hobby, and free Groq and Gemini tiers.

## Limits

- Reviews are fetched in English, which includes Hinglish typed in English letters. Reviews in Hindi script are missed.
- The Play Store shows reviews about a day late, so each report ends at the last complete day.
- The rating counts written reviews only. The Play Store rating also counts people who give stars without writing, so the two differ.
- Only reviews with three or more words are read for problems; every written review counts in the average.
- A review campaign that never repeats a sentence is not flagged. Some of Dhan's reviews look like this, so read its rating with care.
- Rival comparisons use each app's share of its own complaints, so they compare focus, not volume.
- Reviews that name a rival are few (a handful per rival per month), so treat them as quotes to read, not a trend.
- Reply rates skip the last 3 days, since a review needs time to get a reply.
- Names typed in a review are only removed after phrases like "my name is".

## Repo map

| Path | What |
|---|---|
| `config/` | The five apps (with colours and launches), the 10 topics, the shared problems, the AI model order |
| `pipeline/` | Fetch, store, numbers, AI labels, insights, comparison, PDF, email (Python) |
| `data/<app>/` | Reviews (personal details removed), labels, weekly reports, spot check, PDF |
| `site/` | The website (static, on Vercel) |
| `tests/` | Pipeline, failure, comparison, PDF and email tests |

Setup steps: [SETUP.md](SETUP.md). Built by Pritesh Vijay Kabra.
