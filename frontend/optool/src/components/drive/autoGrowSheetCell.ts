import type { Directive } from 'vue'

const MAX_CELL_HEIGHT = 400

export function resizeSheetCell(element: HTMLTextAreaElement, enabled: boolean) {
  if (!enabled) return
  element.style.height = 'auto'
  element.style.height = `${Math.min(element.scrollHeight, MAX_CELL_HEIGHT)}px`
  element.style.overflowY = element.scrollHeight > MAX_CELL_HEIGHT ? 'auto' : 'hidden'
}

export const vAutoGrowSheetCell: Directive<HTMLTextAreaElement, boolean> = {
  mounted(element, binding) { resizeSheetCell(element, binding.value) },
  updated(element, binding) {
    if (binding.value) resizeSheetCell(element, true)
    else if (binding.oldValue) {
      element.style.height = ''
      element.style.overflowY = ''
    }
  },
}
