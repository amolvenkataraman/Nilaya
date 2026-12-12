// The code field of two-step sign-in (the sign-in page, and turning it on in Settings). An authenticator code gets
// the number keyboard on phones and one-time-code autofill, and keeps only its digits, so "123 456" pastes fine; a
// whole code calls onComplete, so nobody has to press the button. A recovery code (xxxxx-xxxxx) is plain text.
import type { ComponentPropsWithRef } from 'react'
import { cn } from '../lib/cn'
import { Input } from './ui'

/** The server's settings.TWO_FACTOR digits. */
export const CODE_DIGITS = 6

export function CodeInput({
  value,
  onChange,
  onComplete,
  recovery = false,
  className,
  ...rest
}: {
  value: string
  onChange: (code: string) => void
  onComplete?: (code: string) => void
  recovery?: boolean
} & Omit<ComponentPropsWithRef<'input'>, 'value' | 'onChange' | 'size' | 'width'>) {
  const common = { ...rest, value, autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false }
  if (recovery)
    return (
      <Input
        {...common}
        size="lg"
        className={cn('text-center font-mono tracking-[0.08em]', className)}
        autoComplete="off"
        maxLength={24}
        placeholder="xxxxx-xxxxx"
        onChange={(e) => onChange(e.target.value)}
      />
    )
  return (
    <Input
      {...common}
      size="lg"
      className={cn('text-center font-mono tracking-[0.35em]', className)}
      inputMode="numeric"
      pattern="[0-9]*"
      autoComplete="one-time-code"
      onChange={(e) => {
        const code = e.target.value.replace(/\D/g, '').slice(0, CODE_DIGITS)
        onChange(code)
        if (code.length === CODE_DIGITS && code !== value) onComplete?.(code)
      }}
    />
  )
}
