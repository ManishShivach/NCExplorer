// Status of the macOS PROJ library conflict (pyproj vs Rasterio), shown in
// the FAQ. Edit these by hand, and only from evidence. Nothing here is
// inferred from release data, because a published release is not
// necessarily a fixed one.

export const MACOS_PROJ = {
  /**
   * Version of a published release that has been CONFIRMED on a Mac to start
   * and to handle projections, GeoTIFF and shapefile layers without the
   * PROJ error, e.g. '1.0.1'. Leave null until that test has been done.
   */
  fixedReleaseVersion: null as string | null,

  /**
   * Set to true only after the repair script has been run on a Mac against a
   * build that showed the error, and the repaired app then started and
   * handled projections, GeoTIFF and shapefile layers.
   */
  scriptConfirmedOnMac: false,

  /** Date of the last review of this status (shown on the page). */
  reviewed: '2026-11-20',

  /** What the script was checked against (shown on the download card). */
  checkedAgainst:
    'NCExplorer 1.0.0 macOS app built with build.py on Apple silicon (Python 3.13, Rasterio 1.5.2, PROJ 9.8.1)',
};
