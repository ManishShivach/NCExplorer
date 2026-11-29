# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""Extract a per-timestep statistic from a NetCDF layer to CSV.

The map shows one timestep of one variable; the dataset behind it holds the
whole time axis of every variable. This dialog walks that axis and writes one
row per step, which is the shape the results are wanted in — a spreadsheet, a
pandas frame, a plot in somebody else's tool.

Two region kinds, because they answer different questions and cost different
amounts:

* **A point** is one grid cell, sampled ``method="nearest"``. Its mean, maximum
  and minimum are all the same number — the cell's value — and only the column
  name records which was asked for. The sampling is
  :func:`plot_dock.extract_series`, which already reconciles the −180…180 /
  0…360 split and collapses a level dimension; a second implementation of that
  would be a second set of bugs.
* **A polygon** is a set of cells, reduced to one number per step.
  :func:`stats_dock.extract_region` picks exactly the right cells, but for a
  single timestep only, and the expensive half of what it does — moving the
  polygon into the file's longitude convention, finding the bounding window,
  running ``regionmask.grid_mask`` — does not depend on time at all. So the
  cells are resolved once here and the reduction runs across the whole time
  axis at once, instead of calling ``extract_region`` in a loop.

The mean over a polygon is **area-weighted** by ``cos(latitude)``, the same
weights ``stats_dock.summarise`` uses. On a regular lon/lat grid the cells near
a pole cover a fraction of the ground the equatorial ones do, so a plain cell
mean answers a question about the grid rather than about the region — and the
error grows with latitude, so it is largest exactly where somebody is most
likely to be extracting over a high-latitude basin. The CSV says so in its own
header, because a column of numbers cannot say it later. Maximum and minimum
are unweighted: weighting an extreme would return a value no cell holds.

Time labels come from :mod:`ncexplorer_toolkit.utils.timeaxis`. Layers are
opened with ``decode_times=False``, so a time coordinate is a raw number like
``54786.0``; ``read_time_axis`` decodes it through ``cftime`` (which is what
applies ``build_labels``) and anything it cannot decode falls back to the
integer index rather than stopping the export.
"""

from __future__ import annotations

import csv
import logging
import os
from datetime import datetime

import numpy as np
import xarray as xr
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QRadioButton, QVBoxLayout,
    QWidget,
)

from ..geocanvas.properties import find_case_insensitive_key
from ..utils import cfvars
from ..utils import regionmask
from ..utils.timeaxis import read_time_axis
from .plot_dock import MODE_TIME, SeriesError, align_longitude, extract_series, find_level_dim
# _coordinate_values and _window are private to the statistics dock, but they
# are the definitions of "the values of a coordinate" and "the cells inside a
# box" that the single-timestep path already uses. Importing them is what keeps
# the two paths selecting the same cells; copying them is what would let the
# two drift.
from .stats_dock import (
    ALL_FEATURES, NO_POLYGON, SOURCE_POLYGON, Region, RegionSample,
    _coordinate_values, _window,
)

logger = logging.getLogger(__name__)

STAT_MEAN = "Mean"
STAT_MAX = "Max"
STAT_MIN = "Min"
STATISTICS = (STAT_MEAN, STAT_MAX, STAT_MIN)

SOURCE_POINT = "Point"
SOURCE_SHAPEFILE = "Shapefile polygon"

#: First column header, fixed so a reader can find the time column by name.
TIME_COLUMN = "Time"


class ExtractError(Exception):
    """The series cannot be extracted, in a way the user should just be told."""


class ExtractPlan:
    """Everything the worker needs, resolved on the UI thread."""

    def __init__(self, layer, source, output, variables, statistic, time_dim,
                 point=None, region=None, region_label=""):
        self.layer = layer
        self.source = source            # reopened on the worker thread
        self.output = output
        self.variables = variables      # in the order their columns are written
        self.statistic = statistic
        self.time_dim = time_dim        # resolved against the live dataset
        self.point = point              # (lat, lon), or None for a polygon
        self.region = region            # a stats_dock Region, or None for a point
        self.region_label = region_label


class ExtractResult:
    """What the run produced, handed back to the UI thread."""

    def __init__(self, success, message, path=None, rows=0, columns=0):
        self.success = success
        self.message = message
        self.path = path
        self.rows = rows
        self.columns = columns


class RegionSeries:
    """One variable's statistic over a polygon, one value per time step."""

    def __init__(self, values, cells: RegionSample):
        self.values = values    # per time step; None where no cell was finite
        # Which cells the polygon selected, and their weights. The selection
        # does not change with time, so one sample describes every step; its
        # ``values`` are the first step's, and are only used for the cell count.
        self.cells = cells


