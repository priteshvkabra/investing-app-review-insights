# Investing App Review Insights

Every week, the Play Store reviews of India's five biggest investing apps become a one-page answer to three questions: what is hurting users most, where does a rival do better, and what should the product team build next.

**Live:** [investing-app-review-insights.vercel.app](https://investing-app-review-insights.vercel.app) · Unofficial, built on public Play Store reviews.

Apps: Groww (default), Angel One, Zerodha Kite, Upstox and Dhan. Pick any of them and it becomes "you"; the other four become the rivals.

## Why it exists next to Play Console

Play Console already summarises an app's own English reviews over nine generic topics, and benchmarks it against its whole Play category. It cannot show finance topics (withdrawals, KYC, charges, F&O orders, SIPs), named rivals topic by topic, why users switch between apps, or how fast rivals reply. This project is that outside-in view.

## What you get

- **What hurts most** (last 4 weeks): the exact problems, such as "Users cannot add a brother or sister to the family account", not a broad topic. The top 3 show first and the rest open on tap. Each one has its complaints in each of the 4 weeks, how strong the signal is, how many stars it costs the average rating, a word-for-word quote, the rival that does better on that topic, and a product idea.
- **Unusual days**: days far from normal (weekdays against weekdays, weekends against weekends), at your app or a rival's, and what users complained about on them.
- **How the five apps compare**: reviews, rating, replies to 1 and 2 star reviews, median reply time, and each topic's share of complaints.
- **What users say about rivals**: reviews that name another app, with switching talk and real quotes.
- **Rating by week**: your app's line, and every rival on its own row. An arrow appears only when the change is bigger than chance.
- **AI and new launches** (GR-1, Ask Angel, Fuzz and others) and **product ideas**, each with the number of reviews behind it.
- **A one-page PDF brief** for any app, and a **Share** button that only opens the visitor's own apps.

## How it works

```
Every Monday morning IST, or Run workflow in GitHub Actions, for each app:
  1. Fetch new Play Store reviews          google-play-scraper
  2. Remove personal details               emails, phones, UPI, PAN, IDs; review IDs hashed
  3. Compute every number in code          ratings, real changes, unusual days, replies, campaigns
  4. Label each review once                10 fixed topics + praise / complaint / mixed (AI)
  5. Name the exact problems               AI names them topic by topic, then sorts every unhappy review
  6. Count, sort and quote in code         reviews per week, signal strength, quotes checked word for word
Then once: compare the apps, make the PDFs, email the weekly summary, publish to the site.
```

**One week for everyone.** Every report covers the last full Sunday to Saturday week in India. It comes from the calendar, so late runs, manual runs and quiet apps all describe the same seven days.

**What the AI reads.** Every 1 to 3 star review, every longer 4 and 5 star review (those often hide a complaint), and a small random sample of short happy ones. Topic shares are weighted, so the sample does not tilt them. Copied reviews count once, and an app with word-for-word copies in 3% or more of its longer reviews is flagged as a possible campaign.

**What counts as real.** A change in the rating gets an arrow only at 95% confidence. A problem is growing when at least 5 reviews mention it this week, and that is clearly more than in each of the 3 weeks before. The page shows at most 10 problems for each app. A signal is strong when 20 or more reviews mention the problem in 4 weeks. It is fair for 10 to 19 reviews, and early for fewer than 10.

**Trust rules.** Numbers come only from code, and AI text with a digit in it is rejected. The summary sentence is written by code, so it cannot claim more than the numbers show. A quote that is not word for word in the reviews fails the run. Public quotes skip abuse and anything that looks like a name. Personal details are removed before any AI call.

**Checking the AI.** `tests/gold/problems.json` holds reviews sorted by hand for all five apps. Run the workflow with **grade** ticked to have the AI sort them again without seeing the answers. The result goes to `data/grade.md`. On 31 Dec 2026 the AI found 83% of the hand-sorted reviews, and 82% of its picks matched. Results move by a few points between runs. The key was completed after reading where the AI disagreed, so treat these numbers as a guide and not as proof.

**Failure rules.** Each AI model is retried, then the next one takes over. If an app still fails, its last good report stays up, the site says so, the other apps still update, and you get an email. If the AI places almost no reviews under any problem, code treats that answer as a mistake and does not publish it.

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
| `config/` | The five apps (with colours and launches), the 10 topics, the AI model order |
| `pipeline/` | Fetch, store, numbers, AI labels, insights, comparison, PDF, email (Python) |
| `data/<app>/` | Reviews (personal details removed), labels, weekly reports, spot check, PDF |
| `site/` | The website (static, on Vercel) |
| `tests/` | Pipeline, failure, comparison, PDF and email tests |

Setup steps: [SETUP.md](SETUP.md). Built by Pritesh Vijay Kabra.
