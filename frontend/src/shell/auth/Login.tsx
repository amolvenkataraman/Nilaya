// /login: sign in with a username and password (POST /auth/login, session cookie + CSRF), then a full
// page load of ?next= so the server-rendered session tag and the persisted caches start fresh. With two-step
// sign-in on, the server answers a right password with 403 code_required: the code step (CodeStep) follows, and the
// password, kept here, is sent again with the code.
import { type FormEvent, useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Button, Field, Input } from '../../components/ui'
import { ApiError, post, safeHref } from '../../lib/api'
import { signedIn } from '../../lib/session'
import type { Schemas } from '../../lib/types'
import { AuthAlert, AuthCard, AuthPending, authSubmit } from './AuthCard'
import { CodeStep } from './CodeStep'
import { PublicFrame, usePublicTitle } from '../../components/PublicFrame'

/** Only a path on this site (the server checks again). */
function safeNext(raw: string | null): string {
  const href = safeHref(raw)
  return href?.startsWith('/') ? href : '/'
}

const big = 'h-10! text-base!' // `!`: the field's own height and text size

export default function Login() {
  usePublicTitle('Sign in')
  const [params] = useSearchParams()
  const next = safeNext(params.get('next'))
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [codeStep, setCodeStep] = useState<{ trustDays: number } | null>(null) // the password was right
  const already = signedIn()

  useEffect(() => {
    if (already) window.location.replace(next)
  }, [already, next])

  /** Resolves false when the server said no (the message is in `error`); on success the page moves on. */
  async function send(second?: { code: string; remember: boolean }): Promise<boolean> {
    setError('')
    setPending(true)
    try {
      const res = await post<{ next: string }>('auth/login', { username: username.trim(), password, next, ...second })
      window.location.assign(safeNext(res.next))
      return true
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0
      const asked = err instanceof ApiError ? (err.data as Schemas['CodeRequired'] | null) : null
      if (asked?.code_required) {
        setCodeStep({ trustDays: asked.trust_days })
        if (second) setError(err instanceof Error ? err.message : '') // the first ask isn't an error
      } else {
        if (status === 400) setCodeStep(null) // the password changed meanwhile: ask for it again
        setError(status === 403 ? 'Your session expired. Reload the page and try again.' : (err as Error).message || "Couldn't sign in.")
      }
      setPending(false)
      return false
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!pending) send()
  }

  if (codeStep)
    return (
      <PublicFrame>
        <CodeStep
          username={username.trim()}
          trustDays={codeStep.trustDays}
          error={error}
          pending={pending}
          onSubmit={(code, remember) => send({ code, remember })}
          onBack={() => {
            setCodeStep(null)
            setPassword('')
            setError('')
          }}
        />
        <p className="mx-auto max-w-[24rem] text-center text-xs text-muted">
          Lost your phone and your recovery codes? Whoever runs this Nilaya server can turn two-step sign-in off for you.
        </p>
      </PublicFrame>
    )

  return (
    <PublicFrame>
      <AuthCard icon="home" title="Sign in" sub="to continue to Nilaya">
        <form className="grid gap-3.5" onSubmit={submit} noValidate>
          <Field label="Username">
            <Input
              className={big}
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              autoFocus
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              disabled={already}
            />
          </Field>
          <Field label="Password">
            <Input
              className={big}
              type="password"
              name="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              disabled={already}
            />
          </Field>
          {error && <AuthAlert>{error}</AuthAlert>}
          <Button variant="primary" type="submit" className={authSubmit} disabled={pending || already || !username.trim() || !password}>
            {pending || already ? <AuthPending>Signing in…</AuthPending> : 'Sign in'}
          </Button>
        </form>
        <p className="border-t border-border pt-3 text-center text-sm text-muted">
          No account? <Link to="/register">Request access</Link>
        </p>
      </AuthCard>
      <p className="mx-auto max-w-[24rem] text-center text-xs text-muted">
        Passwords are case-sensitive. On a shared computer, sign out when you're done.
      </p>
    </PublicFrame>
  )
}
