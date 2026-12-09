// The clipboard, where the browser allows it (https or localhost, and a user gesture).
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

// Images: PNG is the one image type every browser's clipboard takes, so the image
// (stored as PNG, JPEG or lossless WebP) is drawn to a canvas and written as PNG. The ClipboardItem gets a promise
// made in the click itself: Safari only allows clipboard writes started inside the user's gesture.

function pngOf(src: string): Promise<Blob> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.decoding = 'async'
    img.onload = () => {
      const canvas = document.createElement('canvas')
      canvas.width = img.naturalWidth
      canvas.height = img.naturalHeight
      const ctx = canvas.getContext('2d')
      if (!ctx) return reject(new Error("This browser can't copy images"))
      ctx.drawImage(img, 0, 0)
      // A canvas over the browser's size limit (Safari: ~16.7 MP) gives null: say so rather than copy nothing.
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error('This image is too big to copy here; download it instead'))), 'image/png')
    }
    img.onerror = () => reject(new Error("Couldn't load the image to copy"))
    img.src = src
  })
}

export function canCopyImages(): boolean {
  return typeof ClipboardItem !== 'undefined' && !!navigator.clipboard?.write
}

export async function copyImage(src: string): Promise<void> {
  await navigator.clipboard.write([new ClipboardItem({ 'image/png': pngOf(src) })])
}
