// Base-aware internal URLs. The site runs at "/" locally and at
// "/NCExplorer/" on GitHub Pages, so internal links must never be hardcoded
// as root-relative paths.
const BASE = import.meta.env.BASE_URL;

export function url(path = '/'): string {
  const base = BASE.endsWith('/') ? BASE : `${BASE}/`;
  const clean = path.replace(/^\/+/, '');
  return `${base}${clean}`;
}

/** True when `pathname` is the page for `path` (used for aria-current). */
export function isCurrent(pathname: string, path: string): boolean {
  const target = url(path);
  if (path === '/') return pathname === target;
  return pathname.startsWith(target);
}
