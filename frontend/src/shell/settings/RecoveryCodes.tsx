// Recovery codes, shown once: right after two-step sign-in is turned on, and after making new ones. Copy and Download
// (a .txt) help keep them; closing the dialog drops them from the page.
import { useRef, useState } from 'react'
import { Button, Dialog } from '../../components/ui'
import { Icon } from '../../components/Icon'
import { copyText } from '../../lib/clipboard'
import { useMe } from '../../lib/account'

export function RecoveryCodesDialog({ codes, onClose }: { codes: string[]; onClose: () => void }) {
  const me = useMe()
  const list = useRef<HTMLOListElement>(null)
  const [copied, setCopied] = useState<'' | 'ok' | 'manual'>('')
  const copy = async () => {
    const ok = await copyText(codes.join('\n'))
    if (!ok && list.current) window.getSelection()?.selectAllChildren(list.current) // clipboard blocked: Ctrl+C
    setCopied(ok ? 'ok' : 'manual')
    setTimeout(() => setCopied(''), 2000)
  }
  const download = () => {
    const who = `${me.data?.username ?? 'your account'} on ${window.location.host}`
    const text = `Nilaya recovery codes for ${who}\nEach one signs you in once in place of a code from your authenticator app.\n\n${codes.join('\n')}\n`
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url
    a.download = 'nilaya-recovery-codes.txt'
    a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <Dialog
      open
      onClose={onClose}
      title="Save your recovery codes"
      width="30rem"
      footer={
        <>
          <Button onClick={copy}>
            <Icon name={copied === 'ok' ? 'check' : 'copy'} size={14} />
            {copied === 'ok' ? 'Copied' : copied === 'manual' ? 'Press Ctrl+C' : 'Copy'}
          </Button>
          <Button onClick={download}>Download</Button>
          <span className="flex-1" />
          <Button variant="primary" onClick={onClose}>
            I've saved them
          </Button>
        </>
      }
    >
      <p className="text-sm text-muted">
        If you lose your phone, each code signs you in once in place of a code from the app. Keep them somewhere safe, such as a password
        manager or on paper. <strong className="font-medium text-fg">This is the only time they're shown.</strong>
      </p>
      <ol
        ref={list}
        aria-label="Recovery codes"
        className="m-0 grid list-none grid-cols-2 gap-x-6 gap-y-1.5 rounded-sm border border-border bg-surface-2 px-4 py-3 font-mono text-sm select-all max-sm:grid-cols-1"
      >
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ol>
    </Dialog>
  )
}
