// Settings › Two-step sign-in (/me/2fa, users/two_factor.py): after the password, a code from an authenticator app when
// signing in on a new browser or phone. Turning it on shows a QR code (drawn by the server) and the key as text, and
// takes a code from the app and the password; the recovery codes are shown once (RecoveryCodes). Turning it off and
// making new recovery codes ask for the password again, so a browser left signed in can't do either.
import { type FormEvent, type ReactNode, useRef, useState } from 'react'
import { CODE_DIGITS, CodeInput } from '../../components/CodeInput'
import {
  Button,
  buttonClass,
  cardClass,
  Chip,
  Dialog,
  Field,
  Input,
  QueryView,
  SettingRow,
  SettingsSection,
  SkeletonRows,
} from '../../components/ui'
import { cn } from '../../lib/cn'
import { day } from './ApiKeys'
import { type TwoFactor, useTwoFactor, useTwoFactorChange, useTwoFactorSetup } from './api'
import { RecoveryCodesDialog } from './RecoveryCodes'
import { SecretBox } from './SecretBox'

type Open = 'enable' | 'disable' | 'recovery-codes' | { codes: string[] } | null

export function TwoStepSection() {
  const status = useTwoFactor()
  const [open, setOpen] = useState<Open>(null)
  const close = () => setOpen(null)
  const showCodes = (codes: string[]) => setOpen({ codes })
  return (
    <SettingsSection
      id="set-2fa"
      title="Two-step sign-in"
      description="After your password, ask for a code from an app on your phone when signing in on a new browser or phone. Someone who learns your password still can't get in."
    >
      <div className={cardClass}>
        <QueryView query={status} skeleton={<SkeletonRows rows={1} />}>
          {(s) => (s.enabled ? <OnRows s={s} open={setOpen} /> : <OffRow s={s} open={setOpen} />)}
        </QueryView>
      </div>
      {open === 'enable' && <EnableDialog onClose={close} onEnabled={showCodes} />}
      {(open === 'disable' || open === 'recovery-codes') && <PasswordDialog action={open} onClose={close} onCodes={showCodes} />}
      {open && typeof open === 'object' && <RecoveryCodesDialog codes={open.codes} onClose={close} />}
    </SettingsSection>
  )
}

function OffRow({ s, open }: { s: TwoFactor; open: (o: Open) => void }) {
  return (
    <SettingRow
      label="Authenticator app"
      hint={
        s.available
          ? 'Works with any authenticator app, such as Aegis, 2FAS or Google Authenticator.'
          : 'Not set up on this server yet. Whoever runs it needs to add its key file (totp_key.txt).'
      }
    >
      <Button variant="primary" disabled={!s.available} onClick={() => open('enable')}>
        Turn on
      </Button>
    </SettingRow>
  )
}

function OnRows({ s, open }: { s: TwoFactor; open: (o: Open) => void }) {
  const low = s.recovery_codes_left <= 3
  return (
    <>
      <SettingRow
        label={
          <span className="flex items-center gap-2">
            Authenticator app <Chip tone="success">On</Chip>
          </span>
        }
        hint={`On since ${s.enabled_on ? day(s.enabled_on) : '…'}. Browsers you tell to remember you skip the code for ${s.trust_days} days, until your password changes.`}
      >
        <Button onClick={() => open('disable')}>Turn off</Button>
      </SettingRow>
      <SettingRow
        label="Recovery codes"
        hint={
          <span className={cn(low && 'text-danger')}>
            {s.recovery_codes_left === 0
              ? 'None left. Make new ones so you can still sign in if you lose your phone.'
              : `${s.recovery_codes_left} left${low ? ': make new ones soon' : ''}. Each one signs you in once in place of a code, if you lose your phone.`}
          </span>
        }
      >
        <Button onClick={() => open('recovery-codes')}>Make new codes</Button>
      </SettingRow>
    </>
  )
}

function Step({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <li className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-2.5 gap-y-2">
      <span aria-hidden="true" className="grid size-6 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent">
        {n}
      </span>
      <h3 className="self-center text-sm font-medium">{title}</h3>
      <div className="col-start-2 grid gap-2">{children}</div>
    </li>
  )
}

