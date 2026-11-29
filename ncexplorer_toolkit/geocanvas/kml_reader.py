# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""Reading KML and KMZ without GDAL's KML driver.

Why this module exists
----------------------
KML is the one vector format in :mod:`.formats` whose availability used to
depend on *which wheel* happened to supply geopandas' I/O engine. geopandas 1.x
picks its engine at call time — pyogrio first, then fiona — and the two vendor
different GDAL builds: pyogrio's carries the ``KML`` and ``LIBKML`` drivers and
fiona's does not. ``build.py`` excludes pyogrio from the frozen app on purpose,
so the packaged NCExplorer had exactly one engine, fiona, and a user who opened
a ``.kmz`` was told to ``pip install pyogrio`` — advice that cannot be followed
against an application bundle.

A KML document is XML, and a KMZ is a zip holding one. Neither needs GDAL. This
module reads them with the standard library and shapely, so the format works
identically in a source checkout and in the packaged app, and the refusal
dialog is gone rather than reworded.

What is read
------------
Every ``Placemark`` anywhere in the document — ``Document`` and ``Folder``
nesting is walked rather than assumed one level deep — and from each one:

* ``Point``, ``LineString``, ``LinearRing``, ``Polygon`` (with its inner
  boundaries as holes), ``MultiGeometry`` and ``gx:Track``;
* ``name`` and ``description``;
* ``ExtendedData`` values, both the ``Data``/``value`` and the
  ``SchemaData``/``SimpleData`` spellings, as ordinary columns;
* the enclosing ``Folder`` names, joined with ``/``, as ``folder`` — the one
  piece of structure that is lost when a nested document is flattened into a
  table, and the thing a user looks for when two layers share a name.

What is not read is styling: ``Style``, ``StyleMap`` and ``IconStyle`` describe
how Google Earth would draw the feature, and the canvas draws vector layers
with its own symbology. ``NetworkLink`` is not followed either — it points at a
URL, and opening a local file must not make network requests.

