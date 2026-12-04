# After Argument

After Argument listens to the questions each Supreme Court justice puts to each side in a pending case, and tells a fund which court-dependent positions need a fresh investment review before the ruling. It uses Hume's Audio Decision API to judge how each justice's question sounds. It never predicts a ruling.

Live app: the address and the reviewer access code are in the submission email.

## The buyer and the decision

The buyer is the portfolio manager of an event-driven fund holding a position whose value depends on a Supreme Court case: a merger that needs a ruling to close, a company facing a large liability, a regulation under challenge. Between the argument and the ruling, often months apart, the manager decides whether to reopen the investment review on that position.

That decision costs money in both directions. A missed review leaves a position sized for the old view if the ruling goes against it. A needless review takes a senior analyst off other work for a day or more. After Argument gives them a ranked list on the evening of the argument, with the exchanges to play.

## Why a transcript cannot make this decision

The Court posts an official transcript the same day, so every fund can read the words. The words leave out how they were said. "So your position is that the statute covers this?" can be a real request for clarification or open disbelief, and the transcript reads the same either way. Pace, pitch and emphasis change how a listener hears a question. Published research found a statistical relationship between the relative pitch of the justices' questions to each side and their later votes (Dietrich, Enos and Sen, *Political Analysis*, 2019).

After Argument does not try to read votes. It asks a narrower question that a listener can answer and a transcript cannot: toward which side did each justice sound more doubtful?

## The questions

Hume hears one justice's turn at a time: the justice's question alone, cut from the recording by the aligned transcript. Each turn is one request with five questions, always in the same order, and one context that asks raters to judge each quality on its own, says a forceful question is not skeptical for that alone, and rules out guessing votes or motives (`config/listening_questions.json`).

| Question | Answer options | Why these options |
|---|---|---|
| Does the justice sound skeptical of the position being discussed? | Yes / No | The fund's question is whether the bench doubts a side, and the same words can be asked in doubt or in curiosity; a transcript cannot hear which. |
| Does the justice sound impatient? | Yes / No | Clipped, hurried delivery is in the voice, not the words. |
| Does the justice's delivery sound open and exploratory? | Yes / No | A hard question can still be exploratory; asking it separately shows a reviewer when doubt and openness disagree. |
| How forcefully does the justice speak? | Gently / Moderately / Forcefully | The same words can be said at any level; force is loudness and intensity, which a transcript leaves out. |
| How much of the justice's speech can a listener understand? | Almost none / Some / Most / All | The evidence check: a transcript cannot say whether the audio can be heard. |

Which side's position a question discusses depends on the words, so the transcript reader answers it, in a prompt of its own: the answering counsel's, the other side's, neither (a procedural or factual question), or cannot judge. The answering counsel's side is the default; "the other side's" moves the exchange, and "neither" lets a procedural question drop out instead of counting as calm.

## The rule

For a fund on the petitioner's side:

1. An exchange counts only if at least 70 percent of listeners would understand most or all of the justice's speech, and the reader does not say with 70 percent or more that it discusses neither side. Its side is the answering counsel's side, moved to the other side when the reader says with 70 percent or more that the question is about the other side's position.
2. For each justice with at least 3 such exchanges to each side, the justice's gap is the mean skeptical share over those exchanges toward the petitioner's side minus the mean toward the respondent's. The scored set holds each justice's first 3 exchanges to each side, in time order.
3. The case's gap is the mean over those justices; at least 2 justices are needed.
4. A gap of 10 points or more (one point is a one-percentage-point difference in estimated listener shares): **reopen the review**. 5 to below 10: **listen before deciding**, to the exchanges shown. Under 5: **keep monitoring**. Fewer than 2 justices with enough clear exchanges: **not enough evidence**.

Behind each rank the queue shows how many listeners would hear the justices as impatient, as open and as forceful, toward each side. They help a reviewer read the rank; the rule does not use them.

Why 5 and 10: see A false alarm against a miss below. This term, one pending case, Anderson v. Intel, reaches the listening threshold, and none reaches the review threshold.

## The app

Three views, all behind the reviewer access code:

- **Review queue**: three selected cases argued this term and not yet decided, ranked by the rule, each with its gap, its action, and impatient, open and forceful toward each side. Each case opens to the justices scored, every exchange as a playable chip with its skeptical share, and who spoke when in the argument. Below the queue, two of the four cases argued in November 2025 and since decided are listed to check the method, one of them with a single scored justice. In the other two no justice put three clear exchanges to each side, and the page says so. A switch shows the same queue from each transcript reader alone (words and timing, or words only) and from measured pitch.
- **Upload and ask**: one justice's turn, as any audio or video file up to 24 MB and 10 minutes. Every file is converted with ffmpeg to 16 kHz mono WAV. Past 5 minutes a file is split at pauses, or after 5 minutes where no pause is near, and each part is one request, shown with its absolute times. Each answer shows the probability of every option for all five questions. A silent or unreadable file is refused before anything is sent, and a silent part of a long file is not sent. Three justice turns from the evaluation can be downloaded and uploaded; they return their saved answers.
- **Agreement**: each system's answers against my labels, question by question and at a review budget of the top third, with the disagreements listed to play.

