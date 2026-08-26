# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""Extracting a time series to CSV.

Every assertion here is an exact number rather than a shape or a type, which is
what the synthetic fixtures are for: ``value = row*100 + col + time*10000``
makes every cell of every step unique, so a series read from the wrong row, the
wrong column, the wrong step or a vertically mirrored grid produces a wrong
number rather than a plausible one.

The extraction functions are tested directly against an xarray dataset. They
are the part that can be wrong quietly — a dialog that fails is visible, an
area-weighted mean that is really a cell mean is not.
"""

import csv
import os

import numpy as np
import pytest
import xarray as xr
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtWidgets import QMenu, QWidget
from shapely.geometry import box

from ncexplorer_toolkit.gui.extract_dialog import (
    STAT_MAX, STAT_MEAN, STAT_MIN, ExtractDialog, ExtractError, ExtractPlan,
    point_series, region_series, run_extraction,
)
from ncexplorer_toolkit.gui.stats_dock import SOURCE_POLYGON, Region

from conftest import LATS, LONS_180, N_TIME

pytestmark = pytest.mark.usefixtures("qapp")

#: The cells of ``box(0, 0, 20, 20)`` on the fixtures' 5° grid: latitudes and
#: longitudes 2.5, 7.5, 12.5, 17.5. Worked out by hand from LATS/LONS_180 so a
#: change in the window logic shows up as a disagreement rather than as two
#: computations making the same mistake.
BOX_ROWS = (18, 19, 20, 21)
BOX_COLS = (36, 37, 38, 39)
KNOWN_BOX = box(0.0, 0.0, 20.0, 20.0)


def ramp(row, col, time):
    """The fixtures' value at one cell of one step."""
    return float(row * 100 + col + time * 10000)


@pytest.fixture
def dataset(nc_standard):
    with xr.open_dataset(nc_standard, decode_times=False) as handle:
        yield handle


@pytest.fixture
def nan_dataset(nc_with_nans):
    with xr.open_dataset(nc_with_nans, decode_times=False) as handle:
        yield handle


@pytest.fixture(scope="module")
def nc_two_variables(tmp_path_factory):
    """Two variables on the same grid, so column order can be asserted.

    ``rain`` is deliberately second in the file and carries the negated field,
    which makes a column written from the wrong variable obvious.
    """
    from conftest import _ramp_values

    values = _ramp_values()
    path = tmp_path_factory.mktemp("nc_two") / "two.nc"
    frame = xr.Dataset(
        {
            "t2m": (("time", "lat", "lon"), values, {"units": "K"}),
            "rain": (("time", "lat", "lon"), -values, {"units": "mm"}),
        },
        coords={"time": np.arange(N_TIME), "lat": LATS, "lon": LONS_180},
    )
    frame.to_netcdf(path)
    frame.close()
    return str(path)


def polygon_region(geometry=KNOWN_BOX, label="box"):
    return Region(SOURCE_POLYGON, label, geometry=geometry)


def read_csv(path):
    """``(comment lines, header row, data rows)`` of a written export."""
    with open(path, newline="", encoding="utf-8") as handle:
        text = handle.read()
    lines = text.splitlines()
    comments = [line for line in lines if line.startswith("#")]
    body = list(csv.reader(line for line in lines if not line.startswith("#")))
    return comments, body[0], body[1:]


# ----------------------------------------------------------------------
# Point extraction
# ----------------------------------------------------------------------
def test_a_point_returns_one_value_per_step(dataset):
    row, col = 20, 37
    values, used_lat, used_lon = point_series(
        dataset, "t2m", LATS[row], LONS_180[col], time_dim="time",
    )

    assert len(values) == N_TIME
    assert list(values) == [ramp(row, col, t) for t in range(N_TIME)]
    assert used_lat == pytest.approx(LATS[row])
    assert used_lon == pytest.approx(LONS_180[col])


def test_a_point_snaps_to_the_nearest_cell(dataset):
    """11.0°N is 1.5° from 12.5 and 3.5° from 7.5, so it is row 20."""
    values, used_lat, _used_lon = point_series(
        dataset, "t2m", 11.0, LONS_180[37], time_dim="time",
    )

    assert used_lat == pytest.approx(LATS[20])
    assert values[0] == ramp(20, 37, 0)


