# Copyright (c) 2026 Manish Shivach
# SPDX-License-Identifier: MIT
"""The bundled KML/KMZ parser.

KML was the one vector format whose availability depended on which wheel
supplied geopandas' I/O engine: the driver lives in pyogrio's GDAL build and
not in fiona's, and ``build.py`` excludes pyogrio from the frozen app. A user
of the packaged build who opened a ``.kmz`` was told to ``pip install
pyogrio`` — into an application bundle.

``geocanvas/kml_reader.py`` removes the dependency rather than rewording the
refusal, so what is worth guarding here is the parsing itself: the shapes KML
can hold, the two spellings of ExtendedData, the ``gx:Track`` coordinate
format that looks like the ordinary one and is not, and the three ways a file
can be unreadable — each of which has to fail with its own sentence, because
"corrupt archive" and "nothing drawable in it" send a user to different places.
"""

from __future__ import annotations

import zipfile

import pytest

pytest.importorskip("geopandas")
pytest.importorskip("shapely")

from ncexplorer_toolkit.geocanvas import kml_reader


HEADER = '<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2">'


def write_kml(path, body: str):
    path.write_text(f"{HEADER}<Document>{body}</Document></kml>")
    return path


# ------------------------------------------------------------------ shapes ---
def test_point_line_and_polygon_each_come_back_as_themselves(tmp_path):
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><name>P</name><Point>
        <coordinates>77.2,28.6,0</coordinates></Point></Placemark>
      <Placemark><name>L</name><LineString>
        <coordinates>70,20 75,25 80,30</coordinates></LineString></Placemark>
      <Placemark><name>A</name><Polygon><outerBoundaryIs><LinearRing>
        <coordinates>70,20 80,20 80,30 70,30 70,20</coordinates>
      </LinearRing></outerBoundaryIs></Polygon></Placemark>''')

    gdf = kml_reader.read(path)
    assert list(gdf.geometry.geom_type) == ["Point", "LineString", "Polygon"]
    assert list(gdf["name"]) == ["P", "L", "A"]
    assert gdf.crs.to_epsg() == 4326


def test_inner_boundaries_become_holes(tmp_path):
    """A hole dropped is a polygon that covers ground it does not cover."""
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><Polygon>
        <outerBoundaryIs><LinearRing><coordinates>
          70,20 80,20 80,30 70,30 70,20</coordinates></LinearRing></outerBoundaryIs>
        <innerBoundaryIs><LinearRing><coordinates>
          72,22 74,22 74,24 72,24 72,22</coordinates></LinearRing></innerBoundaryIs>
      </Polygon></Placemark>''')

    polygon = kml_reader.read(path).geometry.iloc[0]
    assert len(polygon.interiors) == 1


def test_an_unclosed_ring_is_closed_rather_than_refused(tmp_path):
    """Exporters write open rings; shapely refuses them. Closing is the fix."""
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><Polygon><outerBoundaryIs><LinearRing><coordinates>
        70,20 80,20 80,30 70,30</coordinates></LinearRing></outerBoundaryIs>
      </Polygon></Placemark>''')

    polygon = kml_reader.read(path).geometry.iloc[0]
    assert polygon.geom_type == "Polygon"
    assert polygon.area == pytest.approx(100.0)


def test_homogeneous_multigeometry_becomes_a_multi_type(tmp_path):
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><MultiGeometry>
        <Point><coordinates>70,20</coordinates></Point>
        <Point><coordinates>75,25</coordinates></Point>
      </MultiGeometry></Placemark>''')

    assert kml_reader.read(path).geometry.iloc[0].geom_type == "MultiPoint"


def test_mixed_multigeometry_stays_a_collection(tmp_path):
    """There is no Multi* type for it, and vector_io explodes collections."""
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><MultiGeometry>
        <Point><coordinates>70,20</coordinates></Point>
        <LineString><coordinates>70,20 75,25</coordinates></LineString>
      </MultiGeometry></Placemark>''')

    assert kml_reader.read(path).geometry.iloc[0].geom_type == "GeometryCollection"


def test_gx_track_coordinates_are_space_separated_not_comma_separated(tmp_path):
    """The one geometry whose coordinate spelling differs from every other.

    ``<gx:coord>77.2 28.6 0</gx:coord>`` read by the ordinary parser yields a
    single malformed tuple and therefore an empty track.
    """
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark xmlns:gx="http://www.google.com/kml/ext/2.2"><gx:Track>
        <when>2026-01-01T00:00:00Z</when><gx:coord>70 20 0</gx:coord>
        <when>2026-01-01T01:00:00Z</when><gx:coord>71 21 0</gx:coord>
      </gx:Track></Placemark>''')

    track = kml_reader.read(path).geometry.iloc[0]
    assert track.geom_type == "LineString"
    assert list(track.coords) == [(70.0, 20.0), (71.0, 21.0)]


def test_a_document_with_no_namespace_still_reads(tmp_path):
    """Some exporters omit it; matching on a qualified name reads none of them."""
    (tmp_path / "a.kml").write_text(
        "<kml><Document><Placemark><Point>"
        "<coordinates>70,20</coordinates></Point></Placemark></Document></kml>")

    assert len(kml_reader.read(tmp_path / "a.kml")) == 1