## How it was tested

**Three ways of answering, and one measure with no model**, on the same exchanges:

| Judged by | What it uses |
|---|---|
| Transcript reader, words and timing | A language model (Claude Sonnet 5.5) reads the Court's transcript of the whole exchange, with names replaced by roles, each turn's length and the pauses and overlaps between turns, and estimates the share of listeners for each option of the five questions. In a prompt of its own it answers which side's position is discussed. |
| Transcript reader, words only | The same reader gets the transcript words of the whole exchange, without the timing, and answers the five questions; the side comes from the words-and-timing reader. |
| Hume, listening to the voice | Hume answers the five questions from the justice's turn alone; the side comes from the reader. All four take the side from the same reader; the three that answer the five questions go through the same rule. This is the one the app uses. |
| Measured voice pitch | How high each justice's voice runs on the exchange against their own usual pitch (Praat), with no model; the side comes from the reader. |

**What Hume hears.** The justice's turn alone, cut from the exchange by the aligned transcript from the first word to the last, with the natural pauses inside kept. A turn under 5 seconds is centred and padded to 5 seconds with silence only, and each cut's edges were checked for counsel's voice. The readers get the whole exchange, counsel's answer included: its words and timing, or the words alone.

**Six transcript readers.** The same five questions, in the same words and with the same options, went to six readers given the words and timing on the labelled exchanges, so the comparison does not rest on one model. The app's reader also answered from the words alone. Each reader's measured cost is in the submission email.

**The exchanges.** Seven arguments: four argued in November 2025 and since decided, and three argued in October 2026 that were still undecided when I built this. Each argument was aligned to its official transcript, and every justice-to-counsel exchange was cut by one rule: a justice turn of 8 or more words followed directly by counsel, from 0.3 s before the justice's first word to 0.3 s after counsel's last, past 45 s ending at the widest pause between 15 and 45 s, and dropped under 8 s. Each clip was transcribed again at both ends to check the cut. The scored set is every justice with 3 checked exchanges to each side, first 3 per side in time order: 84 exchanges.

**The reference is my labels.** I labelled 48 exchanges: on each, the five questions on the justice's turn alone, the exact file Hume receives, and the side on the whole exchange. No exchange was chosen using Hume's answers or my labels. Results are counts: how many of each system's top answers match my labels, question by question, and how many of the exchanges I heard as skeptical each system puts in its top third.

**What could flatter one system, and what I did about it:**
- A transcript reader cannot hear the audio, so its answer on how much can be understood is a guess, and the clarity check can drop its exchanges for that reason alone. The app says so wherever it happens.
- The readers' training data could include the rulings in the cases argued in November 2025. The reference is my labels, not the rulings, and the readers see roles, not names. This test does not show how the app does on new cases.
- Hume and the transcript readers answered the same five questions. Pitch was measured separately, and its ranking is compared at the same budget, never against the 5 and 10 point thresholds.

## Results

Hume's terms of service (section 4.2(g)) do not allow publishing performance information about the service, so this README has no agreement counts or per-system results. They are in the submission email and on the Agreement page; the measured latency is in the email.

## In production