def test_a_point_does_not_read_the_grid_upside_down(dataset):
    """The imshow origin trap, asserted where the two readings differ.

    Row 20 of a 36-row grid mirrors to row 15, and both are real rows carrying
    real values — so a mirrored read returns a number, not an error.
    """
    values, _lat, _lon = point_series(
        dataset, "t2m", LATS[20], LONS_180[37], time_dim="time",
    )

    assert values[0] == ramp(20, 37, 0)
    assert values[0] != ramp(15, 37, 0)


@pytest.fixture
def regional_dataset(tmp_path):
    """A grid covering one corner of the world, so a point can be off it.

    Nothing is ever off a global grid: latitudes are capped at the poles, and a
    longitude outside the file's convention is moved into it rather than
    rejected, because 500°E really is 140°E.
    """
    path = str(tmp_path / "regional.nc")
    lats = np.arange(0.5, 20.5, 1.0)
    lons = np.arange(70.5, 90.5, 1.0)
    frame = xr.Dataset(
        {"t2m": (("time", "lat", "lon"), np.zeros((3, lats.size, lons.size)))},
        coords={"time": np.arange(3), "lat": lats, "lon": lons},
    )
    frame.to_netcdf(path)
    frame.close()
    with xr.open_dataset(path, decode_times=False) as handle:
        yield handle


def test_a_latitude_off_the_grid_is_refused(regional_dataset):
    """sel(method='nearest') would silently return the edge row instead."""
    with pytest.raises(ExtractError, match=r"Latitude .* outside this layer's grid"):
        point_series(regional_dataset, "t2m", 55.0, 80.5, time_dim="time")


def test_a_longitude_off_the_grid_is_refused(regional_dataset):
    with pytest.raises(ExtractError, match=r"Longitude .* outside this layer's grid"):
        point_series(regional_dataset, "t2m", 10.5, 200.0, time_dim="time")


def test_a_point_just_inside_the_edge_cell_is_kept(regional_dataset):
    """Half a cell beyond the outermost centre is still that cell, not off the grid."""
    values, used_lat, _used_lon = point_series(
        regional_dataset, "t2m", 19.9, 80.5, time_dim="time",
    )

    assert used_lat == pytest.approx(19.5)
    assert len(values) == 3


# ----------------------------------------------------------------------
# Polygon extraction
# ----------------------------------------------------------------------
def test_a_polygon_mean_is_area_weighted(dataset):
    """The hand-computed cos(latitude) mean over the 4×4 known box."""
    series = region_series(dataset, "t2m", polygon_region(), STAT_MEAN,
                           time_dim="time")

    weights = np.cos(np.deg2rad(np.asarray([LATS[r] for r in BOX_ROWS])))
    assert len(series.values) == N_TIME
    for step in range(N_TIME):
        cells = np.asarray([[ramp(r, c, step) for c in BOX_COLS] for r in BOX_ROWS])
        expected = float((cells * weights[:, None]).sum() / (weights.sum() * len(BOX_COLS)))
        assert series.values[step] == pytest.approx(expected)


def test_the_area_weighted_mean_is_not_the_plain_mean(dataset):
    """Otherwise the test above would pass on an unweighted implementation."""
    series = region_series(dataset, "t2m", polygon_region(), STAT_MEAN,
                           time_dim="time")

    plain = float(np.mean([[ramp(r, c, 0) for c in BOX_COLS] for r in BOX_ROWS]))
    assert series.values[0] != pytest.approx(plain)


def test_polygon_extremes_are_unweighted(dataset):
    highest = region_series(dataset, "t2m", polygon_region(), STAT_MAX,
                            time_dim="time")
    lowest = region_series(dataset, "t2m", polygon_region(), STAT_MIN,
                           time_dim="time")

    for step in range(N_TIME):
        assert highest.values[step] == ramp(max(BOX_ROWS), max(BOX_COLS), step)
        assert lowest.values[step] == ramp(min(BOX_ROWS), min(BOX_COLS), step)


def test_the_polygon_selects_exactly_the_expected_cells(dataset):
    series = region_series(dataset, "t2m", polygon_region(), STAT_MEAN,
                           time_dim="time")

    assert series.cells.values.size == len(BOX_ROWS) * len(BOX_COLS)
    assert series.cells.lat_span == len(BOX_ROWS)
    assert series.cells.lon_span == len(BOX_COLS)


