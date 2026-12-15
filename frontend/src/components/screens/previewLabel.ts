/** Shrink the Screen ID label until it fits inside its preview rectangle.

The label starts at its CSS size. If it is wider or taller than the box (minus a
small inset), it scales down evenly, never below MIN_LABEL_SCALE, so a long id or
a very wide or tall screen never spills past the rectangle. Text is measured
unscaled, so repeated calls give the same result.
*/

export const MIN_LABEL_SCALE = 0.2
const INSET_PX = 3

export function labelScale(
  box: { width: number; height: number },
  label: { width: number; height: number },
): number {
  const availWidth = box.width - INSET_PX * 2
  const availHeight = box.height - INSET_PX * 2
  if (availWidth <= 0 || availHeight <= 0 || label.width <= 0 || label.height <= 0) {
    return 1
  }
  const scale = Math.min(1, availWidth / label.width, availHeight / label.height)
  return Math.max(MIN_LABEL_SCALE, Math.floor(scale * 100) / 100)
}

export function fitPreviewLabel(label: HTMLElement): void {
  const box = label.parentElement
  if (!box) {
    return
  }
  label.style.transform = 'translate(-50%, -50%)'
  const scale = labelScale(
    { width: box.clientWidth, height: box.clientHeight },
    { width: label.offsetWidth, height: label.offsetHeight },
  )
  label.style.transform = 'translate(-50%, -50%) scale(' + scale + ')'
  label.dataset.scale = String(scale)
}
