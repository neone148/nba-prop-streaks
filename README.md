# NBA Prop Streaks — daily website

A static NBA prop-streak board with an automated data updater. The page groups qualifying props by team and supports Points, Rebounds, Assists, player/team search, and team filtering.

## Rules already built into the updater

- Individual **points, rebounds, assists** only. No PRA or other combo markets.
- The exact offered over / milestone threshold must have cleared in **8 or more consecutive player appearances**.
- Every game in the qualifying streak must be inside the most recent **30 calendar days in Asia/Manila**.
- The 30-day average uses only completed player appearances in that same window.
- Current sportsbook price must convert to **1.20 decimal odds or higher**.
- Alternate over/under and milestone lines are included when the feed supplies them.
- Players reported as Out / Inactive / Suspended are excluded; other injury statuses are displayed as a note.

A streak is counted across a player's consecutive games in which they appeared. DNPs are not treated as played appearances. Only final games are used for the historical log.

## Data provider and cost

This project uses the BALLDONTLIE NBA API for game logs, schedules, active players, injury status and live player props. Its current documentation lists game player stats under the ALL-STAR tier, while player props and betting odds require the GOAT tier. GOAT is currently listed at **US$39.99/month** for NBA. A 7-day GOAT trial is listed, with a payment method required; check the provider's current price and terms before subscribing.

- API docs: https://docs.balldontlie.io/
- Account/key: https://app.balldontlie.io/

The prop feed is live/current rather than historical. Historical streaks are calculated from the game-log endpoint, not from old odds snapshots.

## Set up the daily website

You need a GitHub account and a BALLDONTLIE GOAT API key for NBA.

1. Create a new **public GitHub repository** and upload the contents of this folder to its root. Keep the `.github/workflows/refresh-nba-props.yml` file and the `scripts/` folder.
2. In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**.
3. Name the secret `BDL_API_KEY` and paste your BALLDONTLIE API key as its value. Never put the key in `index.html`, `app.js`, or any public file.
4. Open **Actions → Refresh NBA prop streaks → Run workflow** once to test the connection and create the first `data/latest.json` snapshot.
5. Open **Settings → Pages**. Set the source to **Deploy from a branch**, select `main` and `/(root)`, then save.
6. GitHub Pages will show the public website URL in the Pages settings panel.

The GitHub Actions workflow refreshes twice daily at approximately **12:00 a.m. and 6:00 a.m. Philippine time** (16:00 and 22:00 UTC). Scheduled GitHub Actions can be delayed during periods of high load. You can also run the workflow manually from the Actions tab. The website's **Reload data** button only reloads the latest published snapshot; it does not spend API credits or trigger the workflow.

## Test locally

The site is static, so it can be previewed with any local web server. From this folder run:

```bash
python -m http.server 8000
```

Then open http://localhost:8000. Before the first successful API refresh, the page displays a setup message rather than fabricated picks.

To refresh data locally (after setting `BDL_API_KEY` in your shell):

```bash
python scripts/refresh_nba.py
```

## Notes and limitations

- The default slate date is the current calendar day in Asia/Manila. The updater fetches U.S.-dated schedule records around that day and filters games by actual tipoff time converted to Manila time.
- The board shows the best available over/milestone price per player, market and line among books returned by the provider. Sportsbook coverage varies by game and market.
- If no prop line is supplied for a player, no entry is generated, even if the player's recent stats look strong.
- Odds can move or disappear after refresh. Verify the line, price, player availability and market rules at the sportsbook before acting.
- This is a statistical screening tool, not a prediction or guarantee.