def test_a_polygon_finer_than_the_grid_says_so(dataset):
    tiny = box(0.1, 0.1, 0.2, 0.2)
    with pytest.raises(ExtractError, match="finer than this layer's resolution"):
        region_series(dataset, "t2m", polygon_region(tiny), STAT_MEAN,
                      time_dim="time")


def test_an_all_nan_region_has_no_value_for_any_step(nan_dataset):
    """The fixture's NaN block, selected exactly: 12 steps, none of them valued."""
    region = polygon_region(box(-160.0, -70.0, -140.0, -50.0), label="nan patch")
    series = region_series(nan_dataset, "t2m", region, STAT_MEAN, time_dim="time")

    assert len(series.values) == N_TIME
    assert series.values == [None] * N_TIME


# ----------------------------------------------------------------------
# The CSV
# ----------------------------------------------------------------------
def plan_for(source, **overrides):
    settings = dict(
        layer="field", source=source, output="", variables=["t2m"],
        statistic=STAT_MEAN, time_dim="time", point=None, region=None,
        region_label="",
    )
    settings.update(overrides)
    return ExtractPlan(**settings)


def test_a_point_export_writes_a_row_per_step(tmp_path, nc_standard):
    output = str(tmp_path / "point.csv")
    plan = plan_for(nc_standard, output=output, point=(LATS[20], LONS_180[37]))

    result = run_extraction(plan)

    assert result.success, result.message
    comments, header, rows = read_csv(output)
    assert header == ["Time", "t2m_mean"]
    assert len(rows) == N_TIME
    assert [float(row[1]) for row in rows] == [ramp(20, 37, t) for t in range(N_TIME)]
    assert comments[0] == "# NCExplorer time-series extraction"
    assert f"# source: {nc_standard}" in comments
    assert "# statistic: mean" in comments
    assert any("sampled cell (12.500000, 7.500000)" in line for line in comments)


def test_every_selected_variable_becomes_a_column_in_order(tmp_path, nc_two_variables):
    output = str(tmp_path / "two.csv")
    plan = plan_for(nc_two_variables, output=output, variables=["rain", "t2m"],
                    point=(LATS[20], LONS_180[37]))

    assert run_extraction(plan).success

    _comments, header, rows = read_csv(output)
    assert header == ["Time", "rain_mean", "t2m_mean"]
    assert float(rows[0][1]) == -ramp(20, 37, 0)
    assert float(rows[0][2]) == ramp(20, 37, 0)


def test_a_polygon_export_names_the_layer_the_feature_and_the_cells(tmp_path, nc_standard):
    output = str(tmp_path / "polygon.csv")
    plan = plan_for(nc_standard, output=output, region=polygon_region(),
                    region_label="districts: Bhopal")

    assert run_extraction(plan).success

    comments, _header, rows = read_csv(output)
    region_line = next(line for line in comments if line.startswith("# region:"))
    assert "districts: Bhopal" in region_line
    assert "16 grid cells" in region_line
    assert "area-weighted" in region_line
    assert len(rows) == N_TIME


def test_the_extremes_do_not_claim_to_be_area_weighted(tmp_path, nc_standard):
    output = str(tmp_path / "max.csv")
    plan = plan_for(nc_standard, output=output, statistic=STAT_MAX,
                    region=polygon_region(), region_label="districts: Bhopal")

    assert run_extraction(plan).success

    comments, header, _rows = read_csv(output)
    assert header == ["Time", "t2m_max"]
    assert not any("area-weighted" in line for line in comments)


def test_an_all_nan_region_writes_empty_cells(tmp_path, nc_with_nans):
    output = str(tmp_path / "nan.csv")
    plan = plan_for(nc_with_nans, output=output,
                    region=polygon_region(box(-160.0, -70.0, -140.0, -50.0)),
                    region_label="nan patch")

    assert run_extraction(plan).success

    _comments, _header, rows = read_csv(output)
    assert len(rows) == N_TIME
    assert {row[1] for row in rows} == {""}


def test_pandas_reads_the_file_with_nothing_but_comment(tmp_path, nc_standard):
    """The one promise the '#' prefix is there to keep."""
    import pandas as pd

    output = str(tmp_path / "pandas.csv")
    plan = plan_for(nc_standard, output=output, point=(LATS[20], LONS_180[37]))
    assert run_extraction(plan).success

    frame = pd.read_csv(output, comment="#")

    assert list(frame.columns) == ["Time", "t2m_mean"]
    assert len(frame) == N_TIME
    assert frame["t2m_mean"].iloc[0] == ramp(20, 37, 0)


