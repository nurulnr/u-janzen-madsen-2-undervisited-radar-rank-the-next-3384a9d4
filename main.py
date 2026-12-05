"""Spot the next Roblox breakout from a single snapshot.

Each snapshot is a JSON object holding a list of game records. For every
game sitting below 25,000 total visits, this program works out how many
visits it should have 30 days from now, and prints the names of the ones
expected to cross 100,000 visits, most likely first, no more than ten.

The forecast is built from three separate judgements about a game:

* How busy it really is day to day. A single huge day is usually a
  fluke that fades, so the forecast starts from the quietest of the last
  three days instead of the average. A game that launched only days ago
  has no three-day history, so it starts from the quietest day it has.
* How fast it is durably growing. The growth rate is the middle value
  of the log-slope between every pair of days that saw any visits at
  all -- a Theil-Sen estimate. Because it is a median over pairs, one
  viral day or one dead day cannot drag the rate around the way a
  fitted line would. The rate is never credited above +20% a day and
  never below -5% a day.
* How long the growth lasts. Growth compounds only for a window whose
  length depends on staying power: the share of visits that turned
  into favorites and the average session length. After that window the
  daily level is frozen for the rest of the 30 days.

One more check happens at the level of the whole week. Some weeks
simply produce no breakout, and guessing in such a week scores nothing.
A week is treated as dead when the platform overall is flat -- the
latest seven days totalling less than 1.08 times the seven before them
-- and the typical eligible game is shrinking by more than 1% a day.
On a dead week the answer is an empty list.

Nothing here is random, clock-driven or networked, and ties are broken
first by the higher starting level and then by game id, so the same
snapshot always produces the same output bytes.
"""

import json
import math
import os
import sys

# A breakout means reaching this many visits; only games below this many
# visits can be picked; the forecast looks this many days ahead; the
# answer lists at most this many games.
BREAKOUT_AT = 100_000
PICK_BELOW = 25_000
LOOKAHEAD_DAYS = 30
LIST_AT_MOST = 10

# No game is ever credited with growing faster than this per day, or
# shrinking faster than this per day.
FASTEST_GROWTH = 0.20
FASTEST_SHRINK = -0.05

# The growth window, in days: it opens at 14 days, gains 40 days for
# each point of favorites share above 3%, and 0.4 days for each minute
# of session length above 10 minutes, and is always kept between 5 and
# 30 days.
WINDOW_OPEN = 14.0
WINDOW_PER_FAVORITE = 40.0
FAVORITE_REFERENCE = 0.03
WINDOW_PER_SESSION_MINUTE = 0.4
SESSION_REFERENCE = 10.0
WINDOW_SHORTEST = 5.0
WINDOW_LONGEST = 30.0

# The dead-week test: platform growth below this factor, together with a
# typical eligible growth rate below this per day, means an empty answer.
DEAD_WEEK_DRIFT = 1.08
DEAD_WEEK_TYPICAL_RATE = -0.010


def median_of(values):
    """Middle value of a non-empty list, averaging the middle two if even."""
    ranked = sorted(values)
    count = len(ranked)
    middle = count // 2
    if count % 2:
        return float(ranked[middle])
    return (ranked[middle - 1] + ranked[middle]) / 2.0


def steady_growth(daily):
    """The game's durable daily growth rate from its visit history.

    Every pair of days that had visits yields one estimate: the log
    change between them divided by the days between them. The median
    of all those estimates is the rate. Days with no visits give no
    estimate and are skipped; with fewer than three visited days there
    is nothing solid to read, so the rate is zero.
    """
    visited = [day for day, count in enumerate(daily) if count > 0]
    if len(visited) < 3:
        return 0.0
    estimates = []
    for first in range(len(visited)):
        for second in range(first + 1, len(visited)):
            start_day = visited[first]
            end_day = visited[second]
            estimates.append(
                (math.log(daily[end_day]) - math.log(daily[start_day]))
                / (end_day - start_day)
            )
    return median_of(estimates)


def starting_level(record):
    """The daily level the forecast grows from.

    Normally the lowest of the last three daily counts, which needs
    all three of those days to have had visits. A fresh launch --
    released within the last four days, or with three or fewer visited
    days in total -- instead uses the lowest visited day among its last
    three. Any other game with a dead day in its last three has no
    level to grow from and starts at zero.
    """
    daily = record["daily_visits"]
    if not daily:
        # A record with no visit history at all has no level to grow
        # from, however fresh it claims to be.
        return 0.0
    recent = daily[-3:]
    recent_live = [count for count in recent if count > 0]
    if len(recent_live) >= 3:
        return float(min(recent))
    visited_total = [count for count in daily if count > 0]
    fresh_launch = (
        record.get("days_since_release", 99) <= 4 or len(visited_total) <= 3
    )
    if recent_live and fresh_launch:
        return float(min(recent_live))
    return 0.0


