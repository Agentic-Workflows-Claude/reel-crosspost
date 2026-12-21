# reel-crosspost

Post one vertical video to **Instagram Reels**, a **Facebook Page** and **YouTube Shorts** at the time you choose, from one row in a CSV queue.

Part of [Agentic Workflows](https://github.com/Agentic-Workflows-Claude): workflows that define the repeatable steps once, so an AI agent running them only handles what is new each time.

## Why this exists

Cross-posting a Reel by hand, or by asking an AI agent to do it from scratch, repeats the same work every time: open three apps, upload, write captions, pick the time, check it went out. Most of that never changes.

This workflow splits the job in two:

| Part | Who does it | Changes each time? |
| --- | --- | --- |
| Add a row: video link, caption, time, platforms | You, or an agent following [AGENT.md](AGENT.md) | Yes |
| Approve the row (`status` = `approved`) | You | Yes |
| Check the row, upload to each platform, wait for processing, publish, record ids, retry safely | This code, on a schedule | No |

The agent's only job is the first row. Everything else is fixed code, so a run costs no AI credits at all.

## How it works

```
queue.csv row (approved, due)
   │
   ├─ validate: https link, time zone, caption limits, video spec
   │
   ├─ Instagram: create REELS container → wait for FINISHED → media_publish
   ├─ Facebook:  start upload → hosted file_url → wait → finish (PUBLISHED)
   └─ YouTube:   refresh token → download → resumable upload (#Shorts)
   │
   └─ post ids written back to queue.csv after every platform
```

- **Runs on a schedule** with GitHub Actions every 30 minutes, or by hand.
- **Free:** uses each platform's own official API with your own app credentials. No paid scheduler.
- **Nothing is posted twice.** Each platform's post id is saved the moment it exists, and a row that already has an id for a platform skips it. If a platform takes a video but its answer is lost (a timeout after the upload was sent), the row stops in `check` status instead of retrying, so you can look before anything is sent again.
- **Nothing goes out unapproved.** Only rows with `status` = `approved` are posted, and runs are dry runs until you turn posting on.

## The queue

`queue.csv`, one row per video (see [queue.example.csv](queue.example.csv)):

| Column | What to put |
| --- | --- |
| `id` | Any unique name, e.g. `reel-001` |
| `status` | `draft` while you work on it, `approved` when it may go out. The runner sets `done`, `partial`, `failed` or `check` |
| `publish_at` | When to post, **with a time zone**: `2026-12-24T20:00:00+05:30` |
| `platforms` | Any of `ig;fb;yt` |
| `video_url` | A public **https** link to the MP4 file itself (Meta fetches it from its own servers). A share page such as a Drive preview won't work |
| `caption` | Used on Instagram and Facebook, and as the YouTube description. Hashtags become YouTube tags |
| `yt_title` | Optional. Otherwise the caption's first line is used, with `#Shorts` added when it fits |
| `ig_media_id`, `fb_video_id`, `yt_video_id` | Filled in by the runner |
| `attempts`, `last_error` | Filled in by the runner |

Extra columns you add are kept.

Row statuses after a run:

- `done`: posted everywhere it lists.
- `partial`: posted on some platforms; the rest are retried on the next run.
- `failed`: three real errors on a platform (bad token, rejected video). Fix it and set `approved` again.
- `check`: a platform may have the post but didn't confirm. Look at that account, add the post id if it went out (or leave it empty), then set `approved` again.

## Quick start

```bash
git clone <your copy of this repo> && cd reel-crosspost
pip install .
cp queue.example.csv queue.csv        # then edit it
python -m crosspost validate --check-urls --probe
python -m crosspost run               # dry run: shows what would be posted
```

When the dry run looks right, put your credentials in a `.env`-style environment (see [.env.example](.env.example)) and run `python -m crosspost run --live`.

### On GitHub Actions

1. Add the credentials below as repository **secrets** (Settings → Secrets and variables → Actions).
2. Commit your `queue.csv`.
3. Run the **crosspost** workflow by hand once with **live** unticked, and read the log.
4. To post on schedule, add the repository **variable** `CROSSPOST_LIVE` = `true`.

The run commits post ids back to `queue.csv`. Scheduled runs are skipped until `CROSSPOST_LIVE` is `true`, so they use no Actions minutes before then. Every 30 minutes stays inside the 2,000 free minutes a month that private repositories get; public repositories don't pay for minutes. GitHub pauses scheduled workflows in public repositories with no activity for 60 days.

## Credentials (all free)

Leave a platform's values empty to skip it.

**Instagram** (`IG_USER_ID`, `IG_ACCESS_TOKEN`): an Instagram Business account linked to a Facebook Page, and a Meta app with `instagram_content_publish` (or `instagram_business_content_publish`). Your own accounts work while the app is in development mode; other people's accounts need Meta's app review.

**Facebook Page** (`FB_PAGE_ID`, `FB_PAGE_TOKEN`): a Page access token with `pages_manage_posts`, `pages_read_engagement` and `pages_show_list`. A Page token made from a long-lived user token does not expire. Your video host must let Facebook's crawler (`facebookexternalhit`) fetch the file.

**YouTube** (`YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`): an OAuth client in your own Google Cloud project with the YouTube Data API enabled, and a refresh token for the `youtube.upload` scope. Google locks uploads from API projects that haven't passed YouTube's free compliance audit to **private**; set `YT_PRIVACY=private` until yours has, and publish from YouTube Studio.

`GRAPH_API_VERSION` defaults to `v26.0`.

## Limits worth knowing

| Platform | Limit (from the platform docs) |
| --- | --- |
| Instagram | 100 API posts per rolling 24 hours (`python -m crosspost quota`); Reels tab needs 9:16, 5–90 s, ≤ 100 MB, H.264/HEVC; caption ≤ 2,200 characters, ≤ 30 hashtags |
| Facebook Page | 30 API Reels per rolling 24 hours; 9:16, 3–90 s |
| YouTube | Daily upload quota per Google Cloud project; titles ≤ 100 characters, no `<` or `>` |

## Using it with an AI agent

[AGENT.md](AGENT.md) is a short brief you can hand to Claude or another agent. It only adds and checks queue rows, which is the small part that changes, and leaves approval to you. [WORKFLOW.md](WORKFLOW.md) describes the workflow itself: trigger, inputs, steps and outputs.

## Development

```bash
pip install ".[test]"
python -m pytest -q
```

Tests use a scripted fake HTTP session, so they never touch a real account.

## References

- Meta: [Instagram content publishing](https://developers.facebook.com/docs/instagram-platform/content-publishing/), [Facebook Reels publishing](https://developers.facebook.com/documentation/video-api/guides/reels-publishing)
- Google: [YouTube videos.insert](https://developers.google.com/youtube/v3/docs/videos/insert), [quota costs](https://developers.google.com/youtube/v3/determine_quota_cost)
- The split between fixed steps and agent steps follows [GitHub Agentic Workflows](https://github.github.com/gh-aw/introduction/how-they-work/): keep deterministic work in plain automation, keep the agent to the parts that need judgment, and route its output through a human check before anything goes out.

## License

MIT
