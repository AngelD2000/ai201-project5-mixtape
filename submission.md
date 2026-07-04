# Mixtape — Project 5 Submission

---

## AI Usage

I used Claude Code (Claude Sonnet 4.6) throughout this project for codebase orientation and debugging assistance.

**Use 1 — Codebase orientation:** Before touching any bug, I used Claude to explain what each service module was responsible for and what its main functions returned. This helped me understand why `notification_service.py` owns both `rate_song()` and `add_to_playlist()` — because those actions exist primarily to trigger notifications — and how the routes layer relates to the services layer.

**Use 2 — Root cause verification for Bug 1:** I had narrowed the problem to the `elif` branch in `update_listening_streak()` and noticed `today.weekday() != 6` but wasn't certain what value `weekday()` returned for Sunday. I asked Claude to confirm Python's `weekday()` convention (0 = Monday, 6 = Sunday), then verified the interpretation myself by checking the failing test in `test_streaks.py` before making the fix.

---

## Codebase Map

### Main Files

**`app.py`**
Flask app factory. `create_app()` initializes SQLAlchemy, applies config (supports an override dict for testing), and registers four blueprints at their URL prefixes: `/songs`, `/playlists`, `/users`, `/feed`. The factory pattern is what allows tests to spin up isolated in-memory SQLite instances without affecting each other.

**`models.py`**
Defines seven SQLAlchemy models and three association tables:

- `User` — has a `listening_streak` int and `last_listened_at` datetime stored directly on the row; no separate streak table.
- `Song` — has a `shared_by` FK back to User. Tags are many-to-many through `song_tags`.
- `Tag` — simple lookup table, name is unique.
- `Rating` — join between User and Song with a `score` int (1–5). A `UniqueConstraint` on `(user_id, song_id)` enforces one rating per user per song.
- `Playlist` — has an `is_collaborative` flag. Songs are linked through `playlist_entries`.
- `Notification` — stores a `notification_type` string, a human-readable `body`, and a `read` boolean.
- `ListeningEvent` — an append-only log of every listen action with a `listened_at` timestamp.

The `playlist_entries` association table is worth noting: unlike `song_tags` (a plain many-to-many), it has a `position` integer column that gives songs an explicit order within a playlist. This is why `get_playlist_songs()` queries `playlist_entries` directly rather than using the ORM relationship.

The `friendships` table is a self-referential many-to-many on User. Friendships are stored as directed pairs but queried symmetrically via the `primaryjoin`/`secondaryjoin` relationship on the User model.

**`routes/`** — Four Blueprint files, one per domain area:

- `songs.py` — search, song detail, rate (`POST /<id>/rate`), listen (`POST /<id>/listen`)
- `playlists.py` — create playlist, get playlist detail, get songs in playlist, add song to playlist
- `users.py` — user profile, streak lookup, notifications (list + mark-as-read)
- `feed.py` — friends listening now, activity feed

**`services/`** — All business logic lives here. Routes parse and validate input, call a service function, and return the result as JSON. Services own every database write and every business rule.

- `streak_service.py` — `record_listening_event()` logs a listen and delegates to `update_listening_streak()`, which encodes all the streak rules: no change if already listened today, increment if yesterday, reset to 1 if gap.
- `feed_service.py` — `get_friends_listening_now()` filters listening events by a recency threshold and deduplicates to one entry per friend (most recent). `get_activity_feed()` is separate and returns the N most recent events from friends with no time filter.
- `search_service.py` — `search_songs()` does a case-insensitive `ilike` match against title and artist with an outer join on `song_tags`.
- `notification_service.py` — owns `create_notification()` but also owns `add_to_playlist()` and `rate_song()`. These actions live here (rather than in playlist or song services) because their primary side effect is creating a notification.
- `playlist_service.py` — `get_playlist_songs()` queries `playlist_entries` directly and orders by `position` ascending to return songs in the order they were placed in the playlist.

---

### Data Flow — A Friend Rates Your Song

1. Friend sends `POST /songs/<song_id>/rate` with `{user_id, score}` in the request body.
2. `routes/songs.py → rate()` parses the JSON, validates that both fields are present, and calls `notification_service.rate_song(user_id, song_id, int(score))`.
3. `rate_song()` validates the score is in range (1–5), fetches the `Song` and the `User` (rater) from the database.
4. It checks for an existing `Rating` row using a filter on `(user_id, song_id)`. If one exists, it updates the score. If not, it creates a new `Rating`, then fetches the original sharer and calls `create_notification()` for them — unless the rater is the sharer.
5. `create_notification()` inserts a `Notification` row for the sharer with `notification_type="song_rated"` and a human-readable body.
6. The route returns the `Rating` dict with a 201 status.

The sharer can later call `GET /users/<id>/notifications` → `notification_service.get_notifications()` to see the notification, and `POST /users/notifications/<id>/read` to mark it read.

---

### Patterns

**Routes are thin.** Every route function does three things: parse the request, call a service, return JSON. No query logic or business rules appear in `routes/`.

**Notification-triggering actions live in `notification_service.py`.** `add_to_playlist()` and `rate_song()` are defined there rather than in their "natural" service files. This keeps notification creation co-located with the action that triggers it.

**The listening event log is append-only.** There's no update path for `ListeningEvent`. Streaks and feed data are computed from this log at read time rather than stored separately (except for `listening_streak` and `last_listened_at` on `User`, which are cached denormalizations updated on each listen).

---

## Bug Fix Log

### Issue #1 — My listening streak keeps resetting

**How I reproduced it:** Ran `pytest tests/test_streaks.py` and saw the test for a user listening on consecutive days including a Sunday fail — the streak reset to 1 instead of incrementing.