# ----------------------------------------------------------------------
# Layer interrogation
#
# The two helpers below follow StatsDock._time_dim and _variable_units: the
# layer properties are asked first because they hold what the user actually
# selected, and the file is the fallback. They are functions rather than methods
# so the extraction can be tested without a dock.
# ----------------------------------------------------------------------
def time_dimension(canvas, layer_name, dataset) -> str | None:
    """The name of the layer's time dimension, or None when it has none."""
    try:
        props = canvas.property_manager.get_layer_property(layer_name)
        recorded = getattr(props.netcdf, 'time_dimension', None)
        if recorded and recorded in dataset.dims:
            return recorded
    except Exception:
        pass
    return find_case_insensitive_key(list(dataset.dims), "time", "t")


def variable_units(canvas, layer_name, dataset, variable) -> str:
    """Units of one variable, from the layer properties or the file itself."""
    try:
        props = canvas.property_manager.get_layer_property(layer_name)
        recorded = (getattr(props.netcdf, 'units', None) or {}).get(variable)
        if recorded:
            return str(recorded).strip()
    except Exception:
        pass
    try:
        return str((dataset[variable].attrs or {}).get('units') or '').strip()
    except Exception:
        return ""


def time_labels(dataset, time_dim, count: int) -> list[str]:
    """Display labels for ``count`` time steps, or bare indices as a fallback."""
    indices = [str(index) for index in range(count)]
    if not time_dim:
        return indices
    try:
        labels = [str(label) for label in read_time_axis(dataset, time_dim).labels]
    except Exception as exc:
        logger.debug("Could not decode the time axis %s: %s", time_dim, exc)
        return indices
    # A mismatch means the axis variable is not the one the values came from
    # (a bounds array, a stale coordinate); the index is then the only labelling
    # that is certainly right.
    return labels if len(labels) == count else indices


# ----------------------------------------------------------------------
# Point extraction
# ----------------------------------------------------------------------
def _off_axis(values, target: float) -> bool:
    """True when ``target`` falls beyond the outermost cells of an axis.

    A single-valued axis carries no spacing to judge with — a 1×1 field written
    by ``fldmean`` is the usual case — so it is never reported as off the grid.
    """
    array = np.asarray(values, dtype=float)
    if array.size < 2:
        return False
    margin = float(np.median(np.abs(np.diff(array)))) / 2.0
    return bool(target < array.min() - margin or target > array.max() + margin)


def check_on_grid(dataset, lat_name, lon_name, lat, lon):
    """Refuse a point the grid does not cover.

    ``sel(method="nearest")`` never fails: a point a continent away from the
    data comes back as the nearest edge cell, with nothing in the result to say
    it is not the point that was asked for.
    """
    lats = _coordinate_values(dataset, lat_name)
    lons = _coordinate_values(dataset, lon_name)

    if lats is not None and _off_axis(lats, lat):
        raise ExtractError(
            f"Latitude {lat:.4f}° is outside this layer's grid "
            f"({lats.min():.2f}° to {lats.max():.2f}°)."
        )
    if lons is not None and _off_axis(lons, align_longitude(lon, lons)):
        raise ExtractError(
            f"Longitude {lon:.4f}° is outside this layer's grid "
            f"({lons.min():.2f}° to {lons.max():.2f}°)."
        )


