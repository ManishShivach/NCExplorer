# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""CF bookkeeping variables are not fields, and axes are found by attribute.

The file these tests are written from is the output of ``cdo timmean`` on a
Ferret-written India rainfall file. It is ordinary CF-1.6 and nothing about it
is broken, but it defeated the loader twice over:

* ``timmean`` attaches ``TIME_bnds`` to record the interval it averaged over,
  and writes it *ahead* of ``RAINFALL`` in file order. Taking ``data_vars[0]``
  picked the bounds array.
* ``TIME_bnds`` is ``(TIME, bnds)``. It has no horizontal coordinates, because
  it is not a field — so the load failed with "Could not identify coordinate
  variables" and the result could not be opened at all.

And had it got past that, the axes are spelled ``LONGITUDE``/``LATITUDE``,
which the old name-matching tables did not carry either.

So: what counts as a field comes from the file's CF attributes (``bounds``,
``grid_mapping``, ``cell_measures`` and the rest), and so does which variable
is the longitude. ``utils/cfvars.py`` holds both answers; these tests pin them
and pin the loader's use of them.
"""

import numpy as np
import pytest
import xarray as xr

from ncexplorer_toolkit.utils import cfvars


LATS = np.linspace(32.5, 37.0, 19)
LONS = np.linspace(72.75, 80.25, 31)


def _timmean_like(path):
    """A one-step time mean, written the way CDO writes one.

    Variable order matters and is the whole point: ``TIME_bnds`` first.
    ``xarray`` preserves insertion order, and so does the file it writes.
    """
    field = np.arange(len(LATS) * len(LONS), dtype=float).reshape(
        1, len(LATS), len(LONS))

    dataset = xr.Dataset(
        {
            "TIME_bnds": (("TIME", "bnds"), np.array([[0.0, 364.0]])),
            "RAINFALL": (("TIME", "LATITUDE", "LONGITUDE"), field,
                         {"units": "mm", "cell_methods": "TIME: mean"}),
        },
        coords={
            "TIME": ("TIME", [182.0], {"standard_name": "time", "axis": "T",
                                       "units": "days since 1900-12-31",
                                       "bounds": "TIME_bnds"}),
            "LATITUDE": ("LATITUDE", LATS, {"standard_name": "latitude",
                                            "units": "degrees_north",
                                            "axis": "Y"}),
            "LONGITUDE": ("LONGITUDE", LONS, {"standard_name": "longitude",
                                              "units": "degrees_east",
                                              "axis": "X"}),
        },
        attrs={"Conventions": "CF-1.6"},
    )
    dataset.to_netcdf(path)
    dataset.close()
    return str(path)


@pytest.fixture
def timmean_nc(tmp_path):
    return _timmean_like(tmp_path / "1998_masked_timmean.nc")


# --- what counts as a field -----------------------------------------------

def test_a_bounds_variable_is_not_a_field(timmean_nc):
    with xr.open_dataset(timmean_nc, decode_times=False) as dataset:
        assert list(dataset.data_vars) == ["TIME_bnds", "RAINFALL"]
        assert cfvars.field_variables(dataset) == ["RAINFALL"]
        assert cfvars.primary_variable(dataset) == "RAINFALL"


def test_the_bounds_attribute_is_what_decides_it(tmp_path):
    """A boundary array is recognised by the attribute pointing at it.

    The name is the fallback, not the rule — so a file that declares bounds
    under a name no convention would predict is still read correctly.
    """
    dataset = xr.Dataset(
        {"interval": (("time", "nv"), np.zeros((1, 2))),
         "tas": (("time",), np.zeros(1))},
        coords={"time": ("time", [0.0], {"bounds": "interval"})},
    )
    path = tmp_path / "odd_bounds.nc"
    dataset.to_netcdf(path)
    dataset.close()

    with xr.open_dataset(path, decode_times=False) as opened:
        assert cfvars.field_variables(opened) == ["tas"]


def test_a_crs_container_is_not_a_field(tmp_path):
    """``grid_mapping`` points at an empty variable that is pure metadata."""
    dataset = xr.Dataset(
        {"crs": ((), np.array(0, dtype="int32"),
                 {"grid_mapping_name": "latitude_longitude"}),
         "tas": (("y", "x"), np.zeros((2, 2)), {"grid_mapping": "crs"})},
    )
    path = tmp_path / "with_crs.nc"
    dataset.to_netcdf(path)
    dataset.close()

    with xr.open_dataset(path, decode_times=False) as opened:
        assert cfvars.field_variables(opened) == ["tas"]


def test_a_file_of_nothing_but_bookkeeping_keeps_its_variables(tmp_path):
    """Filtering never leaves the user with an empty list to choose from."""
    dataset = xr.Dataset({"lat_bnds": (("lat", "nv"), np.zeros((2, 2)))})
    path = tmp_path / "only_bounds.nc"
    dataset.to_netcdf(path)
    dataset.close()

    with xr.open_dataset(path, decode_times=False) as opened:
        assert cfvars.field_variables(opened) == ["lat_bnds"]


# --- where the horizontal axes are ----------------------------------------

def test_uppercase_axes_are_found_by_their_attributes(timmean_nc):
    with xr.open_dataset(timmean_nc, decode_times=False) as dataset:
        assert cfvars.lonlat_names(dataset) == ("LONGITUDE", "LATITUDE")


def test_axes_with_no_attributes_at_all_fall_back_to_the_name(tmp_path):
    dataset = xr.Dataset(
        {"tas": (("lat", "lon"), np.zeros((2, 3)))},
        coords={"lat": [0.0, 1.0], "lon": [0.0, 1.0, 2.0]},
    )
    path = tmp_path / "bare.nc"
    dataset.to_netcdf(path)
    dataset.close()

    with xr.open_dataset(path, decode_times=False) as opened:
        assert cfvars.lonlat_names(opened) == ("lon", "lat")


def test_a_variable_with_no_horizontal_axes_says_which_one_it_is(timmean_nc):
    """The failure names the variable and its dimensions.

    "Could not identify coordinate variables" told the user nothing about
    which variable, which file, or what to do next.
    """
    with xr.open_dataset(timmean_nc, decode_times=False) as dataset:
        with pytest.raises(ValueError) as raised:
            cfvars.coordinate_values(dataset["TIME_bnds"])

    message = str(raised.value)
    assert "TIME_bnds" in message
    assert "bnds" in message


# --- the loader -----------------------------------------------------------

def test_the_map_draws_the_field_and_not_the_bounds(canvas, timmean_nc):
    """The regression this file exists for: a timmean result opens."""
    data, extent = canvas.load_netcdf(timmean_nc, "timmean")

    assert data is not None, "the time mean failed to load at all"
    assert data.shape == (len(LATS), len(LONS))
    assert extent == pytest.approx([LONS.min(), LONS.max(),
                                    LATS.min(), LATS.max()])
    assert canvas.layers["timmean"]["variable"] == "RAINFALL"


def test_the_picker_does_not_offer_the_bounds_array(canvas, timmean_nc):
    canvas.load_netcdf(timmean_nc, "timmean")

    props = canvas.property_manager.get_layer_property("timmean")
    assert props.netcdf.variables == ["RAINFALL"]
    assert props.netcdf.current_variable == "RAINFALL"


def test_the_console_does_not_announce_a_choice_that_is_not_one(timmean_nc):
    """``units.data_variables`` feeds the "this result holds N variables" line.

    Counting ``TIME_bnds`` made every time reduction announce two variables
    and name the undrawable one first.
    """
    from ncexplorer_toolkit.core.units import data_variables

    assert data_variables(timmean_nc) == ["RAINFALL"]


def test_the_result_is_not_mistaken_for_a_single_point(timmean_nc):
    """``result_shape`` counts gridpoints through the same axis detection.

    With the axes spelled in capitals, the lon/lat sizes were not found at all
    and the file's spatial extent read as unknown.
    """
    from ncexplorer_toolkit.core.units import result_shape

    shape = result_shape(timmean_nc)
    assert shape.points == len(LONS) * len(LATS)
    assert shape.variables == ("RAINFALL",)
    assert not shape.is_single_point


def test_a_rotated_grid_keeps_the_dimensions_it_is_drawn_on(canvas, tmp_path):
    """A field reduced to 2-D must keep its *own* horizontal dimensions.

    The slicer took every dimension not called lat/lon/x/y at its first entry.
    On a rotated-pole grid — ``rlat``/``rlon``, which CORDEX and every rotated
    RCM write — that took the grid itself at index 0 and left a 1-D array, so
    the load failed on the 2-D check instead of drawing the map.
    """
    rlat = np.linspace(-5.0, 5.0, 11)
    rlon = np.linspace(-7.0, 7.0, 15)
    dataset = xr.Dataset(
        {"tas": (("time", "rlat", "rlon"),
                 np.zeros((3, len(rlat), len(rlon))), {"units": "K"})},
        coords={
            "time": np.arange(3.0),
            "rlat": ("rlat", rlat, {"standard_name": "grid_latitude",
                                    "units": "degrees", "axis": "Y"}),
            "rlon": ("rlon", rlon, {"standard_name": "grid_longitude",
                                    "units": "degrees", "axis": "X"}),
        },
    )
    path = tmp_path / "rotated.nc"
    dataset.to_netcdf(path)
    dataset.close()

    data, _ = canvas.load_netcdf(str(path), "rotated")

    assert data is not None
    assert data.shape == (len(rlat), len(rlon))
