# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""Which variables in a NetCDF file are fields, and where its horizontal axes are.

Two questions this application asks of every file it opens, and used to answer
by pattern-matching a handful of lowercase names.

**What is a field?** ``xarray`` calls every non-coordinate array a *data
variable*, which includes CF's bookkeeping arrays: cell-boundary variables
(``TIME_bnds``, ``lat_bnds``), the empty container a ``grid_mapping`` points at
(``crs``), cell measures, ancillary flags. None of them is a field a map can
draw, and nothing downstream was excluding them — so a file where the
bookkeeping variable happens to come *first* had the whole application pointed
at it.

CDO writes exactly such a file. Any operator that reduces the time axis
(``timmean``, ``timsum``, ``timpctl``, the ``seas*``/``mon*`` family, …) attaches
``TIME_bnds`` to record the interval it averaged over, and ``TIME_bnds`` sorts
ahead of ``RAINFALL`` in file order. ``data_vars[0]`` then picked a
``(TIME, bnds)`` array, which has no horizontal coordinates at all, and the load
failed with "Could not identify coordinate variables" — on a file that is
perfectly well formed and whose actual field was sitting right behind it.

**Where are longitude and latitude?** By CF, in the ``axis``, ``standard_name``
and ``units`` attributes — not in the spelling of the name. The old lookup
tables carried ``lon``/``lat``/``longitude``/``latitude``/``x``/``y`` in one or
two casings and missed, among others, the ``LONGITUDE``/``LATITUDE`` that Ferret
writes and that CDO preserves. Reading the attributes first makes the answer
right for those files, for rotated and projected grids, and for anything else
that labels its axes the way the convention says to.

Everything here degrades rather than raises: an unreadable attribute means the
next rule is tried, and when no rule matches the caller is told what the
variable actually has (:func:`coordinate_values`) instead of being handed a
bare failure.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# CF bookkeeping variables
# ---------------------------------------------------------------------------

#: Attributes whose value names *other* variables in the same file. Split by how
#: the value is spelled, because CF uses three different grammars for it.
#: ``bounds``/``climatology`` hold one bare name; ``ancillary_variables`` and
#: ``coordinates`` a space-separated list; ``cell_measures``/``formula_terms`` a
#: ``key: value`` map in which only the values are variable names.
_SINGLE_NAME_ATTRS = ("bounds", "climatology")
_NAME_LIST_ATTRS = ("ancillary_variables", "coordinates", "node_coordinates",
                    "edge_coordinates", "face_coordinates")
_MAPPING_ATTRS = ("cell_measures", "formula_terms")

#: Suffixes CF and the tools that follow it give to boundary arrays.
_ANCILLARY_SUFFIXES = ("_bnds", "_bounds", "_vertices", "_corners")


def _attr(variable: Any, name: str) -> str:
    """One attribute of ``variable`` as a stripped string; '' when absent."""
    try:
        value = (getattr(variable, "attrs", None) or {}).get(name)
    except Exception:
        return ""
    if value is None:
        return ""
    return str(value).strip()


def _referenced_names(dataset) -> Set[str]:
    """Every variable named by another variable's CF attributes."""
    named: Set[str] = set()
    try:
        variables = dict(dataset.variables)
    except Exception:
        return named

    for variable in variables.values():
        for attr in _SINGLE_NAME_ATTRS:
            value = _attr(variable, attr)
            if value:
                named.add(value)

        for attr in _NAME_LIST_ATTRS:
            named.update(_attr(variable, attr).split())

        for attr in _MAPPING_ATTRS:
            # "area: areacella volume: volcello" — the keys end in ':', the
            # values are the variable names.
            named.update(token for token in _attr(variable, attr).split()
                         if not token.endswith(":"))

        # grid_mapping has both grammars: a bare name, or the extended
        # "crs: lat lon" form in which the *keys* are the mapping variables.
        grid_mapping = _attr(variable, "grid_mapping")
        if grid_mapping:
            tokens = grid_mapping.split()
            if any(token.endswith(":") for token in tokens):
                named.update(token[:-1] for token in tokens if token.endswith(":"))
            else:
                named.update(tokens)

    return {name for name in named if name in variables}