def _static_point(dataset, array, lat_name, lon_name, lat, lon):
    """The one value of a variable with no time axis, as a one-element series.

    ``extract_series`` refuses a variable it cannot plot against time, which is
    the right answer for the plot dock and the wrong one here: a static field
    still has a value at the point, and it becomes the single row of the CSV.
    """
    selection = {}
    if lat_name in dataset.coords or lat_name in dataset.variables:
        selection[lat_name] = lat
    if lon_name in dataset.coords or lon_name in dataset.variables:
        selection[lon_name] = align_longitude(lon, dataset[lon_name].values)
    if not selection:
        raise ExtractError(
            f"That variable has no coordinate values for {lat_name}/{lon_name}"
        )

    try:
        point = array.sel(selection, method="nearest")
    except Exception as exc:
        raise ExtractError(f"Could not sample that point: {exc}") from exc

    used = []
    for name in (lat_name, lon_name):
        try:
            used.append(float(np.asarray(point[name].values).reshape(-1)[0]))
        except Exception:
            used.append(None)

    for dim in list(point.dims):
        point = point.isel({dim: 0})
    return np.atleast_1d(np.asarray(point.values, dtype=float)), used[0], used[1]


def point_series(dataset, variable, lat, lon, time_dim=None, layer_name=""):
    """Values at the cell nearest a point, one per time step.

    Returns ``(values, sampled_lat, sampled_lon)`` — the last two being where
    the nearest-neighbour lookup actually landed, which on a coarse grid is not
    where the user clicked and is worth recording in the file.
    """
    if variable not in dataset.variables:
        raise ExtractError(f"'{variable}' is not in this dataset")

    array = dataset[variable]
    dims = list(array.dims)
    lat_name = find_case_insensitive_key(dims, "lat", "latitude", "y", "nlat")
    lon_name = find_case_insensitive_key(dims, "lon", "longitude", "x", "nlon")
    if not lat_name or not lon_name:
        raise ExtractError(f"'{variable}' has no recognisable lat/lon dimensions")

    check_on_grid(dataset, lat_name, lon_name, lat, lon)

    if not (time_dim and time_dim in dims):
        return _static_point(dataset, array, lat_name, lon_name, lat, lon)

    try:
        series = extract_series(
            dataset, variable, lat, lon, MODE_TIME, time_dim=time_dim,
            level_dim=find_level_dim(dims), layer_name=layer_name,
        )
    except SeriesError as exc:
        raise ExtractError(str(exc)) from exc

    return np.asarray(series.y, dtype=float), series.used_lat, series.used_lon


# ----------------------------------------------------------------------
# Polygon extraction
# ----------------------------------------------------------------------
def reduce_series(cells, weights, statistic) -> list[float | None]:
    """One value per time step, over the finite cells of each step.

    Mirrors ``stats_dock.summarise``: every statistic is over the finite cells
    alone, and a step with none of them has no value rather than a ``nan`` that
    a reader would take for data.
    """
    cells = np.asarray(cells, dtype=float)
    weights = np.asarray(weights, dtype=float)
    finite = np.isfinite(cells)
    any_finite = finite.any(axis=1)

    if statistic == STAT_MEAN:
        # Weighting by cos(latitude) is what makes this the mean over the
        # region rather than over the grid; see the module docstring.
        spread = np.where(finite, weights[None, :], 0.0)
        total = spread.sum(axis=1)
        with np.errstate(invalid="ignore", divide="ignore"):
            values = (np.where(finite, cells, 0.0) * spread).sum(axis=1) / total
        usable = any_finite & (total > 0)
    elif statistic == STAT_MAX:
        values = np.where(finite, cells, -np.inf).max(axis=1)
        usable = any_finite
    elif statistic == STAT_MIN:
        values = np.where(finite, cells, np.inf).min(axis=1)
        usable = any_finite
    else:
        raise ExtractError(f"'{statistic}' is not a statistic this can extract")

    return [float(value) if ok else None for value, ok in zip(values, usable)]


