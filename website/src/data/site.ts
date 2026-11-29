// Central facts about NCExplorer used across the site.
// Every number here is traceable to the repository (see comments).

export const SITE = {
  name: 'NCExplorer',
  tagline: 'Climate data analysis, without the command line.',
  description:
    'NCExplorer is a free, open-source desktop app for climate data analysis. Run any CDO operator from a searchable interface or a visual model builder, and see the result on an interactive map.',
  author: 'Manish Shivach',
  license: 'MIT',
  repoUrl: 'https://github.com/ManishShivach/NCExplorer',
  releasesUrl: 'https://github.com/ManishShivach/NCExplorer/releases',
  issuesUrl: 'https://github.com/ManishShivach/NCExplorer/issues',
  readmeUrl: 'https://github.com/ManishShivach/NCExplorer#readme',
  licenseUrl: 'https://github.com/ManishShivach/NCExplorer/blob/main/LICENSE',
  securityPolicyUrl: 'https://github.com/ManishShivach/NCExplorer/security/policy',
  securityTabUrl: 'https://github.com/ManishShivach/NCExplorer/security',
  reportVulnerabilityUrl: 'https://github.com/ManishShivach/NCExplorer/security/advisories/new',
  cdoUrl: 'https://code.mpimet.mpg.de/projects/cdo',
};

/** Anchor into the repository README on GitHub. */
export const readme = (anchor: string) => `${SITE.repoUrl}#${anchor}`;

// Verified figures.
export const FACTS = {
  // docs/sweep_1.0.0.json: 943 operators from `cdo --operators`, CDO 2.6.3
  operators: 943,
  cdoVersion: '2.6.3',
  // README "Eight projections"; geocanvas/projections.py
  projections: 8,
  // README "Fourteen file formats"; geocanvas/formats.py
  formats: 14,
  // core/categories.py, resources/icons.py
  categories: 17,
  // docs/sweep_1.0.0.json totals, run 2026-08-17/18 against the bundled CDO
  sweep: { passed: 856, failed: 0, skipped: 87, date: 'August 2026' },
};
