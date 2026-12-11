# Fair rotation

Open **Sports & Rotation → Rotation**, set **Maximum content wait (seconds)**, and click **Save Sport Settings**. The setting accepts whole seconds from 1 to 86,400. The default is 300 seconds, including when loading an older configuration. The key is `maximum_content_wait_seconds` in `/etc/uls/settings.json` on system installations. Configuration backup and restore include it with the other sport settings.

Each eligible game, standings competition or division, clock, weather, countdown, sports news source, custom RSS feed, and enabled plugin has its own idle slot. Idle slots normally start with the longest-waiting content. The favorite sport breaks ties (including the first turn), and appearance spacing can influence the order when the remaining slots fit within the wait target. A favorite does not repeatedly jump ahead of longer-waiting content; the maximum wait is a ceiling, not a delay before plugins or other content can appear. Per-sport game durations, standings durations, news headline duration and scrolling speed, and plugin display durations apply to their respective slots. Clock, weather, and countdown use the global interval inherited from the MLB rotation seconds setting. Standings sections share their competition or division's slot.

Team selection modes govern game eligibility. Standings season and league settings, countdown date and window, enabled feeds, and the availability of cached data determine which supplemental pages can appear. Under **Content & News**, the headline duration controls each news source's display slot. In **Horizontal ticker** mode the source label stays fixed, and the first long headline can extend the slot so its tail becomes readable. As soon as a headline completes one pass, the next headline from the same feed starts if time remains; subsequent headlines never extend the slot. Short headlines stay centered for three seconds, and in **Paged** mode long headlines advance through their pages before moving to the next headline. If the feed is exhausted, it wraps to the first headline. The next source appearance starts after the last successfully displayed headline. Sports and custom RSS feeds have independent positions, and an active slot uses a stable snapshot even if the background cache refreshes.

## Interruptions and capacity

Scoring alerts can preempt any normal screen. An opt-in scheduled plugin override takes precedence over scoring alerts, live games, and idle content during its configured window. Live games rotate across all eligible fixtures before the board returns to idle content. After an interruption, an eligible active idle slot resumes with its remaining display time. The next choice considers the time other sources spent waiting. A game observed moving from live to final retains an idle presentation opportunity after live priority clears. Delay, postponement, suspension, and rescheduling policies still determine which fixture cards are eligible.

**Minimum cycle** is the sum of the current eligible idle slot durations. When it exceeds **Maximum content wait**, the capacity warning means a full rotation cannot meet the target. The board keeps the configured durations and gives longest-waiting sources the next turns. Live games, alerts, frame publication time, and unavailable providers can add elapsed wait even when the minimum cycle fits. Continuous live play can keep idle content overdue until the next idle opportunity.

## Troubleshooting on the dashboard

Open **Dashboard → Rotation selection → Eligible sources and last display**. Compare the current source with the eligibility list.

- **Absent source.** Check that it is enabled and eligible for the current season, game selection, or countdown window. Check cache diagnostics for missing or failed data and Plugin Manager for disabled or quarantined plugins.
- **Never displayed.** No frame for this source has been published during its current eligibility period. A freshly available source will show this status until its first successful publication.
- **Overdue.** The elapsed wait reached the target. Check for live or scoring priority, provider failures, and a capacity warning. For persistent over-capacity idle rotation, review the enabled content or configured durations.
- **Last display.** The dashboard shows the local date and time of the first successfully published frame in the most recent slot. Polling and scrolling do not update this value. The authenticated `/api/rotation-status` endpoint returns Unix epoch seconds for these timestamps and reports active live game sources separately.

The browser and matrix consume the same published content. A successful publication confirms a software frame was available to the matrix worker. Verify physical output on the panel if the board preview looks correct and the panel has a problem.

## Runtime architecture

The configurator owns a single frame publisher. It collects candidates from cached sport adapters, standings, time and weather, countdown, news and registered plugins. Stable keys identify candidates across refreshes. The scheduler tracks monotonic elapsed time independently of the wall clock used by diagnostics. The publisher confirms a slot only after the atomic framebuffer write succeeds. Browser requests read the last published frame without advancing the scheduler. Scoring alerts keep their own event queue, and live fixtures use a separate priority rotation with per-game durations. Standalone preview callers retain their existing rotation entry points.