def region_series(dataset, variable, region: Region, statistic,
                  time_dim=None) -> RegionSeries:
    """One value per time step for a polygon region of one variable.

    The cell selection is resolved once — it cannot change with time — and the
    statistic is then reduced across the whole time axis in one pass. Raises
    :class:`ExtractError` with a sentence fit for the status label whenever the
    region cannot be measured.
    """
    if variable not in dataset.variables:
        raise ExtractError(f"'{variable}' is not in this dataset")

    array = dataset[variable]
    lat_name, lon_name = regionmask.find_lat_lon(array.dims)
    if not lat_name or not lon_name:
        raise ExtractError(f"'{variable}' has no recognisable lat/lon dimensions")

    has_time = bool(time_dim and time_dim in array.dims)

    # Levels and ensembles collapse to their first entry, the convention the
    # rest of the app already uses when it flattens a variable; time is the one
    # extra dimension that survives, because it is what is being walked.
    keep = {lat_name, lon_name} | ({time_dim} if has_time else set())
    for dim in list(array.dims):
        if dim not in keep:
            array = array.isel({dim: 0})

    lats = _coordinate_values(dataset, lat_name)
    lons = _coordinate_values(dataset, lon_name)
    if lats is None or lons is None:
        raise ExtractError(f"'{variable}' has no lat/lon coordinate values to select on")

    geometry = region.geometry
    if geometry is None or geometry.is_empty:
        raise ExtractError("That polygon selection is empty")

    want_360 = regionmask.uses_360(lons)
    try:
        geometry = regionmask.to_longitude_convention(geometry, want_360)
        west, east, south, north = regionmask.box_arguments(geometry, want_360)
    except regionmask.RegionError as exc:
        raise ExtractError(str(exc)) from exc

    lat_index, lon_index = _window(lats, lons, west, south, east, north)
    if lat_index.size == 0 or lon_index.size == 0:
        raise ExtractError(
            "That polygon covers no grid-cell centre — it is finer than this "
            "layer's resolution"
        )

    sub_lats = lats[lat_index]
    sub_lons = lons[lon_index]
    mask = regionmask.grid_mask(geometry, sub_lats, sub_lons)
    if mask.shape != (sub_lats.size, sub_lons.size) or not mask.any():
        raise ExtractError(
            "That polygon does not cover the centre of any grid cell — it is "
            "finer than this layer's resolution"
        )

    # Transposed first so the block is always [time, lat, lon]; a file that
    # stores its dimensions the other way round would otherwise be masked along
    # the wrong axis, and silently report numbers from somewhere else.
    order = (time_dim, lat_name, lon_name) if has_time else (lat_name, lon_name)
    try:
        block = np.asarray(
            array.transpose(*order)
            .isel({lat_name: lat_index, lon_name: lon_index}).values,
            dtype=float,
        )
    except Exception as exc:
        raise ExtractError(f"Could not read that region: {exc}") from exc
    if not has_time:
        block = block[None, :, :]
    if block.shape[0] == 0:
        raise ExtractError(f"'{variable}' has no time steps to extract")

    weights = np.clip(np.cos(np.deg2rad(sub_lats)), 0.0, None)
    weights = np.repeat(weights[:, None], sub_lons.size, axis=1)[mask]
    selected = block[:, mask]

    covered = (float(sub_lons.min()), float(sub_lats.min()),
               float(sub_lons.max()), float(sub_lats.max()))
    cells = RegionSample(selected[0], weights, covered,
                         int(mask.any(axis=1).sum()), int(mask.any(axis=0).sum()))
    return RegionSeries(reduce_series(selected, weights, statistic), cells)


# ----------------------------------------------------------------------
# The run
# ----------------------------------------------------------------------
def region_note(plan: ExtractPlan, sampled=None, cells: int = 0) -> str:
    """The ``# region:`` line: what was measured, and how."""
    if plan.point is not None:
        lat, lon = plan.point
        note = f"point (lat={lat:.6f}, lon={lon:.6f})"
        if sampled is not None:
            note += f" -> sampled cell ({sampled[0]:.6f}, {sampled[1]:.6f})"
        return note

    note = (f"shapefile {plan.region_label} -> {cells} grid "
            f"cell{'' if cells == 1 else 's'}")
    if plan.statistic == STAT_MEAN:
        # Stated in the file because the two means differ by degrees of
        # latitude, not by rounding, and the column of numbers cannot say it.
        note += "; the mean is area-weighted by cos(latitude)"
    return note


def header_lines(plan: ExtractPlan, note: str, generated=None) -> list[str]:
    """The ``#`` comment block written above the table."""
    stamp = (generated or datetime.now()).isoformat(timespec="seconds")
    return [
        "NCExplorer time-series extraction",
        f"source: {plan.source}",
        f"region: {note}",
        f"statistic: {plan.statistic.lower()}",
        f"generated: {stamp}",
    ]


def column_names(plan: ExtractPlan) -> list[str]:
    """One header per selected variable, ``<variable>_<statistic>``."""
    suffix = plan.statistic.lower()
    return [f"{name}_{suffix}" for name in plan.variables]


