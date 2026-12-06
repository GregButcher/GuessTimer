import math

import pytest

from guesstimer.config import load_config
from guesstimer.scoring import (
    MAX_DISTANCE_KM,
    RankEntry,
    ScoringRules,
    decay,
    half_points_at,
    haversine_km,
    location_score,
    rank_players,
    score_guess,
    scoring_disclaimer,
    year_score,
)

RULES = ScoringRules(year_min=1900, year_max=2025, year_decay_years=15, location_decay_km=2000)


# --- decay -------------------------------------------------------------------

def test_decay_end_points():
    assert decay(0, 100, 10) == 100
    assert decay(100, 100, 10) == 0
    assert decay(150, 100, 10) == 0  # beyond the worst case is clamped


def test_decay_rounds_up():
    # Just below the worst case the raw value is a tiny positive number -> rounds up to 1.
    assert decay(99.999, 100, 10) == 1


def test_decay_is_monotonically_decreasing():
    values = [decay(x, 125, 15) for x in range(0, 126)]
    assert all(a >= b for a, b in zip(values, values[1:]))


@pytest.mark.parametrize("x_max, tau", [(0, 10), (10, 0), (-1, 5)])
def test_decay_rejects_bad_parameters(x_max, tau):
    with pytest.raises(ValueError):
        decay(1, x_max, tau)


# --- year score (examples from architecture §10) -------------------------------

@pytest.mark.parametrize("diff, expected", [
    (0, 100), (1, 94), (5, 72), (10, 52), (20, 27), (50, 4), (125, 0),
])
def test_year_score_examples(diff, expected):
    assert year_score(1950 + diff, 1950, RULES) == expected
    assert year_score(1950 - diff, 1950, RULES) == expected  # symmetric


def test_year_score_uses_slider_range_as_worst_case():
    narrow = ScoringRules(year_min=2000, year_max=2020, year_decay_years=15)
    assert year_score(2020, 2000, narrow) == 0
    assert year_score(2019, 2000, narrow) > 0


# --- haversine -----------------------------------------------------------------

def test_haversine_same_point_is_zero():
    assert haversine_km(47.5, 19.04, 47.5, 19.04) == 0


def test_haversine_london_paris():
    assert haversine_km(51.5074, -0.1278, 48.8566, 2.3522) == pytest.approx(343.5, abs=1)


def test_haversine_crosses_date_line():
    # 2 degrees of longitude on the equator, across +-180.
    assert haversine_km(0, 179, 0, -179) == pytest.approx(222.4, abs=0.5)


@pytest.mark.parametrize("lat, lon", [(0, 0), (47.5, 19.04), (90, 0), (-33.86, 151.21)])
def test_haversine_antipode_is_max_distance(lat, lon):
    antipode_lon = lon - 180 if lon > 0 else lon + 180
    assert haversine_km(lat, lon, -lat, antipode_lon) == pytest.approx(MAX_DISTANCE_KM)


def test_haversine_is_symmetric():
    a, b = (28.57, -80.65), (52.52, 13.38)
    assert haversine_km(*a, *b) == pytest.approx(haversine_km(*b, *a))


# --- location score (examples from architecture §10) ----------------------------

@pytest.mark.parametrize("distance, expected", [
    (0, 100), (100, 96), (500, 78), (1000, 61), (2500, 29), (5000, 9), (MAX_DISTANCE_KM, 0),
])
def test_location_score_examples(distance, expected):
    assert location_score(distance, RULES) == expected


def test_exact_antipode_scores_zero():
    distance = haversine_km(47.5, 19.04, -47.5, 19.04 - 180)
    assert location_score(distance, RULES) == 0


# --- score_guess -----------------------------------------------------------------

def test_perfect_guess_scores_200():
    result = score_guess(1969, 28.5729, -80.6490, 1969, 28.5729, -80.6490, RULES)
    assert result.valid
    assert (result.year_score, result.location_score, result.total) == (100, 100, 200)
    assert result.year_diff == 0
    assert result.distance_km == 0


def test_guess_details_are_reported():
    result = score_guess(1979, 51.5074, -0.1278, 1969, 48.8566, 2.3522, RULES)
    assert result.year_diff == 10
    assert result.year_score == 52
    assert result.distance_km == pytest.approx(343.5, abs=1)
    assert result.total == result.year_score + result.location_score


@pytest.mark.parametrize("year, lat, lon", [
    (None, 10.0, 20.0), (1990, None, None), (None, None, None), (1990, 10.0, None),
])
def test_incomplete_guess_is_invalid(year, lat, lon):
    result = score_guess(year, lat, lon, 1990, 10.0, 20.0, RULES)
    assert not result.valid
    assert result.total == 0
    assert result.year_diff is None and result.distance_km is None


# --- ranking ---------------------------------------------------------------------

def test_ranking_orders_by_total():
    ranking = rank_players({"a": 50, "b": 300, "c": 120})
    assert [(r.player_id, r.position) for r in ranking] == [("b", 1), ("c", 2), ("a", 3)]


def test_ties_share_position_and_skip_next():
    ranking = rank_players({"a": 100, "b": 200, "c": 100, "d": 50, "e": 200})
    assert ranking == [
        RankEntry("b", 200, 1),
        RankEntry("e", 200, 1),
        RankEntry("a", 100, 3),
        RankEntry("c", 100, 3),
        RankEntry("d", 50, 5),
    ]


def test_ranking_empty_and_single():
    assert rank_players({}) == []
    assert rank_players({"solo": 0}) == [RankEntry("solo", 0, 1)]


# --- config & disclaimer ----------------------------------------------------------

def test_rules_from_config(make_config):
    config = load_config(make_config(year_min=1950, year_decay_years=10, location_decay_km=1500))
    rules = ScoringRules.from_config(config)
    assert rules == ScoringRules(1950, 2025, 10, 1500)


def test_disclaimer_with_defaults():
    text = scoring_disclaimer(RULES)
    assert "up to 100 points for the year and 100 for the location" in text
    assert "10 years" in text
    assert "1,400 km" in text
    assert "0 points" in text


def test_disclaimer_follows_configured_curves():
    # Normalisation shifts the half-point slightly below tau*ln(2) (20.3 instead of 20.8 years).
    text = scoring_disclaimer(ScoringRules(1900, 2025, year_decay_years=30, location_decay_km=500))
    assert "20 years" in text
    assert "300 km" in text


@pytest.mark.parametrize("x_max, tau", [(125, 15), (125, 30), (20, 15), (MAX_DISTANCE_KM, 2000)])
def test_half_points_at_really_gives_50(x_max, tau):
    x = half_points_at(x_max, tau)
    assert 0 < x < x_max
    assert decay(x, x_max, tau) == 50
    assert x < tau * math.log(2)  # normalisation always pulls it below the plain half-life
