"""Undervisited Radar: rank the next Roblox breakout.

Reads one snapshot of game records and writes a ranked shortlist of at most
ten eligible games (under 25,000 total visits) most likely to pass 100,000
visits within the 30 days after the snapshot.

How it forecasts
----------------
Every game is scored by projecting its daily visits 30 days ahead:

* Sustained level.  The level a game is really running at is the smallest of
  its last three daily counts.  A single huge day is a spike that fades, so
  the minimum -- not the mean -- is what the projection starts from.  A very
  young launch with only a couple of days on record uses the smallest of the
  days it actually has, because there is no longer history to lean on.
* Staying growth.  The daily growth rate is the median of all pairwise
  log-slopes between days with visits (a Theil-Sen fit).  A median over pairs
  is deaf to one-day spikes and to one quiet day, unlike a straight line fit
  through the raw counts.  The rate is clipped to the range the practice
  snapshots support: a game is never credited with more than 20% a day.
* Growth window.  Growth does not run forever.  A game's growth is projected
  for a window whose length grows with its staying power -- the share of its
  visits that became favorites and its average session length -- and then the
  daily level is held flat for the rest of the 30 days.  Strong, well-liked
  games keep climbing for up to a month; weak ones stall after a few days.
* The pick.  A game's projected total is its visits so far plus the projected
  next 30 days.  Games whose projection reaches 100,000 visits, strongest
  first, make the list, at most ten.

Quiet weeks.  Some weeks nothing breaks out, and any pick at all scores
zero there.  A week is called quiet when the whole platform is flat (total
visits of the last seven days under 1.08x the seven before) and the typical
eligible game is shrinking (median growth rate under -1% a day).  On a quiet
week the answer is the empty list.

The program is deterministic: no randomness, no clock, no network, and ties
break on the game id, so two runs write the same bytes.
"""

import json
import math
import os
import sys

# A game breaks out at 100,000 total visits; only games under 25,000 may be
# picked.  These are the brief's numbers, not tuning.
BREAKOUT_VISITS = 100000
ELIGIBLE_UNDER = 25000
FORECAST_DAYS = 30
MAX_PICKS = 10

# Growth rate credited per day, clipped to what the practice snapshots show.
GROWTH_MIN = -0.05
GROWTH_MAX = 0.20

# Growth window in days: base length, plus a bonus per point of favorite
# share above 3%, plus a bonus per minute of session length above 10.
WINDOW_BASE = 14.0
WINDOW_PER_FAVORITE = 40.0
WINDOW_FAVORITE_ZERO = 0.03
WINDOW_PER_SESSION_MIN = 0.4
WINDOW_SESSION_ZERO = 10.0
WINDOW_MIN = 5
WINDOW_MAX = 30

# Quiet-week gate: platform drift under this, and median eligible growth
# under this, together mean nothing is likely to break out.
QUIET_PLATFORM_DRIFT = 1.08
QUIET_MEDIAN_GROWTH = -0.010


