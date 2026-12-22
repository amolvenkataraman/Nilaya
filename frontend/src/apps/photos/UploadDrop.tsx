// Drag photos from the computer onto Photos to upload them (upload.ts): while files are dragged over the page it
// says where they'll go, and dropping sends them. Only drags that carry files count, so dragging tiles, text or
// links inside the page doesn't show it.
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router'
import { Icon } from '@nilaya/sdk/ui'
import { uploadFiles } from './upload'

const carriesFiles = (e: DragEvent) => e.dataTransfer?.types.includes('Files') ?? false

export function UploadDrop() {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [over, setOver] = useState(false)
  useEffect(() => {
    let depth = 0 // dragenter/dragleave fire for every element crossed
    const enter = (e: DragEvent) => {
      if (!carriesFiles(e)) return
      e.preventDefault()
      depth += 1
      setOver(true)
    }
    const overPage = (e: DragEvent) => {
      if (carriesFiles(e)) e.preventDefault() // lets the drop happen here instead of the browser opening the file
    }
    const leave = (e: DragEvent) => {
      if (!carriesFiles(e)) return
      depth = Math.max(0, depth - 1)
      if (!depth) setOver(false)
    }
    const drop = (e: DragEvent) => {
      if (!carriesFiles(e)) return
      e.preventDefault()
      depth = 0
      setOver(false)
      void uploadFiles(qc, Array.from(e.dataTransfer?.files ?? []), () => navigate('/photos/libraries'))
    }
    window.addEventListener('dragenter', enter)
    window.addEventListener('dragover', overPage)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('dragenter', enter)
      window.removeEventListener('dragover', overPage)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [qc, navigate])
  if (!over) return null
  return (
    <div className="pointer-events-none fixed inset-3 z-80 grid place-items-center rounded-md border-2 border-dashed border-accent bg-[color-mix(in_srgb,var(--app-bg)_80%,transparent)]">
      <div className="grid justify-items-center gap-2 text-center text-base text-fg">
        <Icon name="upload" size={28} />
        <strong className="font-semibold">Drop to upload</strong>
        <span className="text-sm text-muted">Photos, videos and RAW files up to 1 GB each, into this device's upload library</span>
      </div>
    </div>
  )
}