def ancillary_names(dataset) -> Set[str]:
    """Names in ``dataset`` that record *about* the data rather than hold it.

    Three sources, in descending order of trustworthiness: what the file's own
    CF attributes point at, the ``grid_mapping_name`` that marks a CRS
    container, and the ``_bnds``/``_bounds`` naming convention for files that
    write boundaries without declaring them.
    """
    names = _referenced_names(dataset)

    try:
        variables = dict(dataset.variables)
    except Exception:
        return names

    for raw, variable in variables.items():
        name = str(raw)
        if _attr(variable, "grid_mapping_name"):
            names.add(name)
        elif name.lower().endswith(_ANCILLARY_SUFFIXES):
            names.add(name)

    return names


def field_variables(dataset) -> List[str]:
    """The data variables that hold measurements, in file order.

    Falls back to the unfiltered list when filtering would leave nothing: a file
    whose only variable is called ``something_bounds`` is odd, but showing the
    user an empty variable list would be worse than showing them that one.
    """
    try:
        all_names = [str(name) for name in dataset.data_vars]
    except Exception:
        return []

    skip = ancillary_names(dataset)
    fields = [name for name in all_names if name not in skip]
    if not fields:
        logger.debug("Every data variable looks ancillary (%s); keeping them all.",
                     ", ".join(all_names))
        return all_names
    return fields


def primary_variable(dataset, preferred: Optional[str] = None) -> Optional[str]:
    """The variable to show when nobody has chosen one.

    ``preferred`` wins whenever it is actually in the file, so a layer's
    recorded variable, a saved project and the variable picker all keep their
    choice. Otherwise: the first field that carries both horizontal
    coordinates — the first thing that can be *drawn* — and only then the first
    field of any shape, which is what a time series from ``fldmean`` is.
    """
    if preferred is not None:
        name = str(preferred)
        try:
            if name in dataset.data_vars:
                return name
        except Exception:
            pass

    names = field_variables(dataset)
    if not names:
        return None

    for name in names:
        try:
            lon, lat = lonlat_names(dataset[name])
        except Exception:
            continue
        if lon and lat:
            return name
    return names[0]


# ---------------------------------------------------------------------------
# Horizontal coordinates
# ---------------------------------------------------------------------------

_LON_STANDARD_NAMES = frozenset({
    "longitude", "grid_longitude", "projection_x_coordinate",
})
_LAT_STANDARD_NAMES = frozenset({
    "latitude", "grid_latitude", "projection_y_coordinate",
})

#: CF allows several spellings of the degree units; compared with whitespace
#: removed and case folded, so "degrees East" and "degrees_east" both land here.
_LON_UNITS = frozenset({
    "degrees_east", "degree_east", "degrees_e", "degree_e", "degreeseast",
    "degreeeast", "degreese", "degreee",
})
_LAT_UNITS = frozenset({
    "degrees_north", "degree_north", "degrees_n", "degree_n", "degreesnorth",
    "degreenorth", "degreesn", "degreen",
})

#: Last resort, compared case-insensitively. Ordered: the unambiguous spellings
#: first, the single letters last, so a file carrying both ``lon`` and ``x``
#: resolves to ``lon``.
_LON_FALLBACK_NAMES = ("lon", "longitude", "long", "nav_lon", "rlon", "lon_rho",
                       "xc", "x")
_LAT_FALLBACK_NAMES = ("lat", "latitude", "nav_lat", "rlat", "lat_rho",
                       "yc", "y")


def axis_of(variable) -> Optional[str]:
    """``'X'``, ``'Y'`` or None for one variable, read from its CF attributes.

    Attribute order is the convention's own order of authority: ``axis`` states
    the answer outright, ``standard_name`` names the quantity, and ``units`` of
    ``degrees_east``/``degrees_north`` can only be a horizontal coordinate.
    """
    axis = _attr(variable, "axis").upper()
    if axis in ("X", "Y"):
        return axis

    standard_name = _attr(variable, "standard_name").lower()
    if standard_name in _LON_STANDARD_NAMES:
        return "X"
    if standard_name in _LAT_STANDARD_NAMES:
        return "Y"

    units = _attr(variable, "units").lower().replace(" ", "")
    if units in _LON_UNITS:
        return "X"
    if units in _LAT_UNITS:
        return "Y"

    return None


