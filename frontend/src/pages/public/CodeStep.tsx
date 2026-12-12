// Sign-in's second step, for accounts with two-step sign-in on: a code from the authenticator app (or a recovery
// code) and "Don't ask again on this browser". The sign-in page keeps the password and sends it again with the code.
import { type FormEvent, useRef, useState } from 'react'
import { CODE_DIGITS, CodeInput } from '../../components/CodeInput'
import { Button, Field } from '../../components/ui'
import { AuthAlert, AuthCard, AuthPending, authSubmit } from './AuthCard'

export function CodeStep({
  username,
  trustDays,
  error,
  pending,
  onSubmit,
  onBack,
}: {
  username: string
  trustDays: number
  error: string
  pending: boolean
  /** Resolves false when the code was refused: the field is emptied for the next try. */
  onSubmit: (code: string, remember: boolean) => Promise<boolean>
  onBack: () => void
}) {
  const [recovery, setRecovery] = useState(false)
  const [code, setCode] = useState('')
  const [remember, setRemember] = useState(true)
  const input = useRef<HTMLInputElement>(null)
  const ready = recovery ? code.trim().length >= 10 : code.length === CODE_DIGITS
  const send = async (value: string) => {
    if (pending) return
    if (!(await onSubmit(value, remember))) {
      setCode('')
      input.current?.focus()
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (ready) send(code)
  }
  return (
    <AuthCard icon="lock" title="Two-step sign-in" sub={`Signing in as ${username}`}>
      <form className="grid gap-3.5" onSubmit={submit} noValidate>
        <Field
          label={recovery ? 'Recovery code' : 'Code from your authenticator app'}
          hint={
            recovery
              ? 'One of the codes you saved when you turned on two-step sign-in. Each one works once.'
              : `Open your authenticator app and enter the ${CODE_DIGITS}-digit code it shows for Nilaya.`
          }
        >
          <CodeInput
            key={recovery ? 'recovery' : 'app'}
            ref={input}
            name="code"
            recovery={recovery}
            autoFocus
            value={code}
            onChange={setCode}
            onComplete={send}
            readOnly={pending}
            aria-invalid={!!error || undefined}
          />
        </Field>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
          Don't ask again on this browser for {trustDays} days
        </label>
        {error && <AuthAlert>{error}</AuthAlert>}
        <Button variant="primary" type="submit" className={authSubmit} disabled={pending || !ready}>
          {pending ? <AuthPending>Checking…</AuthPending> : 'Sign in'}
        </Button>
      </form>
      <div className="grid justify-items-center gap-1 border-t border-border pt-3 text-sm">
        <Button
          variant="ghost"
          tone="accent"
          size="sm"
          onClick={() => {
            setRecovery(!recovery)
            setCode('')
          }}
        >
          {recovery ? 'Use your authenticator app instead' : 'Use a recovery code instead'}
        </Button>
        <Button variant="ghost" size="sm" onClick={onBack}>
          Sign in as someone else
        </Button>
      </div>
    </AuthCard>
  )
}
