"""Rank the next Roblox breakout from one snapshot.

The snapshot is a JSON object with a list of game records.  For every game
under 25,000 total visits this program projects how many visits it will have
30 days later, and writes the up-to-ten games whose projection reaches
100,000 visits, likeliest first.

The projection has three ingredients:

* A *floor level*: the lowest of the game's last three daily counts.  One
  big day is usually a spike that fades, so the floor -- not the average --
  is the level the forecast grows from.  A launch only a few days old uses
  the lowest day it actually has.
* A *durable rate*: the median of every pairwise log-slope between days
  that had visits (a Theil-Sen slope).  Taking the median over all pairs
  keeps one spike day, or one dead day, from steering the rate the way a
  least-squares line would let it.  The rate is capped at +20% a day and
  floored at -5% a day.
* A *runway*: the number of days the growth keeps compounding, set by how
  much the game is liked -- its favorites share and its average session
  length.  After the runway the daily level is held flat for the rest of
  the 30 days.

There is one week-level guard.  Some weeks nothing breaks out at all, and
there any pick scores zero.  A week counts as dead when the platform as a
whole is flat (the last seven days total under 1.08x the seven before them)
and the middle eligible game is shrinking (its durable rate under -1% a
day).  On a dead week the answer is the empty list.

Everything is deterministic: no randomness, no clock, no network.  A tied
projection goes to the higher floor level, and the game id breaks whatever
tie is left, so two runs of the same snapshot write the same bytes.
"""

import json
import math
import os
import sys

# The brief's own numbers: a breakout is 100,000 visits, only games under
# 25,000 may be picked, the horizon is 30 days, the list holds at most 10.
TARGET_VISITS = 100_000
ELIGIBLE_BELOW = 25_000
HORIZON_DAYS = 30
MAX_RANKED = 10

# The daily rate a game is ever credited with, in either direction.
RATE_FLOOR = -0.05
RATE_CAP = 0.20

# The runway, in days: 14 days to start, plus 40 days for each point of
# favorites share above 3%, plus 0.4 days for each minute of session length
# above 10 minutes, clamped to the range 5..30.
RUNWAY_START = 14.0
RUNWAY_PER_FAVORITE = 40.0
FAVORITE_BASE = 0.03
RUNWAY_PER_SESSION_MIN = 0.4
SESSION_BASE = 10.0
RUNWAY_MIN = 5.0
RUNWAY_MAX = 30.0

# The dead-week guard: platform drift below this, together with a median
# eligible rate below this, means nothing is likely to break out.
DEAD_DRIFT = 1.08
DEAD_MEDIAN_RATE = -0.010


def middle(numbers):
    """The median of a non-empty list of numbers."""
    ordered = sorted(numbers)
    n = len(ordered)
    half = n // 2
    if n % 2:
        return float(ordered[half])
    return (ordered[half - 1] + ordered[half]) / 2.0


def durable_rate(daily):
    """Median pairwise log-slope of the days that had visits.

    Every pair of days with visits gives one estimate of the daily growth;
    the median of those estimates is the game's durable rate.  Days with
    zero visits carry no slope and are left out; fewer than three days with
    visits means no rate can be read, so the rate is zero.
    """
    live = [i for i, count in enumerate(daily) if count > 0]
    if len(live) < 3:
        return 0.0
    slopes = []
    for a in range(len(live)):
        for b in range(a + 1, len(live)):
            earlier = live[a]
            later = live[b]
            slopes.append(
                (math.log(daily[later]) - math.log(daily[earlier]))
                / (later - earlier)
            )
    return middle(slopes)


def floor_level(game):
    """The daily level the forecast grows from.

    The lowest of the last three daily counts when all three had visits.
    A very young launch -- released within four days, or with three or
    fewer days that had visits at all -- falls back to the lowest recent
    day it actually has.  Anything else with a dead recent day has no
    floor to grow from and forecasts zero.
    """
    daily = game["daily_visits"]
    tail = daily[-3:]
    live_tail = [count for count in tail if count > 0]
    if len(live_tail) >= 3:
        return float(min(tail))
    live_all = [count for count in daily if count > 0]
    fresh = game.get("days_since_release", 99) <= 4 or len(live_all) <= 3
    if live_tail and fresh:
        return float(min(live_tail))
    return 0.0


def runway_days(game):
    """How many days the game's growth keeps compounding.

    Set by staying power: the share of visits that became favorites and
    the average session length.  A game nobody favorites and nobody stays
    in stalls after a few days; a well-liked, long-played game keeps
    climbing for up to a month.

    The inputs are clamped to what they can mean: a favorites share
    outside 0..1 or a negative session length can only come from a
    malformed record, and neither may stretch or shrink the runway
    past what real staying power allows.
    """
    total = max(1, game["visits"])
    liked = game.get("favorites", 0) / total
    liked = max(0.0, min(1.0, liked))
    session = max(0.0, game.get("avg_session_min", 0.0))
    days = (
        RUNWAY_START
        + RUNWAY_PER_FAVORITE * (liked - FAVORITE_BASE)
        + RUNWAY_PER_SESSION_MIN * (session - SESSION_BASE)
    )
    return max(RUNWAY_MIN, min(RUNWAY_MAX, days))