def _searchable(obj) -> Dict[str, Any]:
    """Name → variable for everything in ``obj`` that could be a coordinate.

    Coordinates first, so a dataset that carries lon/lat both as a coordinate
    and as a plain variable resolves to the coordinate. A DataArray has no
    ``.variables``; a Dataset's includes its data variables, which is where
    a file that never declared its axes as coordinates keeps them.
    """
    found: Dict[str, Any] = {}
    for mapping in (getattr(obj, "coords", None), getattr(obj, "variables", None)):
        if mapping is None:
            continue
        try:
            items = list(mapping.items())
        except Exception:
            continue
        for name, variable in items:
            found.setdefault(str(name), variable)
    return found


def _by_name(candidates: Dict[str, Any], wanted: Sequence[str]) -> Optional[str]:
    lowered = {name.lower(): name for name in candidates}
    for candidate in wanted:
        match = lowered.get(candidate)
        if match:
            return match
    return None


def lonlat_names(obj) -> Tuple[Optional[str], Optional[str]]:
    """``(longitude_name, latitude_name)`` in a Dataset or DataArray.

    Either may be None. Attributes decide first (see :func:`axis_of`); the name
    table is only consulted for an axis the attributes did not identify, so a
    file that labels its axes correctly is never second-guessed by a spelling.
    """
    candidates = _searchable(obj)

    lon = lat = None
    for name, variable in candidates.items():
        axis = axis_of(variable)
        if axis == "X" and lon is None:
            lon = name
        elif axis == "Y" and lat is None:
            lat = name

    if lon is None:
        lon = _by_name(candidates, _LON_FALLBACK_NAMES)
    if lat is None:
        lat = _by_name(candidates, _LAT_FALLBACK_NAMES)
    return lon, lat


def horizontal_dims(obj) -> Set[str]:
    """The dimensions ``obj``'s horizontal coordinates span.

    What a reducer has to leave alone when it takes every other dimension at
    its first entry. Asking the coordinates rather than a list of dimension
    names covers a rotated grid (``rlat``/``rlon``), a curvilinear one (where
    both axes are two-dimensional) and anything else that does not spell its
    dimensions the way a regular lon/lat grid does.
    """
    dims: Set[str] = set()
    for name in lonlat_names(obj):
        if not name:
            continue
        try:
            dims.update(str(dim) for dim in obj[name].dims)
        except Exception:
            continue
    return dims


def horizontal_points(dataset) -> Optional[int]:
    """How many horizontal gridpoints ``dataset`` has, or None when it has none.

    The product of the sizes of the dimensions the two axes *span*, not of the
    axes themselves, so a curvilinear grid — where ``lon`` and ``lat`` are both
    ``(y, x)`` — is counted once rather than squared.
    """
    lon, lat = lonlat_names(dataset)
    if not lon or not lat:
        return None
    try:
        spanned = dict(dataset[lon].sizes)
        spanned.update(dataset[lat].sizes)
        if not spanned:
            return None
        total = 1
        for size in spanned.values():
            total *= int(size)
        return total
    except Exception:
        return None


def coordinate_values(data_array):
    """``(lons, lats)`` for a field, or a ValueError that says what is missing.

    The fallback for a file whose axes carry no usable attributes *and* no
    recognisable name is the array's own last two dimensions, which for a CF
    file are (…, Y, X) — the ordering the convention requires and essentially
    every writer follows.
    """
    lon_name, lat_name = lonlat_names(data_array)
    coords = getattr(data_array, "coords", {})
    if lon_name in coords and lat_name in coords:
        return coords[lon_name].values, coords[lat_name].values

    dims = [str(dim) for dim in getattr(data_array, "dims", ())]
    if len(dims) >= 2 and dims[-2] in coords and dims[-1] in coords:
        return coords[dims[-1]].values, coords[dims[-2]].values

    name = str(getattr(data_array, "name", None) or "this variable")
    raise ValueError(
        f"'{name}' has no longitude/latitude coordinates to place it on the "
        f"map — its dimensions are ({', '.join(dims) or 'none'}). Pick another "
        f"variable in the layer's properties."
    )
