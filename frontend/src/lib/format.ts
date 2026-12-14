// Words and numbers shown to people, in one place so every app says them the same way.

/** "1 photo", "2,345 photos" (`many` for irregular plurals). */
export const plural = (n: number, word: string, many = `${word}s`) => `${n.toLocaleString()} ${n === 1 ? word : many}`

/** Size in KB -> "812 KB", "4.2 MB", "312 MB", "18.4 GB", "1.24 TB". */
/** precise: the classic Storage page's precision (GB with 2 decimals, MB with 1). */
export function fmtBytes(kb: number, precise = false): string {
  if (kb < 0) return '−' + fmtBytes(-kb, precise)
  if (kb >= 1024 ** 3) return `${(kb / 1024 ** 3).toFixed(2)} TB`
  if (kb >= 1024 * 1024) return `${(kb / 1024 / 1024).toFixed(precise ? 2 : 1)} GB`
  if (precise) return `${(kb / 1024).toFixed(1)} MB`
  if (kb >= 1024) return kb < 100 * 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${Math.round(kb / 1024)} MB`
  return `${kb} KB`
}

/** A file's size in bytes -> "512 bytes", "40 KB", "1.5 MB" (fmtBytes above 1 KB). */
export const fmtFileSize = (bytes: number) => (bytes < 1024 ? `${bytes} bytes` : fmtBytes(Math.round(bytes / 1024)))

/** Hours as people say them: "0 h", "45 min", "9.8 h", "12 h". */
export function fmtHours(h: number): string {
  if (h === 0) return '0 h'
  if (h < 1) return `${Math.round(h * 60)} min`
  return h >= 10 ? `${Math.round(h)} h` : `${Math.round(h * 10) / 10} h`
}

/** Video length in seconds -> "1:05". */
export function fmtDuration(sec: number | null): string {
  if (!sec || sec < 0) return ''
  const t = Math.round(sec)
  const h = Math.floor(t / 3600),
    m = Math.floor((t % 3600) / 60),
    s = t % 60
  const pad = (x: number) => String(x).padStart(2, '0')
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}` // 12:04:29, not 724:29
}

/** Total duration in seconds -> always h:mm:ss ("0:04:05", "123:04:05"), like the classic Storage page. */
export function fmtHms(sec: number): string {
  const t = Math.max(0, Math.round(sec || 0))
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${Math.floor(t / 3600)}:${pad(Math.floor((t % 3600) / 60))}:${pad(t % 60)}`
}

/** A place name as shown: "Golden Gate National Recreation Area" -> "Golden Gate NRA". Stored, linked and searched
 *  in full; only the text people read is shortened. */
export const placeText = (name: string) => name.replace(/\bNational Recreation Area\b/g, 'NRA')

/** A reminder offset in minutes: "At the start", "10 min before", "2 days before". */
export function minutesText(m: number): string {
  if (m === 0) return 'At the start'
  if (m % 10080 === 0) return `${m / 10080} week${m === 10080 ? '' : 's'} before`
  if (m % 1440 === 0) return `${m / 1440} day${m === 1440 ? '' : 's'} before`
  if (m % 60 === 0) return `${m / 60} hour${m === 60 ? '' : 's'} before`
  return `${m} min before`
}
