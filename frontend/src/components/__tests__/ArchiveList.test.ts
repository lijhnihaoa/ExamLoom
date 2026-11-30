import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ArchiveList from '../ArchiveList.vue'

const groups = [
  { key: 'today', label: '今天', items: [{ id: 'a', name: '组卷甲' }, { id: 'b', name: '组卷乙' }] },
]

function factory(props: Record<string, unknown> = {}) {
  return mount(ArchiveList, {
    props: {
      groups, loading: false, selectMode: false,
      selectedIds: new Set<string>(), labelOf: (i: any) => i.name,
      showExport: true, ...props,
    },
  })
}

describe('ArchiveList', () => {
  it('渲染每组每项的名字', () => {
    const w = factory()
    expect(w.text()).toContain('今天')
    expect(w.text()).toContain('组卷甲')
    expect(w.text()).toContain('组卷乙')
  })

  it('非选择模式显示恢复按钮,showExport 时显示导出', () => {
    const w = factory()
    expect(w.findAll('.al-restore')).toHaveLength(2)
    expect(w.findAll('.al-export')).toHaveLength(2)
  })

  it('showExport=false 不显示导出按钮', () => {
    const w = factory({ showExport: false })
    expect(w.findAll('.al-export')).toHaveLength(0)
  })

  it('点恢复 emit restore(id)', async () => {
    const w = factory()
    await w.findAll('.al-restore')[0].trigger('click')
    expect(w.emitted('restore')?.[0]).toEqual(['a'])
  })

  it('点导出 emit export(item)', async () => {
    const w = factory()
    await w.findAll('.al-export')[0].trigger('click')
    expect(w.emitted('export')?.[0]).toEqual([{ id: 'a', name: '组卷甲' }])
  })

  it('选择模式显示勾选框,点勾选 emit toggle(id)', async () => {
    const w = factory({ selectMode: true })
    const cbs = w.findAll('input[type="checkbox"]')
    expect(cbs).toHaveLength(2)
    await cbs[0].trigger('click')
    expect(w.emitted('toggle')?.[0]).toEqual(['a'])
  })

  it('loading 时显示占位,无分组时显示空态', () => {
    expect(factory({ loading: true, groups: [] }).text()).toContain('加载中')
    expect(factory({ loading: false, groups: [] }).text()).toContain('没有已归档记录')
  })
})
