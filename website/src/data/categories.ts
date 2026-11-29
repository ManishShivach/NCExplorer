// The seventeen operator categories exactly as the app groups them
// (core/categories.py, resources/icons.py). Counts are the number of CDO 2.6.3
// operators per category in docs/sweep_1.0.0.json (943 in total).
// Icons are the app's own toolbar glyphs, copied from
// ncexplorer_toolkit/resources/icons/.
import information from '../assets/categories/information.svg?raw';
import fileOperations from '../assets/categories/file_operations.svg?raw';
import selection from '../assets/categories/selection.svg?raw';
import conditionalSelection from '../assets/categories/conditional_selection.svg?raw';
import comparison from '../assets/categories/comparison.svg?raw';
import modification from '../assets/categories/modification.svg?raw';
import arithmetic from '../assets/categories/arithmetic.svg?raw';
import statisticalValues from '../assets/categories/statistical_values.svg?raw';
import correlation from '../assets/categories/correlation.svg?raw';
import eof from '../assets/categories/eof.svg?raw';
import regression from '../assets/categories/regression.svg?raw';
import interpolation from '../assets/categories/interpolation.svg?raw';
import transformation from '../assets/categories/transformation.svg?raw';
import importExport from '../assets/categories/import_export.svg?raw';
import graphics from '../assets/categories/graphics.svg?raw';
import miscellaneous from '../assets/categories/miscellaneous.svg?raw';
import ecaIndices from '../assets/categories/eca_indices.svg?raw';

export interface Category { name: string; count: number; icon: string }

export const CATEGORIES: Category[] = [
  { name: 'Information', count: 82, icon: information },
  { name: 'File operations', count: 37, icon: fileOperations },
  { name: 'Selection', count: 44, icon: selection },
  { name: 'Conditional selection', count: 6, icon: conditionalSelection },
  { name: 'Comparison', count: 24, icon: comparison },
  { name: 'Modification', count: 72, icon: modification },
  { name: 'Arithmetic', count: 78, icon: arithmetic },
  { name: 'Statistical values', count: 289, icon: statisticalValues },
  { name: 'Correlation', count: 4, icon: correlation },
  { name: 'EOFs', count: 8, icon: eof },
  { name: 'Regression', count: 5, icon: regression },
  { name: 'Interpolation', count: 58, icon: interpolation },
  { name: 'Transformation', count: 18, icon: transformation },
  { name: 'Import/Export', count: 29, icon: importExport },
  { name: 'Graphics', count: 6, icon: graphics },
  { name: 'Miscellaneous', count: 121, icon: miscellaneous },
  { name: 'ECA indices', count: 62, icon: ecaIndices },
];