def test_a_malformed_vertex_costs_that_vertex_and_not_the_file(tmp_path):
    path = write_kml(tmp_path / "a.kml", '''
      <Placemark><LineString><coordinates>
        70,20 nonsense 75,25 80,30</coordinates></LineString></Placemark>''')

    assert len(kml_reader.read(path).geometry.iloc[0].coords) == 3


# -------------------------------------------------------------- attributes ---
def test_folder_nesting_survives_as_a_column(tmp_path):
    """Flattening it away leaves identically named features nothing to sort by."""
    (tmp_path / "a.kml").write_text(
        f"{HEADER}<Document><Folder><name>India</name>"
        "<Folder><name>Gujarat</name><Placemark><name>b</name><Point>"
        "<coordinates>72,22</coordinates></Point></Placemark></Folder>"
        "</Folder></Document></kml>")

    assert kml_reader.read(tmp_path / "a.kml")["folder"].iloc[0] == "India/Gujarat"


@pytest.mark.parametrize("extended", [
    '<ExtendedData><Data name="pop"><value>20</value></Data></ExtendedData>',
    '<ExtendedData><SchemaData><SimpleData name="pop">20</SimpleData>'
    '</SchemaData></ExtendedData>',
])
def test_both_extended_data_spellings_become_columns(tmp_path, extended):
    """Google Earth writes the first, ogr2ogr the second."""
    path = write_kml(tmp_path / "a.kml", f'''
      <Placemark>{extended}
        <Point><coordinates>70,20</coordinates></Point></Placemark>''')

    assert kml_reader.read(path)["pop"].iloc[0] == "20"


# --------------------------------------------------------------------- kmz ---
def test_a_kmz_reads_the_kml_inside_it(tmp_path):
    kml = write_kml(tmp_path / "inner.kml", '''
      <Placemark><Point><coordinates>70,20</coordinates></Point></Placemark>''')
    kmz = tmp_path / "a.kmz"
    with zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(kml, "doc.kml")

    assert len(kml_reader.read(kmz)) == 1


def test_a_kmz_whose_entry_is_not_called_doc_kml_still_reads(tmp_path):
    """doc.kml is a convention, and exporters do not all follow it."""
    kml = write_kml(tmp_path / "inner.kml", '''
      <Placemark><Point><coordinates>70,20</coordinates></Point></Placemark>''')
    kmz = tmp_path / "a.kmz"
    with zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(kml, "layers/boundaries.kml")

    assert len(kml_reader.read(kmz)) == 1


def test_every_kml_in_a_multi_document_kmz_is_read(tmp_path):
    first = write_kml(tmp_path / "1.kml", '''
      <Placemark><Point><coordinates>70,20</coordinates></Point></Placemark>''')
    second = write_kml(tmp_path / "2.kml", '''
      <Placemark><Point><coordinates>75,25</coordinates></Point></Placemark>''')
    kmz = tmp_path / "a.kmz"
    with zipfile.ZipFile(kmz, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(first, "doc.kml")
        archive.write(second, "extra.kml")

    assert len(kml_reader.read(kmz)) == 2


# ------------------------------------------------------------- the refusals ---
def test_a_kmz_that_is_not_a_zip_says_so(tmp_path):
    (tmp_path / "a.kmz").write_text("this is not a zip archive")
    with pytest.raises(kml_reader.KMLReadError) as excinfo:
        kml_reader.read(tmp_path / "a.kmz")
    assert "readable KMZ archive" in str(excinfo.value)


def test_a_kmz_holding_no_kml_says_so(tmp_path):
    kmz = tmp_path / "a.kmz"
    with zipfile.ZipFile(kmz, "w") as archive:
        archive.writestr("icons/pin.png", b"\x89PNG")
    with pytest.raises(kml_reader.KMLReadError) as excinfo:
        kml_reader.read(kmz)
    assert "no KML document" in str(excinfo.value)


def test_malformed_xml_says_so(tmp_path):
    (tmp_path / "a.kml").write_text("<kml><Document><Placemark>")
    with pytest.raises(kml_reader.KMLReadError) as excinfo:
        kml_reader.read(tmp_path / "a.kml")
    assert "not valid XML" in str(excinfo.value)


def test_a_document_with_nothing_drawable_says_that_instead(tmp_path):
    """A different sentence from "corrupt": the file is fine, it has no geometry."""
    path = write_kml(tmp_path / "a.kml", '''
      <Style id="s"><IconStyle><scale>1.1</scale></IconStyle></Style>
      <Placemark><name>styling only</name></Placemark>''')
    with pytest.raises(kml_reader.KMLReadError) as excinfo:
        kml_reader.read(path)
    assert "no placemark with a geometry" in str(excinfo.value)


def test_a_network_link_is_not_followed(tmp_path):
    """Opening a local file must not make a network request."""
    path = write_kml(tmp_path / "a.kml", '''
      <NetworkLink><Link><href>https://example.invalid/x.kml</href></Link>
      </NetworkLink>
      <Placemark><Point><coordinates>70,20</coordinates></Point></Placemark>''')

    gdf = kml_reader.read(path)
    assert len(gdf) == 1


def test_handles_only_claims_the_two_extensions():
    assert kml_reader.handles("a.kml") and kml_reader.handles("A.KMZ")
    assert not kml_reader.handles("a.geojson")