Coordinates are longitude, latitude and an optional altitude in that order, and
always WGS 84: the KML specification fixes the CRS, so the frame carries
``EPSG:4326`` without having to guess (``vector_io.to_canvas_crs`` otherwise
has to assume it, and logs a warning while doing so).
"""

from __future__ import annotations

import logging
import os
import zipfile
from xml.etree import ElementTree

logger = logging.getLogger(__name__)

#: The CRS every KML document is in, by specification rather than by sniffing.
KML_CRS = "EPSG:4326"

#: Refuse to inflate more than this from one KMZ. A zip archive can expand to
#: far more than its size on disk, and a file chosen in an Open dialog is not
#: necessarily one the user made. 256 MB is far beyond any real KMZ — the
#: largest in common circulation are a few megabytes — and far below anything
#: that would trouble the machine.
MAX_INFLATED_BYTES = 256 * 1024 * 1024


class KMLReadError(RuntimeError):
    """The file is not a KML document this reader can make sense of.

    Raised with a sentence written for the user, because the vector load path
    surfaces ``str(exc)`` directly.
    """


# --------------------------------------------------------------------------
# Extensions
# --------------------------------------------------------------------------
def handles(path) -> bool:
    """Whether this module is the reader for ``path``."""
    return str(path).lower().endswith((".kml", ".kmz"))


# --------------------------------------------------------------------------
# Getting at the XML
# --------------------------------------------------------------------------
def _documents(path) -> list[bytes]:
    """The KML document(s) inside ``path``, as bytes.

    A plain ``.kml`` is one document. A ``.kmz`` is a zip that holds at least
    one and may hold several — ``doc.kml`` is a convention, not a rule, and
    exporters that split a large export write several — so every ``.kml``
    member is returned, ``doc.kml`` first so its features keep document order.
    """
    text = str(path)
    if not text.lower().endswith(".kmz"):
        with open(text, "rb") as handle:
            return [handle.read()]

    try:
        archive = zipfile.ZipFile(text)
    except (OSError, zipfile.BadZipFile) as exc:
        raise KMLReadError(
            f"{os.path.basename(text)} is not a readable KMZ archive. A KMZ is "
            f"a zip file containing a KML document; this one could not be "
            f"opened as one."
        ) from exc

    with archive:
        members = [info for info in archive.infolist()
                   if info.filename.lower().endswith(".kml")]
        if not members:
            raise KMLReadError(
                f"{os.path.basename(text)} contains no KML document. A KMZ "
                f"must hold at least one .kml file; this archive holds "
                f"{len(archive.namelist())} other file(s)."
            )

        members.sort(key=lambda info:
                     (os.path.basename(info.filename).lower() != "doc.kml",
                      info.filename.lower()))

        total = sum(info.file_size for info in members)
        if total > MAX_INFLATED_BYTES:
            raise KMLReadError(
                f"{os.path.basename(text)} expands to {total / 1e6:.0f} MB of "
                f"KML, which is past the {MAX_INFLATED_BYTES / 1e6:.0f} MB this "
                f"reader will inflate from one archive."
            )

        return [archive.read(info) for info in members]


def _parse(payload: bytes, source: str):
    """``payload`` as an element tree, with a legible error when it is not XML."""
    try:
        return ElementTree.fromstring(payload)
    except ElementTree.ParseError as exc:
        raise KMLReadError(
            f"{os.path.basename(source)} is not valid XML, so it cannot be "
            f"read as KML: {exc}"
        ) from exc


def _tag(element) -> str:
    """An element's local name, with any namespace stripped.

    KML documents in the wild carry the 2.2 namespace, the 2.0 and 2.1 ones,
    the ``gx`` extension namespace, or none at all — some exporters omit it
    entirely. Matching on the local name reads all of them, where matching on
    a qualified name reads whichever one was hard-coded.
    """
    tag = element.tag
    if isinstance(tag, str) and "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag if isinstance(tag, str) else ""


def _child_text(element, name: str) -> str:
    for child in element:
        if _tag(child) == name:
            return (child.text or "").strip()
    return ""


def _children(element, name: str) -> list:
    return [child for child in element if _tag(child) == name]


# --------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------
#: The geometry elements a Placemark may carry, as KML spells them.
_GEOMETRY_TAGS = frozenset({
    "Point", "LineString", "LinearRing", "Polygon", "MultiGeometry", "Track",
    "MultiTrack", "Model",
})


def _coordinates(text: str) -> list[tuple[float, float]]:
    """A KML ``<coordinates>`` body as (lon, lat) pairs.

    The separator between tuples is "whitespace" in the specification, which in
    practice means newlines and indentation as often as single spaces, and the
    altitude is optional. A tuple that does not parse is skipped rather than
    failing the file: one malformed vertex in a hand-edited track should cost
    that vertex, not the layer.
    """
    points: list[tuple[float, float]] = []
    for token in (text or "").split():
        parts = token.split(",")
        if len(parts) < 2:
            continue
        try:
            points.append((float(parts[0]), float(parts[1])))
        except ValueError:
            continue
    return points


def _track_coordinates(element) -> list[tuple[float, float]]:
    """A ``gx:Track``'s positions, which are spelled differently from the rest.

    A Track carries one ``gx:coord`` per sample and separates the numbers with
    spaces rather than commas — ``<gx:coord>77.2 28.6 0</gx:coord>`` — so the
    ordinary coordinate parser reads each one as a single malformed tuple and
    returns nothing.
    """
    points: list[tuple[float, float]] = []
    for child in element.iter():
        if _tag(child) != "coord":
            continue
        parts = (child.text or "").split()
        if len(parts) < 2:
            continue
        try:
            points.append((float(parts[0]), float(parts[1])))
        except ValueError:
            continue
    return points


def _ring(element):
    """A ``LinearRing``'s coordinates, closed if the document left it open."""
    points = _coordinates(_child_text(element, "coordinates"))
    if len(points) >= 3 and points[0] != points[-1]:
        points.append(points[0])
    return points if len(points) >= 4 else []


def _geometry(element):
    """One KML geometry element as a shapely geometry, or None.

    None rather than an exception for anything unrepresentable — a ``Model``
    (a COLLADA mesh), a ``Point`` with no coordinates, a ``Polygon`` whose
    outer ring has two vertices. The caller drops the feature; the rest of the
    document still loads, which is what a user with one bad placemark in a
    thousand needs.
    """
    from shapely.geometry import (
        GeometryCollection, LineString, MultiLineString, MultiPoint,
        MultiPolygon, Point, Polygon,
    )

    kind = _tag(element)

    if kind == "Point":
        points = _coordinates(_child_text(element, "coordinates"))
        return Point(points[0]) if points else None

    if kind in ("LineString", "LinearRing"):
        points = _coordinates(_child_text(element, "coordinates"))
        return LineString(points) if len(points) >= 2 else None

    if kind in ("Track", "MultiTrack"):
        points = _track_coordinates(element)
        if len(points) >= 2:
            return LineString(points)
        return Point(points[0]) if points else None

    if kind == "Polygon":
        outer: list[tuple[float, float]] = []
        for boundary in _children(element, "outerBoundaryIs"):
            for ring in _children(boundary, "LinearRing"):
                outer = _ring(ring)
                break
            if outer:
                break
        if not outer:
            return None
        holes = []
        for boundary in _children(element, "innerBoundaryIs"):
            for ring in _children(boundary, "LinearRing"):
                hole = _ring(ring)
                if hole:
                    holes.append(hole)
        try:
            return Polygon(outer, holes)
        except (ValueError, TypeError):
            logger.debug("Skipping an unbuildable KML polygon", exc_info=True)
            return None

    if kind == "MultiGeometry":
        parts = [_geometry(child) for child in element
                 if _tag(child) in _GEOMETRY_TAGS]
        parts = [part for part in parts if part is not None and not part.is_empty]
        if not parts:
            return None
        if len(parts) == 1:
            return parts[0]
        kinds = {part.geom_type for part in parts}
        # A homogeneous MultiGeometry becomes the matching Multi* type, because
        # that is what every other reader produces for it and what
        # ``vector_io.split_by_geometry`` groups without exploding. A mixed one
        # has no such type and stays a GeometryCollection, which that function
        # explodes into its parts.
        if kinds == {"Point"}:
            return MultiPoint([part for part in parts])
        if kinds == {"LineString"}:
            return MultiLineString([part for part in parts])
        if kinds == {"Polygon"}:
            return MultiPolygon([part for part in parts])
        return GeometryCollection(parts)

    return None