def median(values):
    """Median of a non-empty list of numbers."""
    ordered = sorted(values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return float(ordered[middle])
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def robust_growth(daily):
    """Median pairwise log-slope over the days that had visits.

    Each pair of days with visits gives one estimate of the daily growth
    rate; the median of those estimates is the game's staying growth.  A
    one-day spike moves only the pairs that touch it, so it cannot steer the
    median the way it steers a least-squares line.
    """
    days = [i for i, visits in enumerate(daily) if visits > 0]
    if len(days) < 3:
        return 0.0
    slopes = []
    for a in range(len(days)):
        for b in range(a + 1, len(days)):
            first = days[a]
            second = days[b]
            slopes.append(
                (math.log(daily[second]) - math.log(daily[first]))
                / (second - first)
            )
    return median(slopes)


def sustained_level(game):
    """The daily level a game is really running at.

    The smallest of the last three daily counts: a spike day cannot inflate
    it, and a game that is fading shows its low day.  A young launch with
    fewer than three days on record uses the smallest day it has.
    """
    daily = game["daily_visits"]
    recent = daily[-3:]
    nonzero_recent = [visits for visits in recent if visits > 0]
    if len(nonzero_recent) >= 3:
        return float(min(recent))
    nonzero_all = [visits for visits in daily if visits > 0]
    young = game.get("days_since_release", 99) <= 4 or len(nonzero_all) <= 3
    if nonzero_recent and young:
        return float(min(nonzero_recent))
    return 0.0


def growth_window(game):
    """How many days a game's growth keeps compounding.

    Built from staying power: the favorite share and the session length.
    A game nobody favorites and nobody stays in stalls quickly; a game
    people favorite and play long keeps climbing.
    """
    visits = max(1, game["visits"])
    favorite_share = game.get("favorites", 0) / visits
    session = game.get("avg_session_min", 0.0)
    window = (
        WINDOW_BASE
        + WINDOW_PER_FAVORITE * (favorite_share - WINDOW_FAVORITE_ZERO)
        + WINDOW_PER_SESSION_MIN * (session - WINDOW_SESSION_ZERO)
    )
    return max(WINDOW_MIN, min(WINDOW_MAX, window))


def projected_total(game):
    """Projected total visits 30 days after the snapshot.

    The sustained level compounds at the robust growth rate for the growth
    window, then holds flat for the remaining days.
    """
    level = sustained_level(game)
    if level <= 0:
        return 0.0
    rate = robust_growth(game["daily_visits"])
    rate = max(GROWTH_MIN, min(GROWTH_MAX, rate))
    window = growth_window(game)
    running = level
    coming = 0.0
    for day in range(1, FORECAST_DAYS + 1):
        if day <= window:
            running *= math.exp(rate)
        coming += running
    return game["visits"] + coming


def week_is_quiet(games):
    """True when the snapshot looks like a week where nothing breaks out.

    Two platform-wide signs have to agree: the platform as a whole is flat
    or falling, and the typical eligible game is shrinking.  Either sign
    alone also shows up in quiet-but-live weeks, so both are required.
    """
    if not games:
        return True
    first_week = sum(sum(g["daily_visits"][:7]) for g in games)
    second_week = sum(sum(g["daily_visits"][7:]) for g in games)
    if first_week <= 0:
        return True
    drift = second_week / first_week
    if drift >= QUIET_PLATFORM_DRIFT:
        return False
    eligible = [g for g in games if g["visits"] < ELIGIBLE_UNDER]
    if not eligible:
        return True
    typical = median([robust_growth(g["daily_visits"]) for g in eligible])
    return typical < QUIET_MEDIAN_GROWTH


def rank_snapshot(snapshot):
    """The ranked shortlist for one snapshot, strongest pick first."""
    games = snapshot.get("games", [])
    if week_is_quiet(games):
        return []
    scored = []
    for game in games:
        if game["visits"] >= ELIGIBLE_UNDER:
            continue
        total = projected_total(game)
        if total >= BREAKOUT_VISITS:
            scored.append((total, game["id"]))
    # Strongest projection first; the id breaks ties so the order is fixed.
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [game_id for _, game_id in scored[:MAX_PICKS]]


def find_case_files(input_dir):
    """The snapshot files in a directory, as (case id, path) pairs."""
    found = []
    for name in sorted(os.listdir(input_dir)):
        if name.endswith(".in"):
            found.append((name[:-3], os.path.join(input_dir, name)))
    return found


def locate_input():
    """Where the snapshot lives: the grader's /input, an argument, or ./input."""
    candidates = []
    if len(sys.argv) > 1:
        candidates.append(sys.argv[1])
    candidates.append(os.environ.get("MAKEFUN_INPUT_DIR", ""))
    candidates.append("/input")
    candidates.append("input")
    for candidate in candidates:
        if candidate and os.path.isdir(candidate):
            return candidate
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return os.path.dirname(sys.argv[1]) or "."
    return "/input"


def locate_output():
    """Where the answer goes: the grader's /output, an argument, or ./output."""
    candidates = []
    if len(sys.argv) > 2:
        candidates.append(sys.argv[2])
    candidates.append(os.environ.get("MAKEFUN_OUTPUT_DIR", ""))
    candidates.append("/output")
    candidates.append("output")
    for candidate in candidates:
        if candidate:
            os.makedirs(candidate, exist_ok=True)
            return candidate
    return "/output"


def main():
    input_dir = locate_input()
    output_dir = locate_output()
    cases = find_case_files(input_dir)
    if not cases and len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        cases = [
            (
                os.path.basename(sys.argv[1])[:-3]
                if sys.argv[1].endswith(".in")
                else os.path.basename(sys.argv[1]),
                sys.argv[1],
            )
        ]
    for case_id, path in cases:
        with open(path, "r", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        picks = rank_snapshot(snapshot)
        answer = {"ranked": picks}
        out_path = os.path.join(output_dir, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(answer) + "\n")


if __name__ == "__main__":
    main()
