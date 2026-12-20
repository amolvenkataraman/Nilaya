# Bookmarks: the web half

Bookmarks is the example of an app that isn't part of Nilaya: you install it on a server, it adds a page and a few
pieces to the web app, and you can remove it again. This folder is its web half, and this page is the first chapter
of the app guide: how it's built, and how to build, install and remove it. The server half (manifest, models, API)
is one folder up; [docs/APPS.md](../../../docs/APPS.md) has the whole picture (› The web side of an app, › Installing
an app). Like the rest of Bookmarks, it's MIT-licensed ([LICENSE](../LICENSE)).

## What it adds

`src/index.ts` is the app's definition, `defineApp({ ... })` from `@nilaya/sdk`, the same shape a built-in app's
`app.ts` has. Once installed, Nilaya's shell loads it when you sign in and it brings:

| Piece | Where | File |
|---|---|---|
| Menu entry "Bookmarks" | the launcher and sidebar, g k | `../app.toml` `[web] nav` (not repeated in the code) |
| The page, `/bookmarks` | toolbar "Add", a sidebar of tags with counts (`?tag=` filters), the list (title, site, tags, date, note), delete | `BookmarksPage.tsx`, `AddDialog.tsx` |
| Home card | the five newest, with the count and a link to the page | `HomeCard.tsx` |
| Palette action | "New bookmark" opens the page's Add dialog (`/bookmarks?add=1`) | `index.ts` |
| Palette search | your bookmarks whose title, address or tags match what you type; choosing one opens the link | `paletteSearch.ts` |
| Settings section | "Open links in a new tab", on by default | `Settings.tsx` |

That setting is **kept per device**, in the browser's localStorage (`bookmarks.newTab`, through the SDK's `usePref`),
like the shell's own display preferences: a phone and a laptop can differ, and nothing about it is stored on the
server. It applies to the page, the Home card and the palette search.

`src/api.ts` has the queries and mutations (`/api/v3/bookmarks/`, React Query keys starting with `bookmarks`), and
`src/bookmarks.css` the little styling the SDK's components don't give.

## The rules it follows

- **It imports only `@nilaya/sdk` (and `/ui`), React, React Router and React Query.** Those it doesn't bundle: the
  page offers them, the same copies the built-in apps use (the import map; docs/APPS.md › Shared modules lists the
  names and what each offers). Anything else it would bundle into its own file.
- **It styles itself with the SDK's components and class helpers** (`AppPage`, `PageHead`, `QueryView`, `ItemRow`,
  `Dialog`, `DashCard`, `pageClass`, `cardClass`, `chipClass`, `SIDE_EMPTY`, …) and, for the rest, its own
  stylesheet: classes prefixed `bookmarks-`, colours only from the theme's `--app-*` variables, so light and dark
  follow Nilaya's. It doesn't use Tailwind classes of its own: Nilaya's stylesheet only has the ones Nilaya uses.
- **Its pages are signed-in pages under its manifest's `routes`** (`/bookmarks`), the only paths the server
  serves it at. Installed apps have no public pages.
- Links from data go through the SDK's `safeHref` (http(s) and same-site paths only), and open in a new tab with
  `rel="noopener noreferrer"`.

## Building it

It's its own small package: `package.json` (no dependencies of its own), `tsconfig.json`, `vite.config.ts` (Vite's
library mode: one ES module, `index.js`, and one stylesheet, `index.css`, with the shared names left as imports). In
a Nilaya checkout it borrows the toolchain of `frontend/` (run `npm ci` there once):

```sh
cd examples/bookmarks/web
npm run check     # TypeScript, against the SDK in ../../../frontend/src/sdk
npm run build     # writes index.js and index.css here
```

The built files are committed, so installing it needs no Node. `frontend/src/sdk/example.test.ts` (part of
`npm test` in `frontend/`) typechecks this package and builds it in memory: it fails when `index.js` or `index.css`
no longer match the sources, or when an SDK change breaks the example. Rebuild and commit both files after a change.

**Outside a Nilaya checkout** (your own app, in its own repository), the same layout works with your own tools:

- `devDependencies`: `vite`, `typescript`, `@types/react`, `@types/react-dom`, and `react-router` and
  `@tanstack/react-query` for their types, at the versions of the Nilaya release you target (its
  `frontend/package.json`). They're only for building: the page supplies the code at run time.
- The SDK's types come from that Nilaya release's source, `frontend/src/sdk/`: point `paths` in `tsconfig.json` at a
  checkout of the same version (as this one does at `../../../frontend/src/sdk`), until the SDK's types are
  published as a package.
- Keep `external` in `vite.config.ts` as here (React, React DOM, `react/jsx-runtime`, React Router, React Query,
  `@nilaya/sdk*`), and `inlineDynamicImports`, so the build is one file.
- What you install is the app's folder: keep `node_modules` out of it (the installer refuses a zip over 200 MiB, and
  everything in `web/` is served to anyone at `/static/apps/<id>/`, so put nothing private there).

## Installing it

On the server, as an admin (from the repository root; `NILAYA_CONFIG` names the server's nilaya.toml):

```sh
cd server
python manage.py app install ../examples/bookmarks     # copies it to <data>/apps/bookmarks/, runs its migrations
python manage.py collectstatic --noinput               # a production server: copies web/ to <static>/apps/bookmarks/
```

then restart Nilaya (Daphne, the Celery worker and beat). Sign in: Bookmarks is in the menu, on Home, in the palette
(Ctrl K, "New bookmark") and in Settings. The Django dev server serves `web/` straight from the app's folder, with no
collectstatic. The Vite dev server (`npm run dev`) doesn't load installed apps: use a production build
(`npm run build` in `frontend/`) served by Django to try one.

If its module doesn't load, the shell leaves Bookmarks out of that page and says why in the browser's console
(`Nilaya: the app "bookmarks" didn't load …`); everything else keeps working.

## Removing it

```sh
python manage.py app remove bookmarks            # its folder and web files go; its table stays (install again to get it back)
python manage.py app remove bookmarks --purge    # its table goes too: the bookmarks are gone
```

then restart Nilaya. Its menu entry, page, card, palette entries and settings section are gone, and its
`bookmarks.newTab` preference is simply never read again.
