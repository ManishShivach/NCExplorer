// Serves the macOS PROJ repair script as a static file at
// /downloads/fix_ncexplorer_proj.sh. The route only exists when the script
// was found at build time (see src/lib/repair-script.ts). The ".sh" is part of
// the route file name, not of the parameter, so Astro treats this as a file
// and the site's trailingSlash: 'always' rule does not apply to it.
import type { APIRoute, GetStaticPaths } from 'astro';
import { repairScript, REPAIR_SCRIPT_NAME } from '../../lib/repair-script';

export const getStaticPaths = (() =>
  repairScript.available ? [{ params: { name: REPAIR_SCRIPT_NAME.replace(/\.sh$/, '') } }] : []) satisfies GetStaticPaths;

export const GET: APIRoute = () => {
  if (!repairScript.available) return new Response(null, { status: 404 });
  return new Response(repairScript.content, {
    headers: {
      'Content-Type': 'text/x-shellscript; charset=utf-8',
      'Content-Disposition': `attachment; filename="${REPAIR_SCRIPT_NAME}"`,
    },
  });
};