# --------------------------------------------------------------------------
# Attributes
# --------------------------------------------------------------------------
def _extended_data(placemark) -> dict[str, str]:
    """``ExtendedData`` as plain columns, in both spellings KML allows.

    ``<Data name="x"><value>1</value></Data>`` is the untyped form and
    ``<SchemaData><SimpleData name="x">1</SimpleData></SchemaData>`` the typed
    one. Exporters disagree about which to write — Google Earth writes the
    first, ogr2ogr the second — so a reader that handles one of them drops
    every attribute of half the files it is given.
    """
    attributes: dict[str, str] = {}
    for container in _children(placemark, "ExtendedData"):
        for entry in container.iter():
            tag = _tag(entry)
            if tag == "Data":
                name = entry.get("name")
                if name:
                    attributes[name] = _child_text(entry, "value")
            elif tag == "SimpleData":
                name = entry.get("name")
                if name:
                    attributes[name] = (entry.text or "").strip()
    return attributes


def _placemarks(element, folders: tuple[str, ...] = ()):
    """Every Placemark under ``element``, with the Folder names above it.

    Recursive rather than ``element.iter("Placemark")`` because the folder path
    is the point: a KMZ export of administrative boundaries routinely nests
    state inside country, and flattening that away leaves two hundred features
    called "boundary" with nothing to tell them apart.
    """
    for child in element:
        tag = _tag(child)
        if tag == "Placemark":
            yield child, folders
        elif tag == "Folder":
            name = _child_text(child, "name")
            yield from _placemarks(child, folders + (name,) if name else folders)
        elif tag in ("kml", "Document", "GroundOverlay", "ScreenOverlay"):
            yield from _placemarks(child, folders)
        elif len(child):
            # Anything else that has children may still contain placemarks —
            # gx:Tour and vendor extensions both wrap them — and walking it
            # costs nothing on a document that does not.
            yield from _placemarks(child, folders)


# --------------------------------------------------------------------------
# The reader
# --------------------------------------------------------------------------
def read(path):
    """``path`` as a GeoDataFrame in :data:`KML_CRS`.

    Raises :class:`KMLReadError` when the file is not readable as KML at all —
    unopenable archive, malformed XML, or a document with no drawable feature
    in it. Those three are different sentences on purpose: "nothing drew" and
    "the file is corrupt" send a user to different places.
    """
    import geopandas as gpd

    source = str(path)
    records: list[dict] = []
    geometries: list = []

    for payload in _documents(source):
        root = _parse(payload, source)
        for placemark, folders in _placemarks(root):
            geometry = None
            for child in placemark:
                if _tag(child) in _GEOMETRY_TAGS:
                    geometry = _geometry(child)
                    if geometry is not None and not geometry.is_empty:
                        break
                    geometry = None
            if geometry is None:
                continue

            record = {
                "name": _child_text(placemark, "name"),
                "description": _child_text(placemark, "description"),
            }
            if folders:
                record["folder"] = "/".join(folders)
            record.update(_extended_data(placemark))
            records.append(record)
            geometries.append(geometry)

    if not geometries:
        raise KMLReadError(
            f"{os.path.basename(source)} contains no placemark with a geometry "
            f"this reader can draw. KML features that are only styling, an "
            f"image overlay or a link to another document carry no coordinates "
            f"of their own."
        )

    logger.debug("Read %d feature(s) from %s", len(geometries), source)
    return gpd.GeoDataFrame(records, geometry=geometries, crs=KML_CRS)
