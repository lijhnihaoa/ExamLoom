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

  it('sanitizes malicious mathml before rendering v-html', () => {
    const dirty =
      '<math><mi onload="alert(1)">x</mi><mtext><img src=x onerror=alert(1)></mtext><script>alert(1)</script><mo>+</mo><mn>1</mn></math>'
    const wrapper = mount(FormulaImg, {
      props: {
        blockId: 'b1',
        idx: 1,
        mathml: dirty,
      },
    })

    const html = wrapper.html()
    expect(html).toContain('<math>')
    expect(html).toContain('<mi>x</mi>')
    expect(html).toContain('<mo>+</mo>')
    expect(html).toContain('<mn>1</mn>')
    expect(html.toLowerCase()).not.toContain('onload')
    expect(html.toLowerCase()).not.toContain('<img')
    expect(html.toLowerCase()).not.toContain('onerror')
    expect(html.toLowerCase()).not.toContain('<script')
    expect(html).not.toContain('alert(1)')
  })

  it('strips dangerous href/xlink:href/svg/iframe and keeps safe display attrs', () => {
    const dirty =
      '<math display="block" xmlns="http://www.w3.org/1998/Math/MathML" href="javascript:alert(1)"><mrow><mi mathvariant="italic" onclick="alert(1)">a</mi><svg><script>alert(2)</script></svg><iframe src="https://evil.example"></iframe></mrow><mtext>文字<a href="javascript:alert(3)">x</a></mtext></math>'
    const wrapper = mount(FormulaImg, {
      props: {
        blockId: 'b2',
        idx: 1,
        mathml: dirty,
      },
    })

    const html = wrapper.html().toLowerCase()
    expect(html).toContain('display="block"')
    expect(html).toContain('mathvariant="italic"')
    expect(html).not.toContain('javascript:')
    expect(html).not.toContain('onclick')
    expect(html).not.toContain('<svg')
    expect(html).not.toContain('<iframe')
    expect(html).not.toContain('<a ')
  })
})
