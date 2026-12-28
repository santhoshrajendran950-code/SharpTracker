# Followed-wallet bet emails (followwatch)

Emails one person every time a followed Polymarket trader places a bet. First wallet: GetsOnBase
(`0x018d6c652ca2f1d428a1186faafcf03b537eac8a`). Added 2026-12-28 at Santhosh's request:
every bet, any size, pregame or live, none of the big board's filters.

**Files:** `production/followwatch.py`, `production/run-followwatch.sh`,
`production/launchd/com.nightlyline.followwatch.plist` (runs every 60 s; host `~/.nightly-line`).
Recipient comes from `FOLLOW_EMAIL_TO` (set in the plist on the host, never the subscriber BCC list).

**One bet = one email.** Fills on the same outcome token and side join one bet while they keep
coming (GetsOnBase rests orders that fill in ~35 pieces over ~5 min). The email goes when fills
pause 60 s or 2 min after the first fill, whichever first. If later fills at least double the
bet, one "added" follow-up goes out, then nothing more for that bet. Same token again after 6 h
of silence = a new bet.

**Replay, Nov 4 to Dec 13 2026 (2,404 fills):** 56 bets -> 56 bet emails + 15 follow-ups
(~2 a day). Median email 2.1 min after the first fill; the first email carries ~61% of the
bet's final dollars.

**Sleep / outage:** nothing runs while the host is asleep. The first run after wake bundles any
bet first seen more than 30 min late into one "placed while the watcher was off" email; it reads
back at most 2 days. 15 failed runs in a row (~15 min) send one failure email.

**Data-api:** `/v2/activity?user=&type=TRADE&start=`, cursor paging with every filter resent.

**Server move:** stdlib Python + bash/perl, no macOS-only calls. On Linux run
`* * * * * FOLLOW_EMAIL_TO=... /path/run-followwatch.sh` from cron (or a systemd timer), with
`sendmail.sh` / `deploy/mailer.py` configured (Resend or SMTP); the `claude -p` Gmail fallback
only exists on the Mac.

    python3 followwatch.py --seed   # mark everything current as already sent (first install)
    python3 followwatch.py --dry    # show what would be sent

## 2026-12-28: look-alike traders added

Santhosh asked to be emailed when any of the look-alikes from `research/lookalike` trades.
`TRADERS` in followwatch.py lists 8 traders over 11 wallets; an operator's wallets are one
trader, so the same bet from both is one email. Sells are emailed too ("SOLD").

Expected email volume, from each trader's last 30 days (Nov 28 to Dec 28) through the same rules:

| Trader | Bets | Follow-ups | Emails/day | Busiest day | Median bet |
|---|---|---|---|---|---|
| Notradecopy/GamblingAddict12345 (0x5213 + 0xeaac) | 1,642 (248 sells) | 162 | 60 | 101 | $51 |
| 1l2ihj34li12u34 (0xb52e) | 182 | 50 | 7.7 | 20 | $5,880 |
| HyugaPS (0xce81) | 59 | 5 | 2.1 | 8 | $5,134 |
| DelidelaDele (0x95c6) | 21 | 7 | 0.9 | 6 | $1,769 |
| OhWhenTheReds (0x918b) | 2 | 0 | 0.1 | 2 | $21,283 |
| GetsOnBase, 0x7ad7, 14-wallet network (2 wallets watched) | 0 | 0 | 0 | 0 | |

Python: the wrapper runs `$PYTHON` (plist sets /usr/bin/python3). The Mac's PATH python3
is 3.8, which lacks zoneinfo; that broke every run from 13:20 to 15:00 on Dec 28 (the failure
email fired at 13:32).
