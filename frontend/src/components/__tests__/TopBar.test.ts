import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { createRouter, createMemoryHistory } from 'vue-router'
import { beforeEach, describe, expect, it } from 'vitest'
import TopBar from '../TopBar.vue'

function mountTopBar() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: { template: '<div/>' } },
      { path: '/archive', component: { template: '<div/>' } },
      { path: '/help', component: { template: '<div/>' } },
    ],
  })
  router.push('/')
  // ProjectSwitcher 挂载会拉后端列表,本测试只关心顶栏导航,故 stub 掉。
  const wrapper = mount(TopBar, {
    global: {
      plugins: [router],
      stubs: { ProjectSwitcher: true, UploadDialog: true, ExportDialog: true },
    },
  })
  return { wrapper, router }
}

describe('TopBar', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('记录中心按钮跳转 /archive', async () => {
    const { wrapper, router } = mountTopBar()
    await router.isReady()
    await wrapper.find('.btn-archive').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/archive')
  })

  it('使用说明按钮跳转 /help', async () => {
    const { wrapper, router } = mountTopBar()
    await router.isReady()
    await wrapper.find('.btn-help').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/help')
  })
})
