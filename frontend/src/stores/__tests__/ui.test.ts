import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useUI } from '../ui'

describe('ui store', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('anyListSelecting 跟随 paperListSelecting', () => {
    const ui = useUI()
    expect(ui.anyListSelecting).toBe(false)
    ui.paperListSelecting = true
    expect(ui.anyListSelecting).toBe(true)
  })
})