def forecast_total(game):
    """Projected total visits 30 days after the snapshot.

    The floor level compounds at the durable rate for the runway, then
    stays flat for the remaining days; the sum of the next 30 days is
    added to the visits the game already has.
    """
    level = floor_level(game)
    if level <= 0:
        return 0.0
    rate = durable_rate(game["daily_visits"])
    rate = max(RATE_FLOOR, min(RATE_CAP, rate))
    runway = runway_days(game)
    today = level
    ahead = 0.0
    for day in range(1, HORIZON_DAYS + 1):
        if day <= runway:
            today *= math.exp(rate)
        ahead += today
    return game["visits"] + ahead


def week_is_dead(games):
    """True when the snapshot looks like a week where nothing breaks out.

    Both platform-wide signs must agree: the platform as a whole is flat
    or falling, and the middle eligible game is shrinking.  Either sign on
    its own also shows up in quiet-but-live weeks, so one alone is not
    enough to answer with an empty list.
    """
    if not games:
        return True
    earlier_week = sum(sum(game["daily_visits"][:7]) for game in games)
    later_week = sum(sum(game["daily_visits"][7:]) for game in games)
    if earlier_week <= 0:
        return True
    drift = later_week / earlier_week
    if drift >= DEAD_DRIFT:
        return False
    eligible = [game for game in games if game["visits"] < ELIGIBLE_BELOW]
    if not eligible:
        return True
    typical = middle([durable_rate(game["daily_visits"]) for game in eligible])
    return typical < DEAD_MEDIAN_RATE


def shortlist(snapshot):
    """The ranked shortlist for one snapshot, likeliest pick first."""
    games = snapshot.get("games", [])
    if week_is_dead(games):
        return []
    candidates = []
    for game in games:
        if game["visits"] >= ELIGIBLE_BELOW:
            continue
        total = forecast_total(game)
        if total >= TARGET_VISITS:
            # The floor travels with the pick: when two projections tie
            # exactly, the one resting on the higher sustained daily
            # level is the more reliable bet, so it ranks first.
            candidates.append((total, floor_level(game), game["id"]))
    # Strongest projection first; a tied projection goes to the higher
    # floor, and the id breaks whatever tie is left so the order is fixed.
    candidates.sort(key=lambda pick: (-pick[0], -pick[1], pick[2]))
    return [game_id for _, _, game_id in candidates[:MAX_RANKED]]


def input_dir():
    """Where the snapshots live.

    A directory given on the command line wins, then the
    MAKEFUN_INPUT_DIR environment variable, then the grader's /input,
    then a local ./input directory, then the directory of a single input
    file given on the command line.
    """
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        return sys.argv[1]
    env_dir = os.environ.get("MAKEFUN_INPUT_DIR", "")
    if env_dir and os.path.isdir(env_dir):
        return env_dir
    if os.path.isdir("/input"):
        return "/input"
    if os.path.isdir("input"):
        return "input"
    if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        return os.path.dirname(sys.argv[1]) or "."
    return "/input"


def output_dir():
    """Where the answers go.

    A directory given as the second argument wins, then the
    MAKEFUN_OUTPUT_DIR environment variable, then the grader's /output,
    then a local ./output directory.
    """
    if len(sys.argv) > 2 and sys.argv[2]:
        os.makedirs(sys.argv[2], exist_ok=True)
        return sys.argv[2]
    env_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "")
    if env_dir:
        os.makedirs(env_dir, exist_ok=True)
        return env_dir
    if os.path.isdir("/output"):
        return "/output"
    os.makedirs("output", exist_ok=True)
    return "output"


def case_files(directory):
    """The snapshot files in a directory, as (case id, path) pairs."""
    found = []
    for name in sorted(os.listdir(directory)):
        if name.endswith(".in"):
            found.append((name[:-3], os.path.join(directory, name)))
    return found


def main():
    source = input_dir()
    dest = output_dir()
    cases = case_files(source)
    if not cases and len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        name = os.path.basename(sys.argv[1])
        case_id = name[:-3] if name.endswith(".in") else name
        cases = [(case_id, sys.argv[1])]
    for case_id, path in cases:
        with open(path, "r", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        answer = {"ranked": shortlist(snapshot)}
        out_path = os.path.join(dest, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(answer) + "\n")


if __name__ == "__main__":
    main()
