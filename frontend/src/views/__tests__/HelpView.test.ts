import { mount } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import { describe, expect, it } from 'vitest'
import HelpView from '../HelpView.vue'

function mountHelp() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div/>' } }],
  })
  return mount(HelpView, { global: { plugins: [router] } })
}

describe('HelpView', () => {
  it('渲染四个小节标题', () => {
    const text = mountHelp().text()
    for (const t of ['功能亮点', '访问与启动', '核心操作流程', '常见问题']) {
      expect(text).toContain(t)
    }
  })
})