def test_a_file_with_no_time_axis_still_writes_one_row(tmp_path):
    """extract_series refuses such a variable; the export must not."""
    path = str(tmp_path / "static.nc")
    plane = np.arange(len(LATS) * len(LONS_180), dtype=float).reshape(
        len(LATS), len(LONS_180)
    )
    frame = xr.Dataset({"elev": (("lat", "lon"), plane)},
                       coords={"lat": LATS, "lon": LONS_180})
    frame.to_netcdf(path)
    frame.close()

    output = str(tmp_path / "static.csv")
    plan = plan_for(path, output=output, variables=["elev"], time_dim=None,
                    point=(LATS[20], LONS_180[37]))

    assert run_extraction(plan).success

    _comments, header, rows = read_csv(output)
    assert header == ["Time", "elev_mean"]
    assert len(rows) == 1
    assert float(rows[0][1]) == plane[20, 37]


def test_an_unwritable_output_is_reported_not_raised(tmp_path, nc_standard):
    plan = plan_for(nc_standard, output=str(tmp_path / "nope" / "out.csv"),
                    point=(LATS[20], LONS_180[37]))

    result = run_extraction(plan)

    assert not result.success
    assert "Could not write" in result.message


def test_no_variable_selected_is_reported(tmp_path, nc_standard):
    plan = plan_for(nc_standard, output=str(tmp_path / "empty.csv"),
                    variables=[], point=(LATS[20], LONS_180[37]))

    result = run_extraction(plan)

    assert not result.success
    assert "at least one variable" in result.message


def test_a_decodable_calendar_labels_the_time_column(tmp_path):
    """Layers open with decode_times=False, so this is the only route to dates."""
    path = str(tmp_path / "dated.nc")
    from conftest import _ramp_values

    frame = xr.Dataset(
        {"t2m": (("time", "lat", "lon"), _ramp_values())},
        coords={"time": np.arange(N_TIME) * 31.0, "lat": LATS, "lon": LONS_180},
    )
    frame.time.attrs = {"units": "days since 1990-01-01", "calendar": "standard"}
    frame.to_netcdf(path)
    frame.close()

    output = str(tmp_path / "dated.csv")
    plan = plan_for(path, output=output, point=(LATS[20], LONS_180[37]))
    assert run_extraction(plan).success

    _comments, _header, rows = read_csv(output)
    assert rows[0][0] == "1990-01-01"
    assert rows[1][0] == "1990-02-01"


# ----------------------------------------------------------------------
# The dialog
# ----------------------------------------------------------------------
class Host(QWidget):
    """A stand-in main window.

    Both the dialog and the layer manager parent themselves to it, so it has to
    be a real QWidget; everything else either of them reaches for is
    ``geo_canvas``.
    """

    def __init__(self, canvas):
        super().__init__()
        self.geo_canvas = canvas


@pytest.fixture
def host(canvas, qapp):
    widget = Host(canvas)
    yield widget
    widget.deleteLater()


@pytest.fixture
def dialog(host, nc_two_variables):
    host.geo_canvas.load_netcdf(nc_two_variables, layer_name="field")
    widget = ExtractDialog(host, "field", None)
    yield widget
    widget.close()
    widget.deleteLater()


def test_the_dialog_offers_every_variable_ticked_with_its_units(dialog):
    labels = [dialog.variable_list.item(row).text()
              for row in range(dialog.variable_list.count())]

    assert labels == ["t2m (K)", "rain (mm)"]
    assert dialog.selected_variables() == ["t2m", "rain"]


def test_unticking_a_variable_drops_its_column(dialog, tmp_path):
    dialog.variable_list.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.output_edit.setText(str(tmp_path / "one.csv"))

    result = run_extraction(dialog.plan())

    assert result.success, result.message
    _comments, header, _rows = read_csv(str(tmp_path / "one.csv"))
    assert header == ["Time", "rain_mean"]


def test_the_dialog_defaults_its_output_to_the_layer_and_statistic(dialog):
    assert os.path.basename(dialog.output_edit.text()) == "field_mean.csv"

    dialog.statistic_combo.setCurrentText(STAT_MAX)
    assert os.path.basename(dialog.output_edit.text()) == "field_max.csv"


