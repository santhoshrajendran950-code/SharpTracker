"""
The competitions: bracket shape, where the futures live, when it is played.

`title`, `section` and `make` are regexes on Polymarket event titles, because
their slugs carry timestamps. `window` bounds which moneylines and results
count as tournament games, so a December regular-season line never prices a
June series. Update the windows and years once a season.
"""
from engine import HOME3, HOME5, HOME7, HOME7_MLB, Layout, rnd


def _two(a, b, seeds):
    return [(c, s) if s else None for c in (a, b) for s in seeds]


# NHL seeds here are 1 = better division winner, 2 = other division winner,
# 3/4 and 5/6 = the 2nd and 3rd of each division, 7/8 = wild cards.
LAYOUTS = {
    "nfl": Layout(_two("AFC", "NFC", [1, None, 4, 5, 3, 6, 2, 7]),
                  [rnd("Wild card", 1, "H"), rnd("Divisional", 1, "H"),
                   rnd("Conference championship", 1, "H"), rnd("Super Bowl")], reseed=True),
    "cfp": Layout([("CFP", s) if s else None for s in
                   [1, None, 8, 9, 4, None, 5, 12, 3, None, 6, 11, 2, None, 7, 10]],
                  [rnd("First round", 1, "H"), rnd("Quarterfinals"), rnd("Semifinals"),
                   rnd("National championship")]),
    "nba": Layout(_two("East", "West", [1, 8, 4, 5, 3, 6, 2, 7]),
                  [rnd("First round", 7, HOME7), rnd("Conference semifinals", 7, HOME7),
                   rnd("Conference finals", 7, HOME7), rnd("NBA Finals", 7)]),
    "nhl": Layout(_two("East", "West", [1, 8, 3, 5, 2, 7, 4, 6]),
                  [rnd("First round", 7, HOME7), rnd("Second round", 7, HOME7),
                   rnd("Conference finals", 7, HOME7), rnd("Stanley Cup Final", 7)]),
    "mlb": Layout(_two("AL", "NL", [1, None, 4, 5, 2, None, 3, 6]),
                  [rnd("Wild card", 3, HOME3), rnd("Division series", 5, HOME5),
                   rnd("League championship", 7, HOME7_MLB), rnd("World Series", 7)]),
}


def _slam(id, name, title, title_re, window):
    return dict(id=id, name=name, tag="tennis", espn=None, best_of=1, home=0.0,
                title=title_re, match=title, window=window)


# Sportsbook title markets on The Odds API, by `book` key.
OUTRIGHT = {"americanfootball_ncaaf": "americanfootball_ncaaf_championship_winner",
            "americanfootball_nfl": "americanfootball_nfl_super_bowl_winner",
            "basketball_nba": "basketball_nba_championship_winner",
            "icehockey_nhl": "icehockey_nhl_championship_winner",
            "basketball_ncaab": "basketball_ncaab_championship_winner"}

EVENTS = [
    dict(id="nfl", name="NFL playoffs", layout="nfl", tag="nfl", espn="football/nfl",
         book="americanfootball_nfl", title=r"^Pro Football: 2027 Champion$",
         advance={0: r"Team to advance to Divisional Round", 1: r"Team to advance to [AN]FC Championship Game"},
         make=r"Team to Make Postseason",
         section={"AFC": r"2027 AFC Champion", "NFC": r"2027 NFC Champion"},
         groups={"American Football Conference": "AFC", "National Football Conference": "NFC"},
         window=("2027-01-09", "2027-02-16"), home=0.25, best_of=1),
    dict(id="cfp", name="College Football Playoff", layout="cfp", tag="cfb",
         espn="football/college-football", title=r"2027 National Champion$", book="americanfootball_ncaaf",
         advance={0: r"CFB Playoffs team to make Quarters", 1: r"CFB Playoffs team to make Semis",
                  2: r"Team to Make National Championship"},
         window=("2026-12-18", "2027-01-27"), home=0.35, best_of=1, season="2026"),
    dict(id="nba", name="NBA playoffs", layout="nba", tag="nba", espn="basketball/nba",
         book="basketball_nba", title=r"^NBA: 2027 Champion",
         advance={0: r"advance to \w+ Conference Semifinals", 1: r"advance to \w+ Conference Finals"},
         make=r"^NBA: Team to Make Playoffs",
         section={"East": r"2027 Eastern Conference Champion", "West": r"2027 Western Conference Champion"},
         groups={"Eastern Conference": "East", "Western Conference": "West"},
         window=("2027-04-17", "2027-06-25"), home=0.32, best_of=7),
    dict(id="nhl", name="Stanley Cup playoffs", layout="nhl", tag="nhl", espn="hockey/nhl",
         book="icehockey_nhl", title=r"^NHL: 2027 Champion",
         advance={0: r"advance to Second Round", 1: r"advance to \w+ Conference Finals"},
         make=r"make the NHL Playoffs",
         section={"East": r"2027 Eastern Conference Champion", "West": r"2027 Western Conference Champion"},
         groups={"Eastern Conference": "East", "Western Conference": "West"},
         window=("2027-04-15", "2027-06-30"), home=0.15, best_of=7),
    dict(id="mlb", name="MLB postseason", layout="mlb", tag="mlb", espn="baseball/mlb",
         title=r"World Series Champion 2027", groups={"American League": "AL", "National League": "NL"},
         window=("2027-09-28", "2027-11-08"), home=0.14, best_of=7),
    dict(id="ncaam", name="March Madness (men)", tag="ncaa-basketball",
         espn="basketball/mens-college-basketball",
         title=r"2027 Men.s College Basketball National Champion", book="basketball_ncaab",
         window=("2027-03-16", "2027-04-07"), home=0.0, best_of=1),
    _slam("ao-m", "Australian Open (men)", "Australian Open", r"2027 Men.s Australian Open Winner", ("2027-01-16", "2027-02-01")),
    _slam("ao-w", "Australian Open (women)", "Australian Open", r"2027 Women.s Australian Open Winner", ("2027-01-16", "2027-02-01")),
    _slam("rg-m", "French Open (men)", "French Open|Roland Garros", r"2027 Men.s (French Open|Roland Garros) Winner", ("2027-05-22", "2027-06-08")),
    _slam("rg-w", "French Open (women)", "French Open|Roland Garros", r"2027 Women.s (French Open|Roland Garros) Winner", ("2027-05-22", "2027-06-08")),
    _slam("wim-m", "Wimbledon (men)", "Wimbledon", r"2027 Men.s Wimbledon Winner", ("2027-06-26", "2027-07-13")),
    _slam("wim-w", "Wimbledon (women)", "Wimbledon", r"2027 Women.s Wimbledon Winner", ("2027-06-26", "2027-07-13")),
    _slam("uso-m", "US Open (men)", "US Open", r"2027 Men.s US Open Winner", ("2027-08-28", "2027-09-14")),
    _slam("uso-w", "US Open (women)", "US Open", r"2027 Women.s US Open Winner", ("2027-08-28", "2027-09-14")),
    dict(id="other", name="Build your own", tag=None, espn=None, title=None,
         window=None, home=0.0, best_of=1),
]
BY_ID = {e["id"]: e for e in EVENTS}
