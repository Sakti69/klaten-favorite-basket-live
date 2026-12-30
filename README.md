# Klaten Favorite Basket

[![make.fun · predicted-predictions-week-01](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/Sakti69/klaten-favorite-basket-live/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/Sakti69/klaten-favorite-basket-live/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-predictions-week-01)

Conservative prediction-market paper bot for make.fun
`predicted-predictions-week-01` on predicted.gg.

## Strategy

MPPM(gamma=10) punishes variance, so exposure stays small and diversified:

- Up to 10 binary contracts, each 0.75% of equity (7.5% total cap).
- Favorite side only, priced 0.86-0.96, spread at most 0.02,
  liquidity at least $30,000.
- Contracts resolving inside the race window are preferred (convergence
  toward $1 is the return source); far-dated liquid favorites fill the
  remaining slots.
- Sell at 0.99 (lock in), at 0.65 (cut), or flatten everything before
  the deadline (2027-01-02 20:00 UTC).
- One decision pass per run, cron-friendly (every 6 hours). Every race
  order is tagged `mf1.<commit8>.<n>`.

Prices and instruments come from predicted.gg's own API
(`GET /v1/assets?class=prediction`,
`GET /v1/assets/prediction/<slug>/market`); no external feed is needed.

## Files

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `bot.py` — live paper bot (runs outside the sandbox).
- `bind.py` — bind-by-receipt helper that writes `PREDICTED.json`.
- `PREDICTED.json` — signed bind receipt for the fresh agent.

## Run

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<commit8> BOT_STATE=./bot-state.json \
  python3 bot.py            # one live pass
python3 bot.py --dry-run    # decide only, place nothing
python3 bot.py --flatten    # sell everything held
```

Paper trading only. No API keys or secrets are committed; the key is
read from the environment at run time.

## License

MIT — see `LICENSE`.
