// @ts-check
import { defineConfig } from 'astro/config';
import sitemap from '@astrojs/sitemap';

// One source, two targets:
//   local (default)         -> served from  http://127.0.0.1:4321/
//   DEPLOY_TARGET=pages     -> served from  https://manishshivach.github.io/NCExplorer/
const isPages = process.env.DEPLOY_TARGET === 'pages';

// The preview release fixture holds fake, clearly labelled data for designing
// the "installer available" state. It must never reach a production build.
if (process.env.NCE_PREVIEW_RELEASES === '1' && process.argv.includes('build')) {
  throw new Error(
    'NCE_PREVIEW_RELEASES=1 is for `astro dev` only. Unset it before building: ' +
      'preview release data must never be published.'
  );
}

export default defineConfig({
  site: 'https://manishshivach.github.io',
  base: isPages ? '/NCExplorer' : '/',
  trailingSlash: 'always',
  compressHTML: true,
  devToolbar: { enabled: false },
  build: {
    format: 'directory',
    // External CSS files only, so the Content-Security-Policy needs no 'unsafe-inline'.
    inlineStylesheets: 'never',
  },
  // Content-Security-Policy, delivered as a <meta> tag (GitHub Pages cannot send
  // custom response headers). Astro adds script-src / style-src with hashes of
  // every script and style it emits, so no 'unsafe-inline' is needed.
  // Note: browsers ignore frame-ancestors in a meta tag, so it is not listed.
  // Not active under `astro dev`; test with `npm run build && npm run preview`.
  security: {
    csp: {
      directives: [
        "default-src 'self'",
        "img-src 'self' data:",
        "font-src 'self'",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'none'",
        'upgrade-insecure-requests',
      ],
    },
  },
  server: {
    host: '127.0.0.1',
    port: 4321,
  },
  integrations: [sitemap()],
});
