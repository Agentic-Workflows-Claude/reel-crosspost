# Brief for an AI agent: add a video to the cross-post queue

You are adding videos to `queue.csv` for the reel-crosspost workflow. The workflow does the posting itself on a schedule. Your job is only the part that changes each time: filling in a correct row.

## Do

1. Add one row per video with a new unique `id` (e.g. `reel-014`).
2. Set `status` to `draft`. Never set `approved`: the owner approves each row.
3. Set `publish_at` with a time zone offset, in the owner's zone: `2026-12-24T20:00:00+05:30`.
4. Set `platforms` to `ig;fb;yt` unless told otherwise.
5. `video_url` must be a public https link to the MP4 file itself, not a share or preview page.
6. Write `caption`: a hook in the first line, one or two lines of text, a question that invites comments, then up to 10 relevant hashtags. Stay under 2,200 characters and 30 hashtags.
7. Optionally write `yt_title` (100 characters at most, no `<` or `>`). Otherwise the caption's first line is used.
8. Leave the id, `attempts` and `last_error` columns empty.
9. Run `python -m crosspost validate --check-urls --probe` and fix every ERROR before you finish.
10. Report the rows you added, with each one's time and caption, so the owner can approve them.

## Don't

- Don't edit rows that are `approved`, `done`, `partial`, `failed` or `check`.
- Don't run `python -m crosspost run --live` and don't change `CROSSPOST_LIVE`.
- Don't put secrets or tokens in the queue.
