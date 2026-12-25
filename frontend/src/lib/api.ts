// Tiny typed client for the V2 JSON API (/api/v3/). Session-cookie auth; unsafe methods send
// the CSRF token from the `csrftoken` cookie. A 401 sends the browser to the login page.

import { signedOut } from './owner'

export const API_BASE = '/api/v3'

export class ApiError extends Error {
  status: number
  /** The error's JSON body, for answers that carry more than a message (sign-in's `code_required`). */
  data: unknown
  constructor(status: number, message: string, data: unknown = null) {
    super(message)
    this.status = status
    this.data = data
  }
}

type Query = Record<string, string | number | boolean | null | undefined | readonly (string | number)[]>

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  query?: Query
  /** JSON-encoded, except FormData, which goes as multipart (file uploads), and a Blob or File, sent as the raw body
   *  (one file per request: Photos uploads). */
  body?: unknown
  signal?: AbortSignal
  /** Let the request finish after the page unloads (deletes sent on pagehide). */
  keepalive?: boolean
  /** 'text' returns the body as a string (Markdown guides); default parses JSON. */
  as?: 'json' | 'text'
}

const SAFE = new Set(['GET', 'HEAD', 'OPTIONS'])

export function readCookie(name: string, cookie: string = typeof document === 'undefined' ? '' : document.cookie): string {
  for (const part of cookie.split(';')) {
    const i = part.indexOf('=')
    if (i < 0) continue
    if (part.slice(0, i).trim() === name) return decodeURIComponent(part.slice(i + 1).trim())
  }
  return ''
}

/** Build "/api/v3/<path>?a=1" skipping empty values. `path` must not start with a scheme. */
export function apiUrl(path: string, query?: Query): string {
  if (/^[a-z][a-z0-9+.-]*:|^\/\//i.test(path)) throw new Error('apiUrl expects a relative API path')
  const url = API_BASE + (path.startsWith('/') ? path : '/' + path)
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v === undefined || v === null || v === '') continue
    if (Array.isArray(v))
      for (const x of v) params.append(k, String(x)) // ?k=a&k=b
    else params.set(k, String(v))
  }
  const qs = params.toString()
  return qs ? `${url}?${qs}` : url
}

export function loginUrl(loc: { pathname: string; search: string } = window.location): string {
  return '/login?next=' + encodeURIComponent(loc.pathname + loc.search)
}

/** Ninja errors look like {"detail": "..."} or {"detail": [{"msg": ...}]} (validation). */
export function errorMessage(status: number, data: unknown): string {
  const d = (data as { detail?: unknown } | null)?.detail
  if (typeof d === 'string' && d) return d
  if (Array.isArray(d) && d.length) {
    return d
      .map((e: { msg?: string; loc?: unknown[] }) => {
        const field = Array.isArray(e.loc) ? String(e.loc[e.loc.length - 1] ?? '') : ''
        return field && field !== 'body' ? `${field}: ${e.msg ?? 'invalid'}` : (e.msg ?? 'Invalid input')
      })
      .join('; ')
  }
  if (status === 403) return "You don't have permission to do that."
  if (status === 404) return 'Not found.'
  if (status >= 500) return 'The server had a problem. Try again in a moment.'
  return `Request failed (${status}).`
}

let redirecting = false

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? 'GET'
  const headers: Record<string, string> = { Accept: opts.as === 'text' ? 'text/plain, text/markdown, */*' : 'application/json' }
  if (!SAFE.has(method)) headers['X-CSRFToken'] = readCookie('csrftoken')
  let body: string | FormData | Blob | undefined
  if (opts.body instanceof FormData) {
    body = opts.body // the browser sets the multipart Content-Type with its boundary
  } else if (opts.body instanceof Blob) {
    headers['Content-Type'] = 'application/octet-stream'
    body = opts.body
  } else if (opts.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(opts.body)
  }
  let res: Response
  try {
    res = await fetch(apiUrl(path, opts.query), {
      method,
      headers,
      body,
      credentials: 'same-origin',
      signal: opts.signal,
      keepalive: opts.keepalive,
    })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new ApiError(0, "Couldn't reach the server. Check your connection.")
  }
  if (res.status === 401) {
    signedOut() // never keep a signed-out user's data around (a shared browser's next user)
    if (!redirecting) {
      redirecting = true
      window.location.assign(loginUrl())
    }
    throw new ApiError(401, 'Signed out')
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  if (opts.as === 'text') {
    if (!res.ok) throw new ApiError(res.status, errorMessage(res.status, null))
    return text as T
  }
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }
  if (!res.ok) throw new ApiError(res.status, errorMessage(res.status, data), data)
  return data as T
}

export const get = <T>(path: string, query?: Query, signal?: AbortSignal) => api<T>(path, { query, signal })
export const post = <T>(path: string, body?: unknown, query?: Query) => api<T>(path, { method: 'POST', body, query })
export const patch = <T>(path: string, body: unknown, query?: Query) => api<T>(path, { method: 'PATCH', body, query })
export const del = (path: string, query?: Query) => api<void>(path, { method: 'DELETE', query })
/** Multipart POST: imports, pictures. */
export const upload = <T>(path: string, form: FormData, query?: Query) => api<T>(path, { method: 'POST', body: form, query })
export const getText = (path: string, query?: Query, signal?: AbortSignal) => api<string>(path, { query, signal, as: 'text' })

/** Only same-site paths ("/x", not "//x") and http(s) URLs may become links. Everything else is text.
 *  Control characters never pass: browsers drop tabs and newlines, so "/\t/x" would open "//x". */
export function safeHref(url: string | null | undefined): string | null {
  if (!url) return null
  const u = url.trim()
  // biome-ignore lint/suspicious/noControlCharactersInRegex: matching them is the point
  if (/[\u0000-\u001f\u007f]/.test(u)) return null
  if (/^\/(?![/\\])/.test(u)) return u
  if (/^https?:\/\/[^\s]+$/i.test(u)) return u
  return null
}

/** The in-app route for a link on this site ("/tasks?task=x"), or null when it must be a full page load:
 *  other sites, server paths (API, admin, files, feeds) and old URLs the server redirects (it owns that
 *  mapping, nilaya/spa.py). Old notifications keep their stored URLs, so those must keep working. */
export function appRoute(url: string): string | null {
  const href = safeHref(url)
  if (!href?.startsWith('/')) return null
  const [path, search = ''] = href.split('?')
  if (/^\/(?:api|admin|static|media|private|photo_cdn|feeds|\.well-known|dav)(?:\/|$)/.test(path)) return null
  if (
    /^\/(?:app(?:\/|$)|accounts\/|apps\/$|map\/$|analytics\/$|settings\/api-keys\/$|photos\/(?:map_new|search|day|view-photo|superlatives\/.+|geoguessr_ent)\/)/.test(
      path,
    )
  )
    return null
  if ((path === '/photos/' && /(?:^|&)album=/.test(search)) || (path === '/contacts/' && /(?:^|&)id=/.test(search))) return null
  return href
}
