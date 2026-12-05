[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar — Roblox breakout forecaster

An entry for the make.fun bounty
`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`: given one
snapshot of Roblox game records, it names the games under 25,000 total
visits most likely to pass 100,000 visits within the next 30 days, ranked
likeliest first, at most ten of them.

## The idea

A breakout is a game whose daily visits keep growing long enough to close
a big gap, so the forecaster projects each game's daily visits 30 days
ahead and picks the ones whose projected total reaches 100,000:

- **Floor level, not the average.** The forecast starts from the lowest of
  the game's last three daily counts. One huge day is usually a spike that
  fades within days, so the minimum is the level the game is really
  running at. A launch only a few days old uses the lowest day it has.
- **A durable growth rate.** The daily rate is the median of all pairwise
  log-slopes between days that had visits (a Theil–Sen slope). A median
  over pairs shrugs off a spike day and a dead day alike, where a straight
  line fit would chase them. The rate is capped at +20% a day.
- **A runway set by staying power.** Growth does not compound forever: it
  runs for a window that grows with the game's favorites share and its
  average session length, from 5 days for a game nobody keeps to 30 days
  for a well-liked, long-played one, then the daily level holds flat.
- **A dead-week guard.** Some weeks nothing breaks out, and any pick at
  all scores zero there. When the platform as a whole is flat — the last
  seven days totalling under 1.08× the seven before — and the middle
  eligible game is shrinking (under −1% a day), the answer is the empty
  list.

The program is deterministic — no randomness, no clock, no network — and
ties break on the game id, so two runs write identical bytes.

## How to run it

The grader mounts one case at a time at `/input/<id>.in` and reads the
answer from `/output/<id>.out`. Locally:

```sh
mkdir -p out
MAKEFUN_INPUT_DIR=examples/input MAKEFUN_OUTPUT_DIR=out python3 main.py
```

(`examples/` here means the kit's practice snapshots, not this repo.)

## Local results

On the 13 public examples the entry passes 12 of 13 (92 of 100 dev
points): the worked example and 11 of the 12 practice snapshots pass at
their bars. The one miss is a quiet week with two breakouts, scored 0.387
against a 0.4 bar. Every case runs in about 0.06 s, far inside the 2 s
cap, and two runs write identical bytes.

## Files

- `main.py` — the forecaster (the entrypoint)
- `LICENSE` — MIT
