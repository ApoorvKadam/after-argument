# After Argument

After Argument listens to the questions each Supreme Court justice puts to each side in a pending case, and tells a fund which court-dependent positions need a fresh investment review before the ruling. It uses Hume's Audio Decision API to judge how each justice's question sounds. It never predicts a ruling.

Live app: the address and the reviewer access code are in the submission email.

## The buyer and the decision

**Buyer:** the portfolio manager of an event-driven fund holding positions whose value depends on a pending Supreme Court case: a merger that needs a ruling to close, a company facing a large liability, a regulation under challenge.

**Decision:** Which positions need a fresh investment review after oral argument, and which can stay under ordinary monitoring?

Reopening the review means an analyst listens to the flagged exchanges, revisits the thesis and checks whether the current size still fits; the portfolio manager decides any trade.

HFR reports that event-driven funds held $1.59 trillion at the end of June 2026 ([HFR](https://www.hfr.com/media/market-commentary/hedge-fund-industry-asset-growth-shatters-records/), July 23, 2026). Neudata estimates that investment managers spent about $2.8 billion on alternative data in 2025 ([Neudata](https://www.neudata.co/press-release/ai-adoption-is-rising-but-alt-data-vendor-spend-hasn-t-neudata-report-finds), February 23, 2026), and most firms in an Exabel survey allocate $500,000 to $2.5 million a year to it ([Hedgeweek](https://hedgeweek.com/news/hedge-fund-alt-data-spending-set-to-surge-says-new-research), February 10, 2026). That research and alternative-data budget is where I would position After Argument.

A needless review takes an analyst off other work. A missed review can leave a fund carrying exposure it would otherwise have reconsidered. The section [A false alarm against a miss](#a-false-alarm-against-a-miss) below weighs those costs. In a fund's stack, After Argument would prepare the ranked list on the evening of the argument, with the exchanges to play.

In the three pending cases, the parties put the money in their own words: the plan participants who brought Anderson v. Intel say they lost "hundreds of millions of dollars in retirement savings" ([petition](https://www.supremecourt.gov/DocketPDF/25/25-498/380105/20251020175914168_Anderson.Cert%20Petition.pdf), October 20, 2025); Paramount's counsel told the Court the Salazar class means "$250 million of liability in this case alone" ([argument transcript](https://www.supremecourt.gov/oral_arguments/argument_transcripts/2026/25-459_i425.pdf), pages 80 to 81, October 14, 2026); and the oil companies' brief in Suncor says the respondents, Boulder County's commissioners and the City of Boulder, allege "billions of dollars in property damage" ([brief for petitioners](https://www.supremecourt.gov/DocketPDF/25/25-170/408810/20260514091116673_Boulder%20brief%20for%20petitioners%20FINAL.pdf), May 14, 2026).

## Why a transcript cannot make this decision

The Court posts an official transcript the same day, so every fund can read the words. The words leave out how they were said. "So your position is that the statute covers this?" can be a real request for clarification or open disbelief, and the transcript reads the same either way. Pace, pitch and emphasis change how a listener hears a question. Published research found a statistical relationship between the relative pitch of the justices' questions to each side and their later votes (Dietrich, Enos and Sen, *Political Analysis*, 2019, [doi:10.1017/pan.2018.47](https://doi.org/10.1017/pan.2018.47)).

After Argument does not try to read votes. It asks a narrower question that a listener can answer and a transcript cannot: toward which side did each justice sound more doubtful?

## The questions

[Hume's documentation](https://dev.hume.ai/audio-decisions/docs/preparing-your-audio) recommends separating speakers when a judgment needs to concern one person independently. This build sends each justice's turn alone, cut from the recording using the aligned transcript, to reduce the influence of counsel's voice. Each turn is one request with five questions, always in the same order, and one context that asks raters to judge each quality on its own, says a forceful question is not skeptical for that alone, and rules out guessing votes or motives (`config/listening_questions.json`).

| Question | Answer options | Why these options |
|---|---|---|
| Does the justice sound skeptical of the position being discussed? | Yes / No | Doubt is what the fund's question turns on; Yes or No gives one share of listeners per exchange, the number the rule averages. |
| Does the justice sound impatient? | Yes / No | A listener hears impatience in the delivery or does not, so two options are enough. |
| Does the justice's delivery sound open and exploratory? | Yes / No | A hard question can still be exploratory, so openness gets its own Yes or No instead of being the far end of a skeptical scale. |
| How forcefully does the justice speak? | Gently / Moderately / Forcefully | Force comes in degrees, so three ordered levels, asked apart from doubt so that a loud question does not count as a skeptical one. |
| How much of the justice's speech can a listener understand? | Almost none / Some / Most / All | Four levels give the evidence check its line: an exchange counts only when 70 percent of listeners would understand most or all. |

Which side's position a question discusses depends on the words, so the transcript reader answers it, in a prompt of its own: the answering counsel's, the other side's, neither (a procedural or factual question), or cannot judge. The answering counsel's side is the default; "the other side's" moves the exchange, and "neither" lets a procedural question drop out instead of counting as calm.

## The rule

For a fund on the petitioner's side:

1. An exchange counts only if at least 70 percent of listeners would understand most or all of the justice's speech, and the reader does not say with 70 percent or more that it discusses neither side. Its side is the answering counsel's side, moved to the other side when the reader says with 70 percent or more that the question is about the other side's position.
2. For each justice with at least 3 such exchanges to each side, the justice's gap is the mean skeptical share over those exchanges toward the petitioner's side minus the mean toward the respondent's. The scored set holds each justice's first 3 exchanges to each side, in time order.
3. The case's gap is the mean over those justices; at least 2 justices are needed.
4. A gap of 10 points or more (one point is a one-percentage-point difference in estimated listener shares): **reopen the review**. 5 to below 10: **listen before deciding**, to the exchanges shown. Under 5: **keep monitoring**. Fewer than 2 justices with enough clear exchanges: **not enough evidence**.

Behind each rank the queue shows how many listeners would hear the justices as impatient, as open and as forceful, toward each side. They help a reviewer read the rank; the rule does not use them.

Why 5 and 10: see A false alarm against a miss below. Of the three pending cases in the queue, one, Anderson v. Intel, reaches the listening threshold, and none reaches the review threshold.

## The app

Three views, all behind the reviewer access code:

- **Review queue**: three selected cases argued this term and not yet decided, ranked by the rule, each with its gap, its action, and impatient, open and forceful toward each side. Each case opens to the justices scored, every exchange as a playable chip with its skeptical share, and who spoke when in the argument. Below the queue, two of the four cases argued in November 2025 and since decided are listed to check the method, one of them with a single scored justice. In the other two no justice put three checked exchanges to each side, so they were not scored, and the page notes that they are not listed. A switch shows the same queue from each transcript reader alone (words and timing, or words only) and from measured pitch.
- **Upload and ask**: one justice's turn, as any audio or video file up to 24 MB and 10 minutes. Every file is converted with ffmpeg to 16 kHz mono WAV. Past 5 minutes a file is split at pauses, or after 5 minutes where no pause is near, and each part is one request, shown with its absolute times. Each answer shows the probability of every option for all five questions. A silent or unreadable file is refused before anything is sent, and a silent part of a long file is not sent. Three justice turns from the evaluation can be downloaded and uploaded; on the deployed app they return their saved answers.
- **Agreement**: each system's answers against my labels, question by question. At a listening budget of 16 exchanges out of 48, the comparison counts how many of the exchanges I labeled skeptical each system finds. The exchanges where Hume's skeptical answer differs from my label are listed to play.

## How it was tested

**Hume, two ways of reading the transcript, and one measure with no model**, on the same exchanges:

| Judged by | What it uses |
|---|---|
| Hume, listening to the voice | Hume answers the five questions from the justice's turn alone. The side comes from the words-and-timing reader. The three systems answering the listening questions use the same review rule, each with its own clarity answers. The app uses Hume's listening answers by default. |
| Transcript reader, words and timing | A language model (Claude Sonnet 5.5) reads the Court's transcript of the whole exchange, with names replaced by roles, each turn's length and the pauses and overlaps between turns, and estimates the share of listeners for each option of the five questions. In a prompt of its own it answers which side's position is discussed. |
| Transcript reader, words only | The same reader gets the transcript words of the whole exchange, without the timing, and answers the five questions; the side comes from the words-and-timing reader. |
| Measured voice pitch | How high each justice's voice runs on the exchange against their own usual pitch (Praat), with no model; the side comes from the reader. |

**What Hume hears.** The justice's turn alone, cut from the exchange by the aligned transcript from the first word to the last, with the natural pauses inside kept. A turn under 5 seconds is centered and padded to 5 seconds with silence only, and each cut's edges were checked for counsel's voice. The readers get the whole exchange, counsel's answer included: its words and timing, or the words alone.

Hume judges one file of up to 5 minutes at a time, with no memory of earlier requests ([limits](https://dev.hume.ai/audio-decisions/docs/limits-and-errors), [preparing your audio](https://dev.hume.ai/audio-decisions/docs/preparing-your-audio)); the arguments here run 36 to 107 minutes, so each turn is judged on its own.

**Six transcript readers.** The same five questions, in the same words and with the same options, went to six readers given the words and timing on the labeled exchanges, so the comparison does not rest on one model. The app's reader also answered from the words alone.

**The exchanges.** Seven arguments: four argued in November 2025 and since decided, and three argued in October 2026 that were still undecided when I built this. Each argument was aligned to its official transcript, and every justice-to-counsel exchange was cut by one rule: a justice turn of 8 or more words followed directly by counsel, from 0.3 s before the justice's first word to 0.3 s after counsel's last, past 45 s ending at the widest pause between 15 and 45 s, and dropped under 8 s. Each clip was transcribed again at both ends to check the cut. The scored set is every justice with 3 checked exchanges to each side, first 3 per side in time order: 84 exchanges.

**The reference is my labels.** I labeled 48 exchanges: on each, the five questions on the justice's turn alone, the exact file Hume receives, and the side on the whole exchange. No exchange was chosen using Hume's answers or my labels. The results count how many of each model's most likely answers match my labels, question by question. Separately, each system ranks the exchanges, and I count how many of those labeled skeptical appear among its first 16.

**What could flatter one system, and what I did about it:**
- **A weak comparison.** One weak transcript reader would make listening look better than it is. Six transcript readers answered the same questions; the app's reader also answered from the words alone, and measured voice pitch is a comparison with no model. Pitch is compared at the same listening budget, never against the review thresholds.
- **An easy majority answer.** When most exchanges share one label, matching it is easy. Every question is compared with always giving the most common label, and the skeptical exchanges each system finds are compared at the same listening budget.
- **Choosing the exchanges.** Exchanges picked after seeing the results could favor one system. No exchange was chosen using Hume's answers or my labels.
- **Different inputs.** I labeled the five questions on the justice's turn alone, the same audio Hume receives. That gives Hume access to the delivery I judged. The readers receive the whole exchange, including counsel's reply, which gives them more conversational context. This compares different systems and inputs, not audio as the only difference.
- **Knowing the cases.** The readers' training data could include the rulings in the cases argued in November 2025. The readers see roles, not names, and the reference is my labels, not the rulings. A reader could still recognize a familiar case from its words, and this test does not show how the app does on new cases.
- **Clarity and side.** Transcript readers cannot directly hear recording quality. Each system that answers the five questions supplies its own clarity answer, so different exchanges can pass each system's clarity check. Measured pitch uses the words-and-timing reader's check. All systems share the same side attribution, so an incorrect side can affect every system's gap. The side reader's answers are also compared separately with my labels.
- **A small reference set.** One person labeled the exchanges, in four cases, and exchanges from the same hearing are related. The test does not show that other listeners would agree, or how the app does on a fund's future cases.

## Results

Hume's terms of service (section 4.2(g)) do not allow publishing performance information about the service, so this README has no agreement counts or per-system results. They are in the submission email and on the Agreement page; the measured latency is in the email.

## In production

![After Argument in a fund's stack: the argument is posted, each justice's turn is cut and sent to Hume, the transcript reader gives the side, the fund's records and the rule set an action, the review queue goes to the portfolio manager and analyst, and a person decides](docs/harness.png)

- **Trigger**: the Court streams argument audio live and posts the recording and the transcript the same day. For each argued case tied to a fund position, a job aligns the transcript to the recording, cuts each justice's turn and each exchange, and sends one request per justice turn with the same five questions, a few at a time, well under Hume's limit of 600 requests a minute.
- **Combine**: Hume's shares give the listening judgments: skeptical, impatient, open, forceful, and how much can be understood. The transcript reader gives which side's position is discussed. The fund's records give the side it backs and the size of the position, which orders cases with the same action. The rule turns them into a gap and an action per case.
- **Act**: the portfolio manager and the analyst covering the position get the queue that evening, with the exchanges to play. A language model could draft the memo from the rule's action, Hume's shares and the flagged exchanges. A person decides whether to reopen the review.
- **Latency and cost**: recorded for each request and summed per argument. At published prices and median usage, an exchange costs about $0.003 with the reader's side call, so an argument of 100 exchanges costs about 30 cents; it runs as a batch once the recording is posted.
- **Reliability**: completed answers are stored with their run ID and question set and cached by request and audio hash. Production would set aside the cache after a model update and answer the labeled exchanges again. Upload and ask uses Hume's SDK with up to two retries for HTTP 408, 409, 429, 5xx and connection-establishment errors. Timeouts and mid-request disconnects are not retried in this configuration. Hume bills successful requests and does not bill rejected 4xx requests ([billing](https://dev.hume.ai/audio-decisions/docs/billing)). Billing after other failures is not specified there. The prototype accounts for logical requests rather than individual retry attempts, so its local ledger can undercount usage. Production would account for each attempt separately. A file the page cannot read is refused with a plain message, and a silent part is skipped and marked.
- **Monitoring and drift**: latency per request, billed tokens and cost per argument, the share of exchanges each check drops, and each justice's average skeptical share, per argument. If the questions, the kind of audio or the model change, the labeled exchanges are run again and the thresholds checked before the new answers are used ([interpreting answers](https://dev.hume.ai/audio-decisions/docs/interpreting-answers)). An analyst labels a small sample each month.
- **Voice pipelines**: no agent speaks in a courtroom, so Pipecat and LiveKit are not used. The Court's live stream could feed the same cutter during the argument, for a fund that wants the queue before the recording is posted.

## What the portfolio manager reports up

Each term, to the fund's leadership: worthwhile investment reviews per analyst hour, compared with ordinary research at the same analyst-hours budget. A review is worthwhile if it raises a material issue for the investment thesis, even if the fund keeps the position unchanged. The pilot also records worthwhile reviews each workflow missed, needless reviews and the exposure reviewed before each ruling.

## A false alarm against a miss

A needless review consumes analyst time and the portfolio manager's attention. [eFinancialCareers' 2025 survey](https://www.efinancialcareers.com/news/hedge-fund-working-hours) calculated 2024 hourly pay of about $86 for hedge fund analyst-equivalents, $237 on average and $801 for managing director-equivalents, usually portfolio managers. A full review takes an analyst's hours and the portfolio manager's time, so its cost is a multiple of one hour. These are pay benchmarks, not the fund's full cost of a review.

A missed review can cost much more if an earlier reassessment would have improved the investment decision. A study of Supreme Court decisions affecting publicly traded firms found statistically significant abnormal returns in 79 of the 211 cases it tested, averaging 4.4 percent over two trading sessions ([Katz et al., 2017](https://arxiv.org/abs/1508.05751)). This does not measure the loss a timely review could have avoided.

The fund's position size, incremental review cost and the value of any change in exposure determine whether an additional review is worthwhile. Those numbers come from the customer in the pilot.

At 5 points the analyst listens to the exchanges shown, which takes minutes. At 10 points the rule recommends a full investment review. The lower threshold makes the inexpensive listening step available before committing more analyst time. I also checked the gaps produced by rearranging exchanges between the two sides within each justice. The figures are in my email to Hume and on the app's Review queue page.

## Week one

Shadow mode on the fund's watch list for the current sitting: the queue runs each argument day, the analyst covering the cases labels about 50 exchanges to set the thresholds, and records whether each review the queue suggested was worthwhile. Data needed from the fund: the positions with their case numbers, the investment thesis, the side each one depends on and its size, and the analysts' past review decisions. Before using the queue to direct live investment research, the fund evaluates it alongside ordinary research at the same analyst-hours budget and compares the worthwhile reviews each finds. An analyst also checks a sample of positions neither workflow flagged.

## Next idea

Bankruptcy court hearings. At contested hearings on restructuring plans, asset sales and financing, the judge questions the parties, and court orders can move the debtor's stock and bonds. After the judge in PG&E's bankruptcy ordered mediation, its shares rose as much as 26 percent intraday and its 2034 unsecured notes gained 2.25 cents on the dollar ([Bloomberg Law](https://news.bloomberglaw.com/bankruptcy-law/pg-e-stock-bonds-rally-after-judge-orders-debt-mediation), October 29, 2019). Bankruptcy judges often rule orally from the bench ([Credit Slips](https://creditslips.org/2021/06/28/whats-up-with-oral-opinions-in-bankruptcy/), June 28, 2021), and a ruling given at the hearing leaves no time to act before it. So the idea needs hearings where the judge reserves the ruling and the recording is posted before the decision; no count of how often that happens was found. The courts in Delaware and New Jersey post recordings of many hearings on PACER ([Delaware](https://www.deb.uscourts.gov/digital-audio-cmecf), [New Jersey](https://www.njb.uscourts.gov/content/accessing-audio-files-pacer)), which charges $2.40 per audio file ([fee schedule](https://www.uscourts.gov/court-programs/fees/electronic-public-access-fee-schedule)). S&P Global Market Intelligence's count of US corporate bankruptcy filings reached 785 in 2025, its highest since 2010 ([Monitor Daily](https://www.monitordaily.com/sp-u-s-corporate-bankruptcy-filings-accelerate-further-in-december-2025/), January 12, 2026). I would test whether the judge's delivery adds information beyond the transcript and helps distressed-debt analysts find disputed issues worth reviewing before a pending ruling. Octus already sells buy-side firms live reporting on hearings ([Octus](https://octus.com/solutions/opportunistic-credit-solution/)); a search found no product that scores how the judge sounds. I think the distressed and special-situations desks of event-driven funds would pay for it from the same research budget, because they already pay for coverage of these hearings; the test is whether listening adds what that coverage misses.

## Cost

Hume's published price is $0.47 per million input tokens. Through December 2, 2026, the app's request ledger records 401 completed Hume calls and 1,038,400 input tokens, equivalent to $0.49 at that price. Other model calls recorded in the ledger total $9.84. The ledger (`data/court/cache/ledger.jsonl`) is kept locally and excluded from the repository.

## Limits

- Hume's answers estimate how listeners would respond, without providing an explanation. Neither the answers nor the resulting gap establishes what a justice thinks or the likelihood of any ruling.
- One labeler, 48 exchanges, in four cases. The test measures how well each system finds skeptical delivery in single exchanges; whether the ranked queue improves a fund's review decisions has not been tested with a portfolio manager, and needs a pilot.
- The pages read every case from the petitioner's side and use the same position size for every case: $17.6 million, the median of the 39 stock positions in The Arbitrage Fund's August 31, 2026 holdings report to the SEC ([filing](https://www.sec.gov/Archives/edgar/data/1105076/000141036826106368/NPORT_WIX2_96885759_0826.htm)), about 2 percent of that merger-arbitrage fund's $886 million in net assets. No fund's actual positions in these cases are used. In a fund's own deployment, the side and position size would come from its records. For a fund on the respondent's side, the gap changes sign.
- The three pending cases were selected from this term's recorded arguments, not from a fund's holdings.
- The deployed app uses the project's Hume key for live listening until January 7, 2027 at 9:00 AM Eastern. After that, Upload and ask returns saved answers for the three sample turns only and says so.
- The public app limits live uploads per hour from one network address and the Hume tokens it counts per day, both held in memory, and keeps a lifetime token count on the server's own disk. All three start again from zero when the free host restarts or redeploys.

## Run it

Put the variables below in `.env`, which is never committed.

Saved evaluation answers are excluded from the public repository. They are loaded only on the deployed app, which needs the access code, and can be sent to Hume privately to reproduce the results. Without them, a copy of this repository runs every page, but the queue shows no scores and the tests that need them are skipped.

```
docker build -t after-argument .
docker run --rm -p 8000:8000 --env-file .env after-argument                         # the app, at http://localhost:8000
docker run --rm -v "$PWD":/srv -w /srv after-argument python -m pytest -q -p no:cacheprovider   # the tests
```

| Variable | What it does |
|---|---|
| `HUME_API_KEY` | The Hume key. Only the server reads it. |
| `AA_ACCESS_CODE`, `AA_SECRET` | The reviewer access code, and the secret that signs its cookie. |
| `AA_KEY_EXPIRES` | When the key stops working (ISO time); after it, Upload and ask serves saved answers only. |
| `AA_DAILY_TOKENS` | Hume tokens Upload and ask counts per day before it refuses more (default 1,000,000, enough for more than ten 10-minute uploads). Each request counts once, at Hume's estimate before it is sent, then at the tokens Hume billed. |
| `AA_HUME_LIFETIME` | The most Hume tokens this copy counts before it refuses more (default 950,000). |
| `AA_LABEL_FILES` | The label files for the Agreement view, separated by `:`. Unset, the view shows no figures. |
| `AA_LABELING`, `AA_LABELS_DIR` | Turn on the labeling pages on a local copy, and where the labels are written. |
| `AA_SAVED_DIR` | Where the saved model answers are read when they are not in `data/court/answers` (default `/etc/secrets`, where the host mounts secret files). |
| `AA_CACHE_DIR`, `AA_PURPOSE` | Where answers and the cost ledger are kept, and the run name written beside each billed call. |

## Credits and licenses

Recordings and transcripts: Supreme Court of the United States ([argument audio](https://www.supremecourt.gov/oral_arguments/argument_audio.aspx), [transcripts](https://www.supremecourt.gov/oral_arguments/argument_transcript.aspx)). Word timings: faster-whisper with Whisper base.en. Pitch: Praat through Parselmouth. Audio judgments: Hume's Audio Decision API. Code: MIT.