def write_csv(path, labels, columns, headers, names):
    """Write one row per time step, one column per variable.

    The metadata lines are written straight to the handle rather than through
    the writer: a region line contains commas, so the writer would quote it and
    the ``#`` would no longer start the line — which is the one thing
    ``pandas.read_csv(..., comment='#')`` needs it to do.
    """
    try:
        with open(path, "w", newline="", encoding="utf-8") as handle:
            # A single terminator throughout, so the raw comment lines and the
            # writer's rows do not end differently in the same file.
            writer = csv.writer(handle, lineterminator="\n")
            for line in headers:
                handle.write(f"# {line}\n")
            writer.writerow([TIME_COLUMN] + list(names))
            for index, label in enumerate(labels):
                row = [label]
                for values in columns:
                    value = values[index] if index < len(values) else None
                    row.append("" if value is None else value)
                writer.writerow(row)
    except OSError as exc:
        raise ExtractError(f"Could not write {path}: {exc.strerror or exc}") from exc
    return path


def extract_columns(plan: ExtractPlan, dataset):
    """Every selected variable's column, the shared time labels, and the note."""
    columns = []
    sampled = None      # where a point lookup actually landed
    cells = 0           # how many grid cells a polygon selected

    for variable in plan.variables:
        if plan.point is not None:
            values, used_lat, used_lon = point_series(
                dataset, variable, plan.point[0], plan.point[1],
                time_dim=plan.time_dim, layer_name=plan.layer,
            )
            # One cell has one value, so the mean, maximum and minimum of it are
            # the same number; the statistic survives only in the column name.
            columns.append([float(v) if np.isfinite(v) else None for v in values])
            if sampled is None and used_lat is not None and used_lon is not None:
                sampled = (used_lat, used_lon)
        else:
            series = region_series(dataset, variable, plan.region,
                                   plan.statistic, time_dim=plan.time_dim)
            columns.append(series.values)
            cells = max(cells, int(np.asarray(series.cells.values).size))

    steps = max((len(column) for column in columns), default=0)
    labels = time_labels(dataset, plan.time_dim, steps)
    return columns, labels, region_note(plan, sampled, cells)


def run_extraction(plan: ExtractPlan) -> ExtractResult:
    """Execute a plan. Called on a worker thread; touches no widgets."""
    try:
        if not plan.variables:
            raise ExtractError("Choose at least one variable to extract.")

        # Reopened rather than sharing the layer's dataset: this runs on a
        # worker thread while the UI is still free to redraw from that one.
        with xr.open_dataset(plan.source, decode_times=False) as dataset:
            columns, labels, note = extract_columns(plan, dataset)

        write_csv(plan.output, labels, columns,
                  header_lines(plan, note), column_names(plan))
        return ExtractResult(True, "", plan.output, len(labels), len(columns))

    except ExtractError as exc:
        return ExtractResult(False, str(exc))
    except Exception as exc:
        logger.error("Time-series extraction failed: %s", exc, exc_info=True)
        return ExtractResult(False, str(exc))


def safe_stem(text) -> str:
    """A layer name reduced to something usable as a file name."""
    cleaned = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(text))
    return cleaned.strip("_") or "series"


