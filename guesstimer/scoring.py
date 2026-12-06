"""Pure scoring functions (no I/O, no game state).

Both the year and the location score use a *normalised exponential decay*
(architecture §10): 100 points for a perfect guess, exactly 0 points for the worst
possible guess, rounded up to an integer in between.
"""

import math
from dataclasses import dataclass
from typing import Hashable, List, Mapping, Optional

from guesstimer.config import Config

EARTH_RADIUS_KM = 6371.0088
MAX_DISTANCE_KM = math.pi * EARTH_RADIUS_KM  # distance to the antipode, ~20 015 km
MAX_POINTS = 100

# Guards against float noise such as 72.00000000001 being rounded up to 73.
_ROUNDING_DECIMALS = 9


@dataclass(frozen=True)
class ScoringRules:
    year_min: int
    year_max: int
    year_decay_years: float = 15
    location_decay_km: float = 2000

    @classmethod
    def from_config(cls, config: Config) -> "ScoringRules":
        return cls(
            year_min=config.year_min,
            year_max=config.year_max,
            year_decay_years=config.year_decay_years,
            location_decay_km=config.location_decay_km,
        )

    @property
    def max_year_diff(self) -> int:
        return self.year_max - self.year_min


@dataclass(frozen=True)
class RoundScore:
    valid: bool
    year_score: int = 0
    location_score: int = 0
    year_diff: Optional[int] = None
    distance_km: Optional[float] = None

    @property
    def total(self) -> int:
        return self.year_score + self.location_score


@dataclass(frozen=True)
class RankEntry:
    player_id: Hashable
    total: int
    position: int


def decay(x: float, x_max: float, tau: float) -> int:
    """Normalised exponential decay: 100 at ``x = 0``, 0 at ``x >= x_max``, rounded up."""
    if x_max <= 0 or tau <= 0:
        raise ValueError("x_max and tau must be positive")
    if x <= 0:
        return MAX_POINTS
    if x >= x_max:
        return 0
    floor_value = math.exp(-x_max / tau)
    fraction = (math.exp(-x / tau) - floor_value) / (1 - floor_value)
    points = math.ceil(round(MAX_POINTS * fraction, _ROUNDING_DECIMALS))
    return max(0, min(MAX_POINTS, points))


def year_score(guess: int, actual: int, rules: ScoringRules) -> int:
    return decay(abs(guess - actual), rules.max_year_diff, rules.year_decay_years)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two points in kilometres."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    a = min(1.0, max(0.0, a))  # float noise near the antipode can push a past 1
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def location_score(distance_km: float, rules: ScoringRules) -> int:
    return decay(distance_km, MAX_DISTANCE_KM, rules.location_decay_km)


def score_guess(
    year: Optional[int],
    lat: Optional[float],
    lon: Optional[float],
    actual_year: int,
    actual_lat: float,
    actual_lon: float,
    rules: ScoringRules,
) -> RoundScore:
    """Score one player's guess. A guess missing the year or the location is invalid (0 + 0)."""
    if year is None or lat is None or lon is None:
        return RoundScore(valid=False)
    distance = haversine_km(lat, lon, actual_lat, actual_lon)
    return RoundScore(
        valid=True,
        year_score=year_score(year, actual_year, rules),
        location_score=location_score(distance, rules),
        year_diff=abs(year - actual_year),
        distance_km=distance,
    )


def rank_players(totals: Mapping[Hashable, int]) -> List[RankEntry]:
    """Rank by total, highest first. Ties share a position (1, 2, 2, 4).

    Tied players keep the order in which they appear in ``totals``.
    """
    ordered = sorted(totals.items(), key=lambda item: -item[1])
    ranking: List[RankEntry] = []
    for index, (player_id, total) in enumerate(ordered):
        if ranking and ranking[-1].total == total:
            position = ranking[-1].position
        else:
            position = index + 1
        ranking.append(RankEntry(player_id=player_id, total=total, position=position))
    return ranking


def half_points_at(x_max: float, tau: float) -> float:
    """The miss (years or km) at which the decay curve gives 50 points."""
    return -tau * math.log(0.5 + 0.5 * math.exp(-x_max / tau))


def scoring_disclaimer(rules: ScoringRules) -> str:
    """Short scoring explanation for the lobby screens, generated from the configured curves."""
    half_years = max(1, round(half_points_at(rules.max_year_diff, rules.year_decay_years)))
    half_km = max(100, round(half_points_at(MAX_DISTANCE_KM, rules.location_decay_km), -2))
    year_word = "year" if half_years == 1 else "years"
    return (
        f"Scoring: up to {MAX_POINTS} points for the year and {MAX_POINTS} for the location "
        f"per picture. Points drop quickly the further off you are - about half the points "
        f"at {half_years} {year_word} or {half_km:,.0f} km away. "
        "No year or no marker when time runs out = 0 points for that picture."
    )