**How I found the root cause:** Followed `POST /songs/<id>/listen` → `record_listening_event()` in `streak_service.py` → `update_listening_streak()`. The `elif` branch that increments the streak had a compound condition. I read both parts: `days_since_last == 1` checks for consecutive days, which is correct. The second part — `today.weekday() != 6` — had nothing to do with whether listening was consecutive, which made it suspicious. I confirmed with Claude that Python's `weekday()` returns 6 for Sunday, then verified by checking the failing test.

**Root cause:** Python's `datetime.weekday()` returns 6 for Sunday. When `update_listening_streak()` ran on a Sunday, `today.weekday() != 6` evaluated to `False`, making the entire `elif` condition `False`. Execution fell through to `else: user.listening_streak = 1`, resetting the streak to 1 even when the user had listened the day before. The bug manifested specifically on Sundays regardless of the user's actual listening history.

**Fix and side-effect check:** Removed `and today.weekday() != 6` from the `elif` condition. Whether today is Sunday is irrelevant to whether yesterday was the last listening day. Checked the `days_since_last == 0` (already listened today, no change) and `else` (gap in listening, reset to 1) branches — neither involves `weekday()` and both remain correct.

---

### Issue #2 — Friends Listening Now shows people from yesterday

**How I reproduced it:** Using the seeded data, a friend's listening event from the previous day still appeared in the "listening now" feed. The response returned that friend even though they hadn't listened recently.

**How I found the root cause:** Followed `GET /feed/<user_id>/listening-now` → `feed_service.get_friends_listening_now()`. The function filters `ListeningEvent` rows by `listened_at >= cutoff`, where `cutoff = datetime.now(timezone.utc) - RECENT_THRESHOLD`. Traced `RECENT_THRESHOLD` to its definition at the top of the file: `timedelta(hours=24)`.

**Root cause:** A 24-hour recency window is too wide for a "listening now" feature. Someone who listened at 2pm yesterday still passes the cutoff at 1pm today, 23 hours later. The feature is named "Friends Listening Now" but the threshold included the entire previous day.

**Fix and side-effect check:** Changed `RECENT_THRESHOLD` to `timedelta(hours=1)`. Checked that `get_activity_feed()` — the other function in the same file — does not use `RECENT_THRESHOLD` at all. It takes a `limit` parameter and returns the N most recent events from friends with no time filter. Changing the constant has no effect on that function.

---

### Issue #4 — I got notified when a friend added my song to a playlist but not when they rated it

**How I reproduced it:** Used the seeded data to rate a song shared by a different user via `POST /songs/<id>/rate`, then checked that user's notifications via `GET /users/<id>/notifications`. No notification appeared.

**How I found the root cause:** Opened `notification_service.py` and compared `add_to_playlist()` and `rate_song()` side by side. `add_to_playlist()` calls `create_notification()` for the song's sharer after adding the song. `rate_song()` had no equivalent call anywhere — it created the `Rating` record and committed, but the function ended without notifying anyone.

**Root cause:** The `rate_song()` function was missing the notification creation step entirely. The `add_to_playlist()` function established the correct pattern; `rate_song()` simply didn't follow it.

**Fix and side-effect check:** Added a `create_notification()` call inside the `else` branch of `rate_song()` — the branch that handles new ratings only. Guarded by a check that the rater is not the same user as the sharer, matching the same guard in `add_to_playlist()`. The re-rating path (`if existing:`) intentionally does not send a second notification — updating a score is not a new event for the sharer. `get_notifications()` and `mark_as_read()` are read paths and are unaffected.

---

### Issue #5 — The last song in a playlist never shows up

**How I reproduced it:** Created a playlist with three songs via the seeded data and called `GET /playlists/<id>/songs`. Only two songs were returned — the last one by position was always missing regardless of how many songs the playlist had.

**How I found the root cause:** Went to `playlist_service.get_playlist_songs()`. The query looked correct — it joined on `playlist_entries`, filtered by playlist ID, and ordered by `position` ascending. The return statement was the problem: `return [song.to_dict() for song in songs[:-1]]`.

**Root cause:** Python's `[:-1]` slice means "all elements except the last one." Every call to `get_playlist_songs()` silently dropped the final song in the ordered list. A playlist with N songs always returned N-1 songs.

**Fix and side-effect check:** Changed `songs[:-1]` to `songs`. The query and ordering logic are unchanged. `get_playlist()` (returns playlist metadata only, no song list) and `get_user_playlists()` (returns playlist dicts without song contents) are separate functions and unaffected.

---

## Regression Tests

Two tests were written that would have caught the bugs before the fixes were introduced.

**`tests/test_feed.py` — `test_friend_listening_two_hours_ago_does_not_appear`**

This test creates a listening event timestamped 2 hours ago and asserts that the friend does not appear in the "Friends Listening Now" feed. Against the buggy code (`RECENT_THRESHOLD = timedelta(hours=24)`), a 2-hour-old event passes the cutoff check (`listened_at >= cutoff`), so the friend would appear and the assertion `bob_id not in friend_ids` would fail. With the fix (`timedelta(hours=1)`), a 2-hour-old event is correctly excluded.

**`tests/test_notifications.py` — `test_rating_a_song_notifies_the_sharer`**

This test calls `rate_song()` with a rater and a song shared by a different user, then asserts that a `"song_rated"` notification exists for the sharer. Against the buggy code, `rate_song()` created the `Rating` record but never called `create_notification()`, so `get_notifications()` returned an empty list and the assertion `"song_rated" in types` would fail. With the fix, the notification is created and the test passes.