# ----------------------------------------------------------------------
# Dialog
# ----------------------------------------------------------------------
class ExtractDialog(QDialog):
    """Write a per-timestep statistic of one NetCDF layer to CSV."""

    #: Emitted by the worker thread; Qt marshals it back to the UI thread.
    finished_run = pyqtSignal(object)

    def __init__(self, main_window, layer_name, parent=None):
        super().__init__(parent or main_window)
        self.setWindowTitle(f"Extract time series — {layer_name}")
        self.setMinimumWidth(560)

        self.main_window = main_window
        self.canvas = main_window.geo_canvas
        self.layer_name = layer_name
        self._busy = False

        record = {}
        try:
            record = self.canvas.layers.get(layer_name) or {}
        except Exception as exc:
            logger.debug("Could not read the layer record for '%s': %s", layer_name, exc)
        self.dataset = record.get('dataset')
        data = record.get('data')
        self.source = data if isinstance(data, str) else ""
        if self.dataset is None:
            raise ExtractError(f"'{layer_name}' has no open dataset to extract from")

        self._build_ui()
        self.finished_run.connect(self._on_finished)

        # The same signal the plot dock listens on, so clicking the map fills
        # the point boxes. Dropped again on the way out: a dialog that has gone
        # must not still be reachable from the canvas.
        try:
            self.canvas.map_clicked.connect(self._on_map_click)
        except Exception as exc:
            logger.debug("Could not listen for map clicks: %s", exc)

        self.refresh_polygon_layers()
        self._on_source_toggled()
        self._suggest_output()

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _build_ui(self):
        root = QVBoxLayout(self)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.layer_label = QLabel(self.layer_name)
        self.layer_label.setToolTip(self.source or "no file on disk")
        form.addRow("Source layer:", self.layer_label)

        self.variable_list = QListWidget()
        self.variable_list.setMaximumHeight(130)
        self.variable_list.setToolTip("Each ticked variable becomes one column")
        for name in cfvars.field_variables(self.dataset):
            name = str(name)
            units = variable_units(self.canvas, self.layer_name, self.dataset, name)
            item = QListWidgetItem(f"{name} ({units})" if units else name)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.variable_list.addItem(item)
        form.addRow("Variables:", self.variable_list)
        root.addLayout(form)

        root.addWidget(self._region_group())

        tail = QFormLayout()
        tail.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.statistic_combo = QComboBox()
        self.statistic_combo.addItems(list(STATISTICS))
        self.statistic_combo.setToolTip(
            "What to reduce each timestep to. Over a polygon the mean is "
            "area-weighted by cos(latitude); the extremes are not."
        )
        self.statistic_combo.currentTextChanged.connect(lambda _name: self._suggest_output())
        tail.addRow("Statistic:", self.statistic_combo)

        output_row = QHBoxLayout()
        output_row.setContentsMargins(0, 0, 0, 0)
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Where to write the CSV")
        self.output_edit.textEdited.connect(
            lambda _text: self.output_edit.setProperty("auto", False)
        )
        output_row.addWidget(self.output_edit, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._pick_output)
        output_row.addWidget(browse)
        holder = QWidget()
        holder.setLayout(output_row)
        tail.addRow("Output file:", holder)
        root.addLayout(tail)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: palette(mid);")
        root.addWidget(self.message)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.run_button = buttons.addButton("Run", QDialogButtonBox.ButtonRole.AcceptRole)
        self.run_button.clicked.connect(self.run)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _region_group(self) -> QGroupBox:
        group = QGroupBox("Region")
        layout = QVBoxLayout(group)

        self.point_radio = QRadioButton(SOURCE_POINT)
        self.point_radio.setToolTip("Sample the grid cell nearest one lat/lon")
        self.point_radio.setChecked(True)
        self.point_radio.toggled.connect(lambda _checked: self._on_source_toggled())
        layout.addWidget(self.point_radio)

        self.point_row = QWidget()
        point_layout = QHBoxLayout(self.point_row)
        # Indented so the controls read as belonging to the radio above them.
        point_layout.setContentsMargins(18, 0, 0, 0)
        point_layout.addWidget(QLabel("Latitude:"))
        self.lat_spin = QDoubleSpinBox()
        self.lat_spin.setRange(-90.0, 90.0)
        self.lat_spin.setDecimals(4)
        point_layout.addWidget(self.lat_spin, 1)
        point_layout.addWidget(QLabel("Longitude:"))
        self.lon_spin = QDoubleSpinBox()
        # Wide enough for either convention: a 0…360 file's own coordinates are
        # as valid a thing to type here as a click's −180…180.
        self.lon_spin.setRange(-360.0, 360.0)
        self.lon_spin.setDecimals(4)
        point_layout.addWidget(self.lon_spin, 1)
        layout.addWidget(self.point_row)

        self._prefill_point()

        self.polygon_radio = QRadioButton(SOURCE_SHAPEFILE)
        self.polygon_radio.setToolTip("Reduce every cell inside a loaded polygon")
        layout.addWidget(self.polygon_radio)

        self.polygon_row = QWidget()
        polygon_layout = QHBoxLayout(self.polygon_row)
        polygon_layout.setContentsMargins(18, 0, 0, 0)
        self.polygon_combo = QComboBox()
        self.polygon_combo.currentTextChanged.connect(self._on_polygon_layer_changed)
        polygon_layout.addWidget(self.polygon_combo, 1)
        self.feature_combo = QComboBox()
        self.feature_combo.setToolTip("Which feature of the layer to measure inside")
        polygon_layout.addWidget(self.feature_combo, 1)
        layout.addWidget(self.polygon_row)

        return group

    def _prefill_point(self):
        """Start at the middle of what is on screen, which is usually the subject."""
        try:
            west, east, south, north = self.canvas.extent
            self.lat_spin.setValue((float(south) + float(north)) / 2.0)
            self.lon_spin.setValue((float(west) + float(east)) / 2.0)
        except Exception as exc:
            logger.debug("Could not read the canvas centre: %s", exc)

    # ------------------------------------------------------------------
    # Inputs
    # ------------------------------------------------------------------
    def selected_variables(self) -> list[str]:
        """The ticked variables, in the order their columns will be written."""
        names = []
        for row in range(self.variable_list.count()):
            item = self.variable_list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                names.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return names

    def polygon_layers(self) -> list[str]:
        """Loaded layers that carry polygon geometry."""
        try:
            layers = dict(self.canvas.layers)
        except Exception:
            return []
        found = []
        for name, layer in layers.items():
            if layer.get('type') not in ('polygons', 'shapefile'):
                continue
            if self._features_of(name):
                found.append(name)
        return found

    def _features_of(self, layer_name) -> list[regionmask.Feature]:
        if not layer_name:
            return []
        try:
            return regionmask.layer_features(self.canvas, layer_name)
        except Exception as exc:
            logger.warning("Could not read polygons from '%s': %s", layer_name, exc)
            return []

    def refresh_polygon_layers(self):
        """Rebuild the polygon list, keeping the selection if it survives."""
        names = self.polygon_layers()
        previous = self.polygon_combo.currentText()
        self.polygon_combo.blockSignals(True)
        self.polygon_combo.clear()
        self.polygon_combo.addItems(names or [NO_POLYGON])
        if previous in names:
            self.polygon_combo.setCurrentText(previous)
        self.polygon_combo.blockSignals(False)
        self._on_polygon_layer_changed(self.polygon_combo.currentText())

    def _on_polygon_layer_changed(self, name):
        """Refill the feature list for the newly chosen polygon layer."""
        features = self._features_of(name)
        labels = [ALL_FEATURES] + [f.name for f in features] if features else []
        previous = self.feature_combo.currentText()
        self.feature_combo.blockSignals(True)
        self.feature_combo.clear()
        self.feature_combo.addItems(labels or ["—"])
        if previous in labels:
            self.feature_combo.setCurrentText(previous)
        self.feature_combo.blockSignals(False)
        # Per-feature selection is pointless for a single-feature file.
        self.feature_combo.setVisible(len(labels) > 2)

    def _on_source_toggled(self):
        point = self.point_radio.isChecked()
        self.point_row.setVisible(point)
        self.polygon_row.setVisible(not point)
        if not point and not self.polygon_layers():
            self._set_message("Load a polygon shapefile to average inside it.")

    def _on_map_click(self, lat, lon):
        """Fill the point boxes from a click on the map."""
        if self._busy or not self.point_radio.isChecked():
            return
        self.lat_spin.setValue(float(lat))
        self.lon_spin.setValue(float(lon))
        self._set_message(f"Point set to {lat:.4f}°, {lon:.4f}° from the map.")

    def _suggest_output(self):
        """Refresh the default output name, unless the user has typed one."""
        if self.output_edit.text().strip() and not self.output_edit.property("auto"):
            return
        directory = os.path.dirname(self.source) if self.source else os.path.expanduser("~")
        name = f"{safe_stem(self.layer_name)}_{self.statistic_combo.currentText().lower()}.csv"
        self.output_edit.setText(os.path.join(directory, name))
        self.output_edit.setProperty("auto", True)

    def _pick_output(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Save the extracted series",
            self.output_edit.text() or os.path.expanduser("~"),
            "CSV files (*.csv);;All files (*)",
        )
        if path:
            self.output_edit.setText(path)
            self.output_edit.setProperty("auto", False)

    # ------------------------------------------------------------------
    # Running
    # ------------------------------------------------------------------
    def run(self):
        """Validate everything, then start the extraction in the background."""
        if self._busy:
            return
        try:
            plan = self.plan()
        except ExtractError as exc:
            self._set_message(str(exc))
            return
        except Exception as exc:
            logger.error("Could not prepare the extraction: %s", exc, exc_info=True)
            self._set_message(f"Could not prepare the extraction: {exc}")
            return

        self._busy = True
        self.run_button.setEnabled(False)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self._set_message(f"Extracting… writing {os.path.basename(plan.output)}")
        self.canvas.status_update.emit("Extracting a time series…")

        def work():
            self.finished_run.emit(run_extraction(plan))

        try:
            self.canvas.thread_pool.submit(work)
        except Exception as exc:
            logger.warning("Thread pool rejected the extraction, running inline: %s", exc)
            work()

    def plan(self) -> ExtractPlan:
        """Everything the run needs, or an :class:`ExtractError` saying what is missing."""
        variables = self.selected_variables()
        if not variables:
            raise ExtractError("Tick at least one variable to extract.")

        if not self.source or not os.path.exists(self.source):
            raise ExtractError("This layer has no file on disk to read from.")

        output = self.output_edit.text().strip()
        if not output:
            raise ExtractError("Choose where to write the CSV.")
        if not os.path.splitext(output)[1]:
            output += ".csv"
            self.output_edit.setText(output)
        directory = os.path.dirname(os.path.abspath(output))
        if not os.path.isdir(directory):
            raise ExtractError(f"There is no folder called {directory}.")

        point = region = None
        label = ""
        if self.point_radio.isChecked():
            point = (float(self.lat_spin.value()), float(self.lon_spin.value()))
        else:
            region, label = self.polygon_region()

        statistic = self.statistic_combo.currentText()
        logger.info("Extracting %s of %s from '%s' over %s",
                    statistic.lower(), ", ".join(variables), self.layer_name,
                    "a point" if point else label)

        return ExtractPlan(
            layer=self.layer_name, source=self.source, output=output,
            variables=variables, statistic=statistic,
            time_dim=time_dimension(self.canvas, self.layer_name, self.dataset),
            point=point, region=region, region_label=label,
        )

    def polygon_region(self) -> tuple[Region, str]:
        """The chosen polygon as a region, and the label naming it in the CSV."""
        layer = self.polygon_combo.currentText()
        features = self._features_of(layer)
        if not features:
            raise ExtractError("Load a polygon shapefile to average inside it.")

        choice = self.feature_combo.currentText()
        if choice in (ALL_FEATURES, "—", ""):
            geometry = regionmask.dissolve(features)
            description = f"{layer} (all {len(features)} features)"
        else:
            match = next((f for f in features if f.name == choice), None)
            if match is None:
                raise ExtractError(f"'{choice}' is no longer in that layer")
            geometry = match.geometry
            description = f"{layer}: {choice}"

        if geometry is None or geometry.is_empty:
            raise ExtractError("That polygon selection is empty.")
        return Region(SOURCE_POLYGON, description, geometry=geometry), description

    def _on_finished(self, result: ExtractResult):
        """Report the run on the UI thread."""
        self._busy = False
        self.run_button.setEnabled(True)
        QApplication.restoreOverrideCursor()

        if not result.success:
            self._set_message(result.message or "The extraction failed.")
            self.canvas.status_update.emit("Extraction failed")
            return

        summary = (f"Wrote {result.rows} row(s) × {result.columns} variable(s) "
                   f"to {os.path.basename(result.path)}.")
        self._set_message(summary)
        self.canvas.status_update.emit(summary)
        console = getattr(self.main_window, 'output_console', None)
        if console is not None:
            console.append(f"✓ {summary}")

    def _set_message(self, text):
        self.message.setText(text)
        if text:
            logger.debug("Extract dialog: %s", text)

    def _release_canvas(self):
        """Stop listening to the map. Idempotent: both exits below call it."""
        try:
            self.canvas.map_clicked.disconnect(self._on_map_click)
        except (TypeError, RuntimeError):
            # Already dropped, never connected, or the canvas has gone.
            pass

    def done(self, result):
        # Run and Close both land here without going through closeEvent, so
        # this is the exit that actually matters for a modal dialog.
        self._release_canvas()
        super().done(result)

    def closeEvent(self, event):
        self._release_canvas()
        super().closeEvent(event)
