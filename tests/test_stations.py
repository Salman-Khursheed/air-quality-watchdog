import numpy as np
import pandas as pd
import pytest

from aqwatch.stations import distance_km, load_stations, neighbour_weights, reject_outside_india


def city(**coords):
    rows = [(k, *(v or (np.nan, np.nan))) for k, v in coords.items()]
    return pd.DataFrame(rows, columns=["station_id", "lat", "lon"])


def test_known_distance_within_one_percent():
    # centre of New Delhi to centre of Mumbai, published as about 1,150 km
    assert distance_km(28.6139, 77.2090, 19.0760, 72.8777) == pytest.approx(1150, rel=0.01)
    # a step of 1 in latitude is 111.2 km everywhere
    assert distance_km(20, 77, 21, 77) == pytest.approx(111.2, rel=0.01)


def test_weights_are_square_and_zero_on_the_diagonal():
    w = neighbour_weights(city(a=(28.6, 77.2), b=(28.7, 77.2), c=(28.6, 77.4)))
    assert w.shape == (3, 3) and (np.diag(w) == 0).all()
    assert w.loc["a", "b"] == pytest.approx(1 / (distance_km(28.6, 77.2, 28.7, 77.2) + 2))
    assert np.allclose(w, w.T)


def test_station_without_coordinates_gets_the_median_weight():
    known = city(a=(28.6, 77.2), b=(28.7, 77.2), c=(28.6, 77.4))
    w = neighbour_weights(city(a=(28.6, 77.2), b=(28.7, 77.2), c=(28.6, 77.4), d=None))
    pairs = neighbour_weights(known).to_numpy()[np.triu_indices(3, 1)]
    assert np.allclose(w.loc["d", ["a", "b", "c"]].to_numpy(), np.median(pairs))
    assert w.loc["d", "d"] == 0


def test_city_with_no_coordinates_uses_equal_weights():
    w = neighbour_weights(city(a=None, b=None, c=None)).to_numpy()
    assert (w[~np.eye(3, dtype=bool)] == 1).all()


def test_coordinates_outside_india_are_dropped():
    out = reject_outside_india(city(a=(28.6, 77.2), b=(77.2, 28.6), c=(0.0, 0.0)))
    assert out.lat.notna().tolist() == [True, False, False]


def test_committed_coordinates_are_usable():
    s = load_stations()
    assert list(s.columns) == ["station_id", "lat", "lon"]
    assert s.station_id.is_unique and s.lat.between(6, 38).all() and s.lon.between(68, 98).all()
    assert len(s) > 500
