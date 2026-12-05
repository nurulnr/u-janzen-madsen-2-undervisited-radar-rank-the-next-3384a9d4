[![make.fun](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![rank](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/rank.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)
[![reward](https://make.fun/badge/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/nurulnr/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4/reward.svg)](https://make.fun/bounty/u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4)

# Undervisited Radar — Roblox breakout forecaster

A Python forecaster for the make.fun bounty
`u-janzen-madsen-2-undervisited-radar-rank-the-next-3384a9d4`: it reads one
snapshot of Roblox game records and writes a ranked shortlist of at most ten
games under 25,000 total visits most likely to pass 100,000 visits within the
30 days after the snapshot.

## How it forecasts

Each game is scored by projecting its daily visits 30 days ahead:

- **Sustained level.** The level a game is really running at is the smallest
  of its last three daily counts. A single huge day is a spike that fades, so
  the minimum — not the mean — is what the projection starts from. A very
  young launch with only a couple of days on record uses the smallest day it
  has.
- **Staying growth.** The daily growth rate is the median of all pairwise
  log-slopes between days with visits (a Theil-Sen fit). A median over pairs
  is deaf to one-day spikes and to one quiet day, unlike a straight line fit.
  The rate is clipped to at most 20% a day.
- **Growth window.** Growth does not run forever. A game's growth is
  projected for a window whose length grows with its staying power — the
  share of its visits that became favorites and its average session length —
  and then the daily level is held flat for the rest of the 30 days.
- **The pick.** A game's projected total is its visits so far plus the
  projected next 30 days. Games whose projection reaches 100,000 visits,
  strongest first, make the list, at most ten.

**Quiet weeks.** Some weeks nothing breaks out, and any pick at all scores
zero there. A week is called quiet when the whole platform is flat (total
visits of the last seven days under 1.08x the seven before) and the typical
eligible game is shrinking (median growth rate under −1% a day). On a quiet
week the answer is the empty list.

The program is deterministic: no randomness, no clock, no network, and ties
break on the game id, so two runs write the same bytes.

## Run it

The grader runs one case at a time: it mounts the case at `/input/<id>.in`
and reads the answer from `/output/<id>.out`.

```sh
mkdir -p out
MAKEFUN_INPUT_DIR=examples/input MAKEFUN_OUTPUT_DIR=out python3 main.py
```

## Local grade

On the 13 public examples the entry passes 12 of 13 (92 of 100 dev points):
the worked example and 11 of the 12 practice snapshots pass at their bars;
the one miss is a quiet week with two breakouts, scored 0.387 against a 0.4
bar. Every case runs in about 0.06 s, far inside the 2 s cap, and two runs
write identical bytes.

## Files

- `main.py` — the forecaster (the entrypoint)
- `LICENSE` — MIT
