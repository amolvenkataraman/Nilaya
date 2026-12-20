// Where code may import from (frontend/AGENTS.md › Where things live). An app imports only its own folder, the SDK
// ('@nilaya/sdk', '/ui', '/charts', '/map') and npm packages: another app's pieces come through useExport, so an app
// that's off is simply absent. The platform (lib/, components/, sdk/) never imports an app or the shell, except the
// SDK's AppPage (sdk/ui.ts → shell/AppPage.tsx); the shell reaches the apps only through their definitions
// (apps/builtin.ts).
import { describe, expect, it } from 'vitest'

/** Every source file's text, by its path under src/ ('apps/tasks/queries.ts'). */
const SOURCES = Object.fromEntries(
  Object.entries(import.meta.glob<string>(['./**/*.ts', './**/*.tsx'], { query: '?raw', import: 'default', eager: true })).map(
    ([path, text]) => [path.slice(2), text],
  ),
)
const IMPORT = /(?:^|\n)\s*(?:import|export)\s[^'"]*?from\s+['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)/g

/** `spec` relative to `file`, as a path under src/ without its extension. */
function resolve(file: string, spec: string): string {
  const out = file.split('/').slice(0, -1)
  for (const seg of spec.split('/')) {
    if (seg === '..') out.pop()
    else if (seg !== '.') out.push(seg)
  }
  return out.join('/')
}
/** Each import of a file: its specifier, and for a relative one the path it names ('apps/tasks/queries'). */
function imports(file: string): { spec: string; to: string | null }[] {
  return [...SOURCES[file].matchAll(IMPORT)].map((m) => {
    const spec = m[1] ?? m[2]
    return { spec, to: spec.startsWith('.') ? resolve(file, spec) : null }
  })
}
const under = (dir: string) => Object.keys(SOURCES).filter((f) => f.startsWith(`${dir}/`))
const part = (path: string, i: number) => path.split('/')[i]

describe('imports', () => {
  it('finds the sources', () => {
    expect(under('apps').length).toBeGreaterThan(100)
    expect(imports('apps/builtin.ts').map((i) => i.to)).toContain('apps/tasks/app')
  })

  it('apps import only their own folder, the SDK and npm packages', () => {
    const bad: string[] = []
    for (const f of under('apps')) {
      if (f === 'apps/builtin.ts') continue
      for (const { spec, to } of imports(f))
        if (to === null ? spec.startsWith('/') : part(to, 0) !== 'apps' || part(to, 1) !== part(f, 1)) bad.push(`${f} → ${spec}`)
    }
    expect(bad).toEqual([])
  })

  it('the platform never imports an app or the shell', () => {
    const bad: string[] = []
    for (const f of [...under('lib'), ...under('components'), ...under('sdk')])
      for (const { spec, to } of imports(f)) {
        if (to === null) continue
        const sdkPage = f === 'sdk/ui.ts' && to === 'shell/AppPage'
        if (part(to, 0) === 'apps' || (part(to, 0) === 'shell' && !sdkPage)) bad.push(`${f} → ${spec}`)
      }
    expect(bad).toEqual([])
  })

  it('the shell reaches apps only through their definitions', () => {
    const bad: string[] = []
    for (const f of under('shell'))
      for (const { spec, to } of imports(f)) if (to !== null && part(to, 0) === 'apps' && to !== 'apps/builtin') bad.push(`${f} → ${spec}`)
    expect(bad).toEqual([])
  })
})
