/** Saves ``blob`` as a download named ``name``. The link is in the document, and its URL lives on
 * a moment after the click: Safari and some Firefox versions cancel the download otherwise. */
export function saveFile(blob: Blob, name: string): void {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = name
  link.hidden = true
  document.body.append(link)
  link.click()
  setTimeout(() => {
    URL.revokeObjectURL(link.href)
    link.remove()
  }, 1000)
}
