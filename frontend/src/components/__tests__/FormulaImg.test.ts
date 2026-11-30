import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import FormulaImg from '../FormulaImg.vue'

describe('FormulaImg', () => {
  it('shows pending text after preview image fails', async () => {
    const wrapper = mount(FormulaImg, {
      props: {
        blockId: 'b1',
        idx: 1,
        kind: 'ole',
        mediaStatus: 'partial',
      },
    })

    await wrapper.find('img').trigger('error')

    expect(wrapper.text()).toContain('公式生成中')
  })

  it('retries image rendering when media status changes', async () => {
    const wrapper = mount(FormulaImg, {
      props: {
        blockId: 'b1',
        idx: 1,
        kind: 'ole',
        mediaStatus: 'partial',
      },
    })
    await wrapper.find('img').trigger('error')
    expect(wrapper.text()).toContain('公式生成中')

    await wrapper.setProps({ mediaStatus: 'ready' })

    expect(wrapper.find('img').exists()).toBe(true)
    expect(wrapper.text()).not.toContain('公式生成中')
  })

  it('shows failed text when block media status is failed', () => {
    const wrapper = mount(FormulaImg, {
      props: {
        blockId: 'b1',
        idx: 1,
        kind: 'ole',
        mediaStatus: 'failed',
      },
    })

    expect(wrapper.text()).toContain('公式生成失败')
    expect(wrapper.find('img').exists()).toBe(false)
  })
})