function EnableDialog({ onClose, onEnabled }: { onClose: () => void; onEnabled: (codes: string[]) => void }) {
  const setup = useTwoFactorSetup()
  const enable = useTwoFactorChange('enable')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const passwordField = useRef<HTMLInputElement>(null)
  const ready = code.length === CODE_DIGITS && !!password && !enable.isPending
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (ready) enable.mutate({ code, password }, { onSuccess: onEnabled, onError: (err) => setError((err as Error).message) })
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title="Turn on two-step sign-in"
      width="34rem"
      footer={
        <>
          {error ? (
            <span className="flex-1 text-xs text-danger" role="alert">
              {error}
            </span>
          ) : (
            <span className="flex-1" />
          )}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" type="submit" form="tf-enable" disabled={!setup.data || !ready}>
            {enable.isPending ? 'Turning on…' : 'Turn on'}
          </Button>
        </>
      }
    >
      <QueryView query={setup} skeleton={<SkeletonRows rows={4} />}>
        {(data) => (
          <form id="tf-enable" onSubmit={submit} noValidate>
            {/* Lets password managers file the password under the right account. */}
            <input type="text" name="username" autoComplete="username" hidden readOnly />
            <ol className="m-0 grid list-none gap-5 p-0">
              <Step n={1} title="Add Nilaya to your authenticator app">
                <div className="flex items-start gap-4 max-sm:flex-col">
                  <img
                    src={data.qr}
                    alt="QR code to scan with your authenticator app"
                    className="size-40 flex-none rounded-sm border border-border"
                  />
                  <div className="grid min-w-0 gap-2 text-sm text-muted">
                    <p>Scan this QR code with the app.</p>
                    <a className={buttonClass({ size: 'sm', className: 'justify-self-start' })} href={data.uri}>
                      Open in an app on this device
                    </a>
                    <p>Can't scan it? Choose to enter a setup key in the app, pick "time-based" if it asks, and type:</p>
                    <SecretBox value={data.key} label="Setup key" />
                  </div>
                </div>
              </Step>
              <Step n={2} title={`Enter the ${CODE_DIGITS}-digit code the app shows`}>
                <CodeInput
                  className="max-w-48"
                  aria-label="Code from your authenticator app"
                  value={code}
                  onChange={(v) => {
                    setCode(v)
                    setError('')
                  }}
                  onComplete={() => passwordField.current?.focus()}
                />
              </Step>
              <Step n={3} title="Confirm with your password">
                <Input
                  ref={passwordField}
                  className="max-w-64"
                  type="password"
                  aria-label="Your password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => {
                    setPassword(e.target.value)
                    setError('')
                  }}
                />
              </Step>
            </ol>
          </form>
        )}
      </QueryView>
    </Dialog>
  )
}

function PasswordDialog({
  action,
  onClose,
  onCodes,
}: {
  action: 'disable' | 'recovery-codes'
  onClose: () => void
  onCodes: (codes: string[]) => void
}) {
  const change = useTwoFactorChange(action)
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const off = action === 'disable'
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setError('')
    if (password && !change.isPending)
      change.mutate(
        { password },
        { onSuccess: (codes) => (off ? onClose() : onCodes(codes)), onError: (err) => setError((err as Error).message) },
      )
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title={off ? 'Turn off two-step sign-in?' : 'Make new recovery codes?'}
      width="28rem"
      footer={
        <>
          {error ? (
            <span className="flex-1 text-xs text-danger" role="alert">
              {error}
            </span>
          ) : (
            <span className="flex-1" />
          )}
          <Button onClick={onClose}>Cancel</Button>
          <Button variant={off ? 'solid-danger' : 'primary'} type="submit" form="tf-password" disabled={!password || change.isPending}>
            {off ? 'Turn off' : 'Make new codes'}
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted">
        {off
          ? 'Signing in will need only your password, and browsers you told to remember you are forgotten. You can turn it on again at any time.'
          : 'Your current recovery codes stop working, and you get new ones to save.'}
      </p>
      <form id="tf-password" onSubmit={submit} noValidate>
        <input type="text" name="username" autoComplete="username" hidden readOnly />
        <Field label="Your password">
          <Input
            type="password"
            autoFocus
            autoComplete="current-password"
            value={password}
            onChange={(e) => {
              setPassword(e.target.value)
              setError('')
            }}
          />
        </Field>
      </form>
    </Dialog>
  )
}
