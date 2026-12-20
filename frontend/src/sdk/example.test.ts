// SPDX-License-Identifier: MIT
// The example app, Bookmarks (examples/bookmarks/web/, MIT), is built against this SDK, and its build (index.js,
// index.css) is committed, as a downloaded app ships it. These check that it still compiles against the SDK, and that
// the committed files are what its sources build to now (after a change there: `npm run build` in that folder).
import ts from 'typescript'
import { build, type Rollup } from 'vite'
import { expect, it } from 'vitest'

const WEB = decodeURIComponent(new URL('../../../examples/bookmarks/web/', import.meta.url).pathname)

it('the Bookmarks example compiles against the SDK', () => {
  const { config } = ts.readConfigFile(`${WEB}tsconfig.json`, ts.sys.readFile)
  const { options, fileNames } = ts.parseJsonConfigFileContent(config, ts.sys, WEB)
  const program = ts.createProgram(fileNames, options)
  const errors = ts.getPreEmitDiagnostics(program).map((d) => ts.flattenDiagnosticMessageText(d.messageText, '\n'))
  expect(errors).toEqual([])
}, 60_000)

it("the Bookmarks example's committed build is fresh", async () => {
  const out = (await build({ configFile: `${WEB}vite.config.ts`, logLevel: 'silent', build: { write: false } })) as Rollup.RollupOutput[]
  const built = Object.fromEntries(out.flatMap((o) => o.output).map((f) => [f.fileName, f.type === 'chunk' ? f.code : String(f.source)]))
  for (const name of ['index.js', 'index.css'])
    expect(built[name], `examples/bookmarks/web/${name} is stale: npm run build there`).toBe(ts.sys.readFile(`${WEB}${name}`))
}, 60_000)