def growth_window(record):
    """How many days the game's growth keeps compounding.

    Staying power decides it: the fraction of visits that became
    favorites, and the average session length. A game nobody favorites
    and nobody stays in stops climbing after a few days; one that
    players love and linger in can keep climbing for up to a month.

    The inputs are kept inside what they can mean -- a favorites share
    outside 0..1 or a negative session length can only come from a
    broken record, and neither is allowed to stretch or shrink the
    window past what real staying power would give.
    """
    visits = max(1, record["visits"])
    favorite_share = record.get("favorites", 0) / visits
    favorite_share = max(0.0, min(1.0, favorite_share))
    session = max(0.0, record.get("avg_session_min", 0.0))
    window = (
        WINDOW_OPEN
        + WINDOW_PER_FAVORITE * (favorite_share - FAVORITE_REFERENCE)
        + WINDOW_PER_SESSION_MINUTE * (session - SESSION_REFERENCE)
    )
    return max(WINDOW_SHORTEST, min(WINDOW_LONGEST, window))


def projected_visits(record):
    """Total visits the game is expected to have 30 days from now.

    The starting level compounds at the durable rate, clipped to its
    allowed range, for the growth window, then stays flat for the days
    that remain; the visits over the next 30 days are added to the
    visits the game already has.
    """
    level = starting_level(record)
    if level <= 0:
        return 0.0
    rate = steady_growth(record["daily_visits"])
    rate = max(FASTEST_SHRINK, min(FASTEST_GROWTH, rate))
    window = growth_window(record)
    current = level
    coming = 0.0
    for day in range(1, LOOKAHEAD_DAYS + 1):
        if day <= window:
            current *= math.exp(rate)
        coming += current
    return record["visits"] + coming


def is_quiet_week(records):
    """True when the snapshot looks like a week with no breakout in it.

    Both platform-wide signs have to agree: the platform as a whole is
    flat or falling, and the typical eligible game is shrinking. One
    sign alone also turns up in quiet-but-live weeks, so a single sign
    is never enough to answer with an empty list.
    """
    if not records:
        return True
    earlier_week = sum(sum(record["daily_visits"][:7]) for record in records)
    later_week = sum(sum(record["daily_visits"][7:]) for record in records)
    if earlier_week <= 0:
        return True
    drift = later_week / earlier_week
    if drift >= DEAD_WEEK_DRIFT:
        return False
    eligible = [record for record in records if record["visits"] < PICK_BELOW]
    if not eligible:
        return True
    typical = median_of([steady_growth(record["daily_visits"]) for record in eligible])
    return typical < DEAD_WEEK_TYPICAL_RATE


def rank_breakouts(snapshot):
    """The ranked shortlist for one snapshot, likeliest pick first."""
    records = snapshot.get("games", [])
    if is_quiet_week(records):
        return []
    picks = []
    for record in records:
        if record["visits"] >= PICK_BELOW:
            continue
        total = projected_visits(record)
        if total >= BREAKOUT_AT:
            # The starting level travels with the pick: when two
            # projections tie exactly, the one resting on the higher
            # sustained daily level is the more reliable bet, so it
            # ranks first.
            picks.append((total, starting_level(record), record["id"]))
    # Strongest projection first; a tied projection goes to the higher
    # starting level, and the id breaks whatever tie is left so the
    # order is fixed.
    picks.sort(key=lambda pick: (-pick[0], -pick[1], pick[2]))
    return [game_id for _, _, game_id in picks[:LIST_AT_MOST]]


def find_input_dir():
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


def find_output_dir():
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


def list_cases(directory):
    """The snapshot files in a directory, as (case id, path) pairs."""
    found = []
    for name in sorted(os.listdir(directory)):
        if name.endswith(".in"):
            found.append((name[:-3], os.path.join(directory, name)))
    return found


def run():
    source = find_input_dir()
    dest = find_output_dir()
    cases = list_cases(source)
    if not cases and len(sys.argv) > 1 and os.path.isfile(sys.argv[1]):
        name = os.path.basename(sys.argv[1])
        case_id = name[:-3] if name.endswith(".in") else name
        cases = [(case_id, sys.argv[1])]
    for case_id, path in cases:
        with open(path, "r", encoding="utf-8") as handle:
            snapshot = json.load(handle)
        answer = {"ranked": rank_breakouts(snapshot)}
        out_path = os.path.join(dest, case_id + ".out")
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(answer) + "\n")


if __name__ == "__main__":
    run()
