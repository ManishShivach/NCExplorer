// Real NCExplorer screenshots supplied by the developer (assest/ in the repo).
// The main-window image has the File Explorer's home-folder path and folder
// names blurred in this website copy only, for privacy. Nothing else is edited.
import type { ImageMetadata } from 'astro';
import mainWindow from '../assets/screenshots/main-window.png';
import modelBuilder from '../assets/screenshots/model-builder.png';
import layerStack from '../assets/screenshots/layer-stack.png';
import projections from '../assets/screenshots/projections.png';

export interface Shot {
  id: string;
  src: ImageMetadata;
  title: string;
  caption: string;
  alt: string;
}

export const SHOTS: Record<string, Shot> = {
  mainWindow: {
    id: 'main-window',
    src: mainWindow,
    title: 'The main window',
    caption:
      'Basemap and projection pickers and the seventeen operator categories along the top; File Explorer and Layer Manager on the left; the map canvas with its navigation controls; the Output console and run buttons below.',
    alt: 'NCExplorer main window in a dark theme. A toolbar with Basemap and Projection drop-downs, a Batch button, an operator search box and a row of category icons. Left panels: File Explorer with path, filters and folder list (folder names blurred) and Layer Manager. Centre: a world map in PlateCarree projection with zoom controls. Bottom: an Output console and buttons for Execute, Cancel, Save Output, Visualize Output and Clear Output.',
  },
  modelBuilder: {
    id: 'model-builder',
    src: modelBuilder,
    title: 'Model builder',
    caption:
      'A processing graph: sample.nc feeds timmean and sellonlatbox, and sub recombines them into anom.nc. Validation runs while you draw — here it flags that sellonlatbox still needs its four coordinates, so the run stays blocked until they are filled in.',
    alt: 'NCExplorer model builder. Left: the operator palette grouped into categories. Centre: a graph where an input node sample.nc connects to timmean and sellonlatbox nodes, both feeding a sub node that writes anom.nc. Right: the selected node’s fields lon1, lon2, lat1 and lat2, an Issues panel reporting “sellonlatbox needs values for lon1, lon2, lat1, lat2”, and a Commands panel.',
  },
  layerStack: {
    id: 'layer-stack',
    src: layerStack,
    title: 'Layers on the map',
    caption:
      'Three layers stacked on one map — India state boundaries over a clipped grid over NOAAGlobalTemp — with the Layer Manager showing their drawing order, visibility, symbology and statistics.',
    alt: 'NCExplorer map canvas showing a gridded global temperature field in green and yellow tones on a curved projection, with a clipped purple raster over India and state boundary lines on top. A Layer Manager window lists three checked layers: India_State_Boundary, india.clipped and NOAAGlobalTemp, with Up, Down, Add Layer, Remove Layer, Info, Zoom To and Symbology buttons.',
  },
  projections: {
    id: 'projections',
    src: projections,
    title: 'Eight map projections',
    caption:
      'The same temperature field in each of the eight projections: PlateCarree, Mercator, Robinson, Mollweide, Lambert Conformal, Albers Equal Area, and North and South Polar Stereographic.',
    alt: 'A grid of eight small maps of the same gridded temperature dataset, labelled PlateCarree, Mercator, Robinson, Mollweide, Lambert Conformal, Albers Equal Area, North Polar Stereographic and South Polar Stereographic.',
  },
};

export const GALLERY: Shot[] = [SHOTS.mainWindow, SHOTS.modelBuilder, SHOTS.layerStack, SHOTS.projections];
