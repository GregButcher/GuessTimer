# GuessTimer – Open Questions & Suggestions

Answers here will be folded back into [architecture.md](architecture.md) and [plan.md](plan.md).

> **Status:** all answers below have been folded into architecture.md (draft v2) and plan.md.
> Notes on how each answer was applied are marked with ➜.

## A. Unclear requirements

1. **Two timer values?** The config requirements list both "max time for a given picture"
   and "an integer value for the timer in seconds". Are these the same thing? If not, what is
   the second one for (e.g. auto-advance delay on result screens, time per final-reveal step)?
   _Current assumption:_ one value, `round_time_seconds`.
   Answer: They should be the same timer. A single timer value is needed.

2. **Where do year, location and description come from?** Proposal: a `pictures.json`
   manifest inside the picture folder (see architecture §6). Alternatives: encode in the
   filename, a CSV, or read GPS/date from EXIF. Do you also want a separate **title** besides
   the description?
   Answer: pictures.json is a good solution

3. **Partial guesses.** If the timer runs out and a player set only the year (or only the
   marker), is the whole guess invalid (0 + 0), or should the set part still score?
   Answer: Whole guess is invalid

4. **Unsubmitted but complete guesses.** If a player moved the slider and placed a marker but
   didn't press Submit before the timer ran out – auto-submit (proposed) or invalid?
   Answer: Auto submit is good

5. **Picture order.** Manifest order, or shuffled each game? Use all pictures, or a configurable
   number of rounds?
   Answer: Use all pictures. manifest order is good.

6. **Final reveal order and pace.** Reveal from last place to first (proposed – builds tension)?
   Triggered by a host button for each player (proposed) or automatically every N seconds?
   Answer: Reveal from last place triggered by button press on server side

7. **Late joiners.** Allow joining after the game has started (starting at 0 points), or lobby
   only (proposed; reconnects always allowed)?
   Answer: Lobby only, reconnects allowed.

8. **Ties.** Shared position (proposed) or a tie-breaker (e.g. more total location points,
   or faster submissions)?
   Answer: Share position

## B. Suggested improvements

9. **Location scoring curve.** The linear formula is very forgiving: 1 000 km off → 95 points,
   5 000 km off → 75 points. Everyone will score 80–100 on most pictures, so the location part
   hardly separates players. Options:
   - keep linear (as specified),
   - exponential decay, e.g. `100 · e^(-d / 2000 km)` (1 000 km → 61, 5 000 km → 8),
   - make it configurable (`location_scoring: "linear" | "exponential"`).
     Answer: Use exponential decay. Add a small disclaimer to the lobby screen
     ➜ Rescaled so the worst case (antipode) still scores exactly 0, as originally specified.
     τ = 2000 km by default, configurable (`location_decay_km`). See architecture §10.

10. **Year scoring floor.** Already capped at 0 beyond 100 years – confirm that's intended.
    Optionally a steeper option for narrow ranges (e.g. 2 points per year).
    Answer: Appy an exponential decay here as well.
    ➜ Same curve; worst case = full slider range (`year_max - year_min`) → 0.
    τ = 15 years by default (10 years off ≈ 52 points), configurable (`year_decay_years`).

11. **Map background offline.** OpenStreetMap tiles need internet. A bundled world-countries
    map works fully offline but has less detail (no city names). Is internet guaranteed at the
    party? Could also be a config option (`map_mode: "online" | "offline"`).
    Answer: Let's go with the online option first.

12. **Host security.** Restrict the host screen to the server machine (proposed), or protect it
    with a host key so it can be opened from e.g. a tablet?
    Answer: I want to run the game on a windows remote server. Every user logs into the server with their own account. The clients and the server run on the same machine. So I think restriction can't be made.
    ➜ Correct, a loopback check can't tell host from players here. Instead: a **host key**,
    randomly generated at each server start and printed only in the host's server console
    (or fixed via `host_key` in config). See architecture §13.
    ➜ ⚠ New consequence: on a shared machine players could browse `pictures_dir` and read the
    answers in `pictures.json`. Plan: restrict that folder with NTFS permissions (plan phase 8).

13. **Extras worth considering** (all optional, after MVP):
    - QR code on the host lobby for players to join quickly.
    - "Speed bonus" for early submission.
    - Show distance in km and year difference per player on the results screen (planned).
    - Sounds on the host screen.
    - Persist game state to disk so a server crash doesn't lose the scores.
    - Pause button for the host.
    ➜ No answer → kept as a post-MVP backlog. Distance/year difference per player is part of the MVP.
    QR code is less useful now that everyone joins on the same machine.

14. **Python version.** Only Python 3.12/3.13 are installed on this machine. Code will be kept
    3.10-compatible; should I also test it on a real 3.10 install (needs installing 3.10)?
    Answer: Python 3.10 should be installed now.
    ➜ Confirmed: Python 3.10.11 is available via `py -3.10`.

15. **Naming / look.** The game will use its own name (working title _GuessTimer_) and an
    original Christmas look – mechanics inspired by photo-guessing games, but no copied branding,
    UI or assets from TimeGuessr or similar commercial games.
