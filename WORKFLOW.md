---
name: reel-crosspost
version: 0.1.0
trigger:
  schedule: "*/30 * * * *"   # GitHub Actions, see .github/workflows/crosspost.yml
  manual: true
inputs:
  queue: queue.csv            # one row per video
outputs:
  - post id per platform, written back to the row
  - row status: done | partial | failed | check
platforms: [instagram_reels, facebook_page_reels, youtube_shorts]
agent_steps: [add_row]        # everything else is fixed code
human_gates: [approve_row, resolve_check]
cost_per_run: no AI credits; free platform APIs
---

# Workflow: cross-post a Reel

## Trigger

Every 30 minutes, or by hand. A run looks for rows that are `approved` (or `partial`) and whose `publish_at` has passed.

## Steps

1. **Validate** every row. A row with an error is skipped and the error is written to `last_error`. Checks: https video link, `publish_at` with a time zone, known platforms, caption limits (2,200 characters, 30 hashtags, 20 mentions). Optional: the link serves a video file under 100 MB; ffprobe spec check (9:16, 5–90 s, H.264/HEVC).
2. **For each platform the row lists that has no post id yet:**
   - Instagram: create a `REELS` container from `video_url`, poll `status_code` until `FINISHED` (10 minutes at most), then `media_publish`.
   - Facebook Page: start a `video_reels` upload session, pass `video_url` as `file_url`, wait for the upload to complete, then finish with `video_state=PUBLISHED`.
   - YouTube: exchange the refresh token, download the video, resumable upload with a title (`#Shorts` added), description, tags from hashtags, `selfDeclaredMadeForKids=false`.
3. **Save** the post id to the row straight away.
4. **Settle** the row: `done` when every platform has an id; `partial` while some are left; `failed` after 3 real errors; `check` when a platform may have the post but didn't confirm it.

## Error handling

| What happened | Effect |
| --- | --- |
| Rate limit, quota, 5xx, processing still running | Retried on the next run; no attempt counted |
| 4xx error, container `ERROR` | Attempt counted; `failed` after 3 |
| Timeout or dropped connection after a publish request was sent | Row set to `check`; never retried automatically |
| Connection never opened | Retried once at once, then on the next run |

## Human gates

- A person sets `status` to `approved`. Nothing in `draft` is ever posted.
- A person resolves `check` rows after looking at the account.
- Scheduled posting is off until the repository variable `CROSSPOST_LIVE` is `true`.

## Agent step

Only adding rows. See [AGENT.md](AGENT.md).
