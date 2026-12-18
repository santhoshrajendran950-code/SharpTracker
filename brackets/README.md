# Brackets

Build a bracket for a playoff or tournament, and see what it is worth. Log in to
save brackets and share them by link. Standard-library Python and plain
JavaScript, nothing to install. If the project's Odds API key is present
(`production/oddskey.py`), sportsbook prices are blended in; without it the app runs
on Polymarket alone.

    python3 brackets/server.py        # http://localhost:8787
    python3 -m unittest tests/test_brackets.py
    python3 brackets/feeds.py nfl     # print the live field, strengths and fit

Accounts and brackets are in `~/.bracket-app/brackets.db` (set `BRACKETS_HOME` to
move it), never in the repo.

## Tournaments

NFL, College Football Playoff, NBA, NHL, MLB, men's March Madness, and the men's and
women's singles at all four tennis majors. "Build your own" takes any names. Any
event can be resized from 4 to 128 teams, with any team in any slot, or filled by
pasting a draw.

- **NFL, NBA, NHL:** seeded from today's standings. The NBA play-in is not modeled.
- **CFP:** the official 12-team field.
- **March Madness and tennis:** the top teams or players by title odds until you paste
  the real draw.
- **A major whose winner market isn't listed yet** says so, and opens by itself once it is.

## How a price is made

1. **Futures to strengths.** Title odds are Polymarket and the median sportsbook,
   averaged after taking out each one's margin (`engine.fair`). Each team gets one
   strength, fitted to the title odds, the conference winner odds and every
   "reach this round" market at once (`engine.fit`). A market quoting under 60% of the
   field is skipped. Futures also price the chance of missing the playoffs, so that is
   divided out first: a team at 0.15% to win it all but 9% to get in is about 1.7%
   once it is in.
2. **Matchups.** The first of these that applies:
   the final result; a line you set; the posted moneyline (Polymarket and the median
   sportsbook, including early lines on matchups that may not happen), if the game is
   inside the tournament dates; otherwise the difference in strength plus home advantage.
   Series are worked out game by game from the current series score, and a moneyline
   in a series is turned into a series price.
3. **The bracket.** The product of your picks' chances, as fair American odds. There
   is no house cut in any number here, so a sportsbook would pay less.
4. **Expected points** uses 10, 20, 40, 80... per round, and the chance each pick
   reaches and wins its round. NFL reseeding is computed exactly.

Home advantage is an assumption per sport (`home` in `tournaments.py`), not a fit.

## Limits

- Polymarket prices are midpoints. Quotes more than 10 cents wide are ignored. If under
  60% of a field is quoted, prices fall back to last season's records and the page says
  so. MLB is in that state as of December 2026.
- Sportsbook calls spend Odds API credits: one per league every 12 hours for title odds,
  and one an hour for moneylines while a tournament is on and the app is in use.
- Title, conference and round markets don't always agree. The fit splits the difference, so a
  team can be a point or two off its title price.
- Finals are treated as neutral, since the host isn't known ahead of time.
- Tennis results aren't tracked match by match. Beaten players drop out when their
  futures go to zero.
- `tournaments.py` holds the season years and dates. Update it once a year.

## Shareable mockup

`python3 brackets/mockup/build.py out.html` bakes the current CFP prices into one
static, phone-first page for showing people. Prices are frozen at build time, and it
has no accounts: a finished bracket has a short code that opens it on another phone.
It carries only the blended odds, not the sportsbooks' own quotes.

## Putting it online

It listens on this machine only. Before opening it up: put it behind HTTPS and set
`BRACKETS_SECURE=1`; add a password reset (there is none, and no email is collected);
make the login limiter read the proxy's client address, since it counts by IP; and check
the data terms of Polymarket and ESPN for public use.