def test_a_map_click_fills_the_point_boxes(dialog):
    dialog.canvas.map_clicked.emit(12.5, 7.5)

    assert dialog.lat_spin.value() == pytest.approx(12.5)
    assert dialog.lon_spin.value() == pytest.approx(7.5)


def test_the_dialog_plans_the_point_it_was_given(dialog, tmp_path):
    dialog.canvas.map_clicked.emit(LATS[20], LONS_180[37])
    dialog.output_edit.setText(str(tmp_path / "planned.csv"))

    plan = dialog.plan()

    assert plan.point == pytest.approx((LATS[20], LONS_180[37]))
    assert plan.time_dim == "time"
    assert plan.variables == ["t2m", "rain"]


# ----------------------------------------------------------------------
# The entry points
# ----------------------------------------------------------------------
@pytest.fixture
def manager(host, nc_standard):
    """A layer manager over a canvas holding one NetCDF and one polygon layer."""
    from ncexplorer_toolkit.gui.layer_manager import LayerManager

    canvas = host.geo_canvas
    canvas.load_netcdf(nc_standard, layer_name="field")
    canvas.layers["outline"] = {
        'type': 'polygons',
        'artist': None,
        'data': [KNOWN_BOX],
        'visible': True,
    }

    widget = LayerManager(host)
    widget.add_layer("field", "netcdf", nc_standard)
    widget.add_layer("outline", "vector", "/tmp/outline.shp")
    yield widget
    widget.cleanup()
    widget.deleteLater()


def item_for(manager, layer_name):
    return next(manager.layer_list.item(row)
                for row in range(manager.layer_list.count())
                if manager.layer_list.item(row).data(
                    Qt.ItemDataRole.UserRole) == layer_name)


def menu_entries(manager, layer_name, monkeypatch):
    """The context menu's action labels for one layer, without showing it."""
    captured = []
    monkeypatch.setattr(
        QMenu, "exec",
        lambda self, *args: captured.append([a.text() for a in self.actions()]),
    )
    # The list is never shown in an offscreen run, so its item rectangles are
    # not to be trusted; the position only matters in that it finds an item.
    item = item_for(manager, layer_name)
    monkeypatch.setattr(manager.layer_list, "itemAt", lambda _position: item)

    manager.show_context_menu(QPoint(0, 0))
    return captured[0]


def test_the_entry_appears_for_a_netcdf_layer(manager, monkeypatch):
    assert manager.is_netcdf_layer("field") is True
    assert "Extract Time Series…" in menu_entries(manager, "field", monkeypatch)


def test_the_entry_is_absent_for_a_shapefile_layer(manager, monkeypatch):
    assert manager.is_netcdf_layer("outline") is False
    entries = menu_entries(manager, "outline", monkeypatch)
    assert "Extract Time Series…" not in entries
    assert "Mask NetCDF by this polygon…" in entries


def test_layer_info_stays_reachable_for_a_netcdf_layer(manager, monkeypatch):
    """The double-click no longer opens it, so the menu has to."""
    assert "Layer Info" in menu_entries(manager, "field", monkeypatch)


class _Opened:
    """Stands in for the dialog so exec() returns instead of blocking."""

    def __init__(self, log, args):
        log.append(("dialog", args[1]))

    def exec(self):
        return 0


def record_openings(manager, monkeypatch) -> list:
    """Log both routes a double-click could take, without opening either."""
    from ncexplorer_toolkit.gui import layer_manager as module

    opened = []
    monkeypatch.setattr(module, "ExtractDialog",
                        lambda *args, **kwargs: _Opened(opened, args))
    monkeypatch.setattr(manager, "show_layer_info",
                        lambda name: opened.append(("info", name)))
    return opened


def test_double_clicking_a_netcdf_layer_opens_the_extract_dialog(manager, monkeypatch):
    opened = record_openings(manager, monkeypatch)

    manager.on_layer_item_double_clicked(item_for(manager, "field"))

    assert opened == [("dialog", "field")]


def test_double_clicking_a_shapefile_layer_still_opens_layer_info(manager, monkeypatch):
    opened = record_openings(manager, monkeypatch)

    manager.on_layer_item_double_clicked(item_for(manager, "outline"))

    assert opened == [("info", "outline")]
