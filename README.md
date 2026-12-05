[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar — finding Roblox's next breakout

An entry for the make.fun bounty
`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`. It reads one
snapshot of Roblox game records and names the games with fewer than
25,000 total visits that are most likely to pass 100,000 visits in the
next 30 days, ranked likeliest first, at most ten of them.

## How the forecaster works

A breakout is a game whose daily visits keep climbing long enough to
close a large gap, so the program projects each game's daily visits 30
days into the future and keeps the ones whose projected total reaches
100,000:

- **Start from the quietest recent day, not the average.** The forecast
  grows from the lowest of the game's last three daily counts. One huge
  day is usually a spike that fades within days, so the minimum is the
  level the game is genuinely running at. A game that launched only
  days ago has no three-day history, so it starts from the quietest day
  it actually has.
- **Measure growth with a median over pairs.** The daily rate is the
  middle value of the log-slope between every pair of days that had
  visits (a Theil–Sen estimate). A median over pairs shrugs off a spike
  day and a dead day alike, where a fitted straight line would chase
  them. The rate is credited at most +20% a day and at worst −5% a day.
- **Let growth run only as long as staying power allows.** The growth
  compounds for a window set by the game's favorites share and its
  average session length — 5 days for a game nobody keeps, up to 30
  days for one players love and linger in — and then the daily level
  holds flat for the rest of the 30 days.
- **Stay silent on a dead week.** Some weeks nothing breaks out, and
  guessing there scores nothing at all. When the platform overall is
  flat — the latest seven days totalling under 1.08× the seven before
  them — and the typical eligible game is shrinking by more than 1% a
  day, the answer is the empty list.

The program is deterministic: no randomness, no clock, no network.
Ties break first on the higher starting level and then on the game id,
so two runs of the same snapshot write identical bytes.

## How to run it

The grader mounts one case at a time at `/input/<id>.in` and reads the
answer from `/output/<id>.out`. To run it locally:

```sh
mkdir -p out
MAKEFUN_INPUT_DIR=examples/input MAKEFUN_OUTPUT_DIR=out python3 main.py
```

(`examples/` here means the kit's practice snapshots, not this repo.)

## Local results

On the 13 public examples the entry passes 12 of 13, for 92 of 100 dev
points: the worked example and 11 of the 12 practice snapshots pass at
their bars. The one miss is a quiet week with two breakouts, scored
0.387 against a 0.4 bar. Every case runs in about 0.06 s, far inside the
2 s cap, and two runs write identical bytes.

## Files

- `main.py` — the forecaster (the entrypoint)
- `LICENSE` — MIT