![After Argument in a fund's stack: the argument is posted, each justice's turn is cut and sent to Hume, the transcript reader gives the side, the fund's records and the rule set an action, the review queue goes to the portfolio manager and analyst, and a person decides](docs/harness.png)

- **Trigger**: the Court streams argument audio live and posts the recording and the transcript the same day. For each argued case tied to a fund position, a job aligns the transcript to the recording, cuts each justice's turn and each exchange, and sends one request per justice turn with the same five questions, a few at a time, well under Hume's limit of 600 requests a minute.
- **Combine**: Hume's shares give the listening judgments: skeptical, impatient, open, forceful, and how much can be understood. The transcript reader gives which side's position is discussed. The fund's records give the side it backs and the size of the position, which orders cases with the same action. The rule turns them into a gap and an action per case.
- **Act**: the portfolio manager and the analyst covering the position get the queue that evening, with the exchanges to play. A language model drafts the memo from the rule's action, Hume's shares and the flagged exchanges. A person decides whether to reopen the review.
- **Latency and cost**: recorded for each request and summed per argument. At published prices an exchange costs about $0.004 with the reader's side call, so an argument of 100 exchanges costs about 40 cents; it runs as a batch once the recording is posted.
- **Reliability**: every answer is stored with its run id and the question set that produced it, and an exchange already answered with the same questions is not sent again (cached by audio hash and questions); after a model update that cache is set aside, so the labelled exchanges are answered again. Busy and server errors are retried after the time Hume gives; an unreadable clip is logged and skipped.
- **Monitoring and drift**: latency per request, billed tokens and cost per argument, the share of exchanges each check drops, and each justice's average skeptical share, per argument. After any model update, the labelled exchanges are run again and the thresholds checked before the new answers are used. An analyst labels a small sample each month.
- **Voice pipelines**: no agent speaks in a courtroom, so Pipecat and LiveKit are not used. The Court's live stream could feed the same cutter during the argument, for a fund that wants the queue before the recording is posted.

## The number the fund reports up

Each term: the share of court-dependent exposure that had a fresh review before its ruling, and, of the reviews the queue started, how many changed the position (resized, hedged or closed).

## A false alarm against a miss

An example with assumed numbers, not a fund's own: a needless review costs about one analyst day, say $1,500. Take a $10 million position that an adverse ruling cuts by 10 percent, a $1 million loss. If a timely review would have led the fund to cut its exposure by a fifth, it avoids about $200,000 of that loss before trading costs, so one missed review costs as much as about 130 needless ones. So the first threshold is low: at 5 points the analyst listens to the exchanges shown, which takes minutes, and chance alone gives a gap that large only about one time in ten in these cases. The second, 10 points, asks for a full review, and chance almost never gives it: none of the 400 ways of splitting Anderson v. Intel's exchanges between the sides reaches it.

## Week one

Shadow mode on the fund's watch list for the current sitting: the queue runs each argument day, the analyst covering the cases labels about 50 exchanges to set the thresholds, and records whether each review the queue suggested was worthwhile. Data needed from the fund: the positions with their case numbers, the investment thesis, the side each one depends on and its size, and the analysts' past review decisions. The queue is compared with the fund's ordinary research before it allocates any analyst time.

## Next idea

FDA advisory committee meetings. The same funds hold biotech positions that depend on the committee's vote; panel members question the sponsor in public, recorded sessions. I would test whether doubt shows in how they ask before it shows in how they vote. Event-driven and healthcare funds would pay for it.

## Where Hume falls short

- It answers about a whole clip, so one speaker's turn has to be cut out first (here by the aligned transcript).
- It does not know which side a question is about; that comes from the transcript.
- Doubt carried by the words alone, such as a statute read aloud in an even voice, is not in the voice; the transcript reader is the check there.
- The thresholds need checking against the customer's own listening labels and review decisions; the shares are not calibrated to a fund's decision out of the box.

## Cost

At Hume's published price of $0.47 per million input tokens, a justice turn bills about 1,700 tokens, about $0.0008. Everything sent to Hume for this project, every question set and test included: 401 requests, 1,038,400 tokens, $0.49. Every language-model call for the project: $9.64. These totals come from the project's cost ledger, which stays outside the repository.

## Limits

- Hume's answers are shares of listeners who would give each answer. They are not the chance of any ruling, and neither is the gap.
- One labeler, 48 exchanges, in four cases. The test measures how well each system finds skeptical delivery in single exchanges; whether the ranked queue improves a fund's review decisions has not been tested with a portfolio manager, and needs a pilot.
- The fund's side (always the petitioner) and the $100,000 exposure are simulated.
- The project's Hume key expires on December 8, 2026 at 4:33 PM Eastern. After that, Upload and ask returns saved answers for the three sample turns only and says so.
- The public app limits each reviewer's requests per hour, held in memory, and the tokens spent per day. On Render's free plan memory and local files are lost when the service sleeps or restarts, so the daily token count and the total counted against the project's lifetime token cap both start again then.

## Run it

Put the variables below in `.env`, which is never committed.

```
docker build -t after-argument .
docker run --rm -p 8000:8000 --env-file .env after-argument                         # the app, at http://localhost:8000
docker run --rm -v "$PWD":/srv -w /srv after-argument python -m pytest -q           # the tests
```

| Variable | What it does |
|---|---|
| `HUME_API_KEY` | The Hume key. Only the server reads it. |
| `AA_ACCESS_CODE`, `AA_SECRET` | The reviewer access code, and the secret that signs its cookie. |
| `AA_KEY_EXPIRES` | When the key stops working (ISO time); after it, Upload and ask serves saved answers only. |
| `AA_DAILY_TOKENS` | Hume tokens Upload and ask may spend per day (default 80,000, enough for one 10-minute upload). Each request counts at Hume's estimate before it is sent, then at the tokens Hume billed. |
| `AA_HUME_LIFETIME` | The most Hume tokens this copy may ever spend (default 950,000), counted the same way in its cost ledger. |
| `AA_LABEL_FILES` | The label files for the Agreement view, separated by `:`. Unset, the view shows no figures. |
| `AA_LABELING`, `AA_LABELS_DIR` | Turn on the labelling pages on a local copy, and where the labels are written. |
| `AA_CACHE_DIR`, `AA_PURPOSE` | Where answers and the cost ledger are kept, and the run name written beside each billed call. |

## Credits and licences

Recordings and transcripts: Supreme Court of the United States ([argument audio](https://www.supremecourt.gov/oral_arguments/argument_audio.aspx), [transcripts](https://www.supremecourt.gov/oral_arguments/argument_transcript.aspx)). Word timings: faster-whisper with Whisper base.en. Pitch: Praat through Parselmouth. Audio judgments: Hume's Audio Decision API. Code: MIT.
