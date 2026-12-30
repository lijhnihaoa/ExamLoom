import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import CanvasBlock from '../CanvasBlock.vue'
import type { ProjectBlockRow } from '../../api/projects'

function row(block: Partial<ProjectBlockRow['block']>): ProjectBlockRow {
  return {
    id: 'pb1', project_id: 'proj', block_id: 'b1', slot: 'question', sort_order: 0,
    block: {
      id: 'b1', paper_id: 'paper1', region: 'question', type: 'structured',
      original_number: 5, paired_block_id: null, content_text: '题目正文',
      image_path: null, ...block,
    },
  }
}

function mountBlock(props: Partial<ProjectBlockRow['block']>) {
  return mount(CanvasBlock, {
    props: { row: row(props), displayNumber: 1 },
    global: { stubs: { FormulaImg: true } },
  })
}

describe('CanvasBlock 来源标签', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('有 paper_source_parts 时用逗号拼分段+题号(五段带学段)', () => {
    const w = mountBlock({ paper_source_parts: ['2025', '朝阳', '初三', '二模'] })
    expect(w.find('.cb-src').text()).toBe('2025,朝阳,初三,二模,5')
  })

  it('识别不到时后端回退 [试卷名],拼成「试卷名,题号」', () => {
    const w = mountBlock({ paper_source_parts: ['奇怪文件名'] })
    expect(w.find('.cb-src').text()).toBe('奇怪文件名,5')
  })

  it('存量数据无 paper_source_parts 时回退旧 paper_label', () => {
    const w = mountBlock({ paper_source_parts: undefined, paper_label: '2025朝阳二模' })
    expect(w.find('.cb-src').text()).toBe('2025朝阳二模,5')
  })

  it('散题集(scratchpad)不显示来源标签', () => {
    const w = mountBlock({ paper_id: 'scratchpad', paper_source_parts: ['x'] })
    expect(w.find('.cb-src').exists()).toBe(false)
  })

  it('内联表格支持 cell_rowspans 并跳过被纵向合并吞并的单元格', () => {
    const w = mountBlock({
      content_text: '⟦T1⟧',
      tables_meta: [{
        rows: 2,
        cols: 2,
        cells: [['类别', '项目一'], ['不应重复', '项目二']],
        cell_spans: [[1, 1], [1, 1]],
        cell_rowspans: [[2, 1], [0, 1]],
      }],
    })
    const tds = w.findAll('table.inline-tbl td')
    expect(tds).toHaveLength(3)
    expect(tds[0].attributes('rowspan')).toBe('2')
    expect(tds[0].text()).toBe('类别')
    expect(w.html()).not.toContain('不应重复')
  })
})
