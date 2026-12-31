import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import PasteQuestionDialog from '../PasteQuestionDialog.vue'
import PasteQuestionPreview from '../PasteQuestionPreview.vue'
import { pasteApi, type PreviewResult } from '../../api/paste'
import { fireEsc } from '../../utils/escBus'

vi.mock('../../api/paste', async () => {
  const actual = await vi.importActual<typeof import('../../api/paste')>('../../api/paste')
  return {
    ...actual,
    pasteApi: {
      ...actual.pasteApi,
      previewFromClipboard: vi.fn(),
      previewFromDocx: vi.fn(),
      confirm: vi.fn(),
      cancelPreview: vi.fn(),
    },
  }
})

function makeClipboardEvent(text: string): ClipboardEvent {
  const ev = new Event('paste', { bubbles: true, cancelable: true }) as ClipboardEvent
  Object.defineProperty(ev, 'clipboardData', {
    value: {
      getData: (type: string) => (type === 'text/plain' ? text : ''),
      files: [],
    },
  })
  return ev
}

describe('PasteQuestion', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(pasteApi.cancelPreview).mockResolvedValue(undefined)
    vi.mocked(pasteApi.confirm).mockResolvedValue({ created_block_ids: ['blk1'] })
  })

  it('预览生成后按 Escape 关闭弹窗，cancelPreview 被调用 1 次', async () => {
    vi.mocked(pasteApi.previewFromClipboard).mockResolvedValue({
      preview_id: 'prev-esc-1',
      blocks: [{
        draft_index: 0,
        type: 'essay',
        content_text: '已知 x+1=2',
        image_paths: [],
        stripped_number: null,
      }],
      multi_detected: false,
      failed: false,
      failure_reason: null,
    })

    const wrapper = mount(PasteQuestionDialog)
    await wrapper.find('[data-test="paste-area"]').element.dispatchEvent(makeClipboardEvent('已知 x+1=2'))
    await flushPromises()
    await wrapper.find('[data-test="next-step"]').trigger('click')
    await flushPromises()

    expect(fireEsc()).toBe(true)
    await flushPromises()

    expect(vi.mocked(pasteApi.cancelPreview)).toHaveBeenCalledTimes(1)
    expect(vi.mocked(pasteApi.cancelPreview)).toHaveBeenCalledWith('prev-esc-1')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('仅含 text/html 剪贴板内容时，不调用 DOMParser 也能安全提取纯文本并过滤 script/style', async () => {
    vi.mocked(pasteApi.previewFromClipboard).mockResolvedValue({
      preview_id: 'prev-html-only',
      blocks: [],
      multi_detected: false,
      failed: true,
      failure_reason: '内容过短',
    })

    const parseSpy = vi.spyOn(DOMParser.prototype, 'parseFromString')
    try {
      const ev = new Event('paste', { bubbles: true, cancelable: true }) as ClipboardEvent
      Object.defineProperty(ev, 'clipboardData', {
        value: {
          getData: (type: string) =>
            type === 'text/html'
              ? '<div><p>1. 设 &lt;x&gt; &amp; y</p><script>alert("xss")</script><style>.a{color:red}</style><p>求值</p></div>'
              : '',
          files: [],
        },
      })

      const wrapper = mount(PasteQuestionDialog)
      await wrapper.find('[data-test="paste-area"]').element.dispatchEvent(ev)
      await flushPromises()
      await wrapper.find('[data-test="next-step"]').trigger('click')
      await flushPromises()

      expect(parseSpy).not.toHaveBeenCalled()
      await wrapper.find('button.force').trigger('click')
      await flushPromises()

      const textarea = wrapper.find('textarea.text-area')
      expect((textarea.element as HTMLTextAreaElement).value).toBe('1. 设 <x> & y\n求值')
      wrapper.unmount()
    } finally {
      parseSpy.mockRestore()
    }
  })

  it('解析失败时点击「强行作为单个题块」，切出含原粘贴文本的编辑卡片并可成功入库', async () => {
    const failedResult: PreviewResult = {
      preview_id: 'prev-fail-1',
      blocks: [],
      multi_detected: false,
      failed: true,
      failure_reason: '未识别到完整题目',
    }
    const rawText = '用户粘贴的原始题干文本 1+1=?'
    const wrapper = mount(PasteQuestionPreview, {
      props: { result: failedResult, rawText },
    })

    await wrapper.find('button.force').trigger('click')
    await flushPromises()

    const textarea = wrapper.find('textarea.text-area')
    expect(textarea.exists()).toBe(true)
    expect((textarea.element as HTMLTextAreaElement).value).toBe(rawText)

    await wrapper.find('button.confirm').trigger('click')
    await flushPromises()

    expect(vi.mocked(pasteApi.confirm)).toHaveBeenCalledTimes(1)
    const [pid, draftsArg, selectedArg] = vi.mocked(pasteApi.confirm).mock.calls[0]
    expect(pid).toBe('prev-fail-1')
    expect(draftsArg).toHaveLength(1)
    expect(selectedArg[0].draft_index).toBe(0)
    expect(selectedArg[0].content_text).toBe(rawText)
    expect(selectedArg[0].force_unknown).toBe(true)
    expect(wrapper.emitted('done')).toHaveLength(1)
  })

  it('多题合并为 1 个题块时保留全部未排除草稿的图片，且不混入已排除草稿文本与图片', async () => {
    const multiResult: PreviewResult = {
      preview_id: 'prev-multi-1',
      blocks: [
        {
          draft_index: 0,
          type: 'essay',
          content_text: '第一题内容',
          image_paths: ['scratch_tmp/prev-multi-1/img1.png'],
          stripped_number: null,
        },
        {
          draft_index: 1,
          type: 'essay',
          content_text: '第二题内容',
          image_paths: ['scratch_tmp/prev-multi-1/img2.png'],
          stripped_number: null,
        },
        {
          draft_index: 2,
          type: 'essay',
          content_text: '第三题已排除',
          image_paths: ['scratch_tmp/prev-multi-1/img3.png'],
          stripped_number: null,
        },
      ],
      multi_detected: true,
      failed: false,
      failure_reason: null,
    }

    const wrapper = mount(PasteQuestionPreview, {
      props: { result: multiResult },
    })

    // 排除第 3 题
    const excludeLinks = wrapper.findAll('a.exclude')
    await excludeLinks[2].trigger('click')
    await flushPromises()

    // 切换到「合并为 1 个题块」
    const mergeBtn = wrapper.findAll('.toggle-group button').find(b => b.text().includes('合并'))!
    await mergeBtn.trigger('click')
    await flushPromises()

    await wrapper.find('button.confirm').trigger('click')
    await flushPromises()

    expect(vi.mocked(pasteApi.confirm)).toHaveBeenCalledTimes(1)
    const [, draftsArg, selectedArg] = vi.mocked(pasteApi.confirm).mock.calls[0]
    expect(draftsArg).toHaveLength(1)
    expect(draftsArg[0].image_paths).toEqual([
      'scratch_tmp/prev-multi-1/img1.png',
      'scratch_tmp/prev-multi-1/img2.png',
    ])
    expect(selectedArg).toHaveLength(1)
    expect(selectedArg[0].draft_index).toBe(0)
    expect(selectedArg[0].keep_image_indices).toEqual([0, 1])
    expect(selectedArg[0].content_text).toContain('第一题内容')
    expect(selectedArg[0].content_text).toContain('第二题内容')
    expect(selectedArg[0].content_text).not.toContain('第三题已排除')
  })

  it('toggleStripNumber 在用户已修改开头文本时不产生错误状态或双题号', async () => {
    const result: PreviewResult = {
      preview_id: 'prev-strip-1',
      blocks: [{
        draft_index: 0,
        type: 'choice',
        content_text: '题目正文',
        image_paths: [],
        stripped_number: '12.',
      }],
      multi_detected: false,
      failed: false,
      failure_reason: null,
    }
    const wrapper = mount(PasteQuestionPreview, { props: { result } })
    const ta = wrapper.find('textarea.text-area')
    const chipLink = () => wrapper.find('.stripped-chip a')

    // 还原一次得到 "12. 题目正文"
    await chipLink().trigger('click')
    expect((ta.element as HTMLTextAreaElement).value).toBe('12. 题目正文')
    expect(chipLink().text()).toBe('剥离')

    // 用户手改开头文本后点「剥离」，不应伪造「已剥离」状态
    await ta.setValue('自定义开头 题目正文')
    await chipLink().trigger('click')
    expect(chipLink().text()).toBe('剥离')
    expect((ta.element as HTMLTextAreaElement).value).toBe('自定义开头 题目正文')
  })

  it('tmpImageUrl 对路径分段进行 encodeURIComponent 并兼容反斜杠', () => {
    const url = pasteApi.tmpImageUrl('scratch_tmp\\id 1\\a#b?.png')
    expect(url).toContain('/media/scratch_tmp/id%201/a%23b%3F.png')
  })

  it('多题合并为 1 个题块时保留 formulas/tables 并自动重编号文本与表格单元格占位符', async () => {
    const formulaA = { kind: 'omml', mathml: '<math><mi>a</mi></math>' }
    const formulaB = { kind: 'omml', mathml: '<math><mi>b</mi></math>' }
    const tableB = {
      rows: 1,
      cols: 1,
      cells: [['含公式 ⟦F1⟧']],
    }
    const multiResult: PreviewResult = {
      preview_id: 'prev-merge-ft',
      blocks: [
        {
          draft_index: 0,
          type: 'essay',
          content_text: '题一 ⟦F1⟧',
          image_paths: [],
          stripped_number: null,
          formulas: [formulaA],
          tables: [],
        },
        {
          draft_index: 1,
          type: 'essay',
          content_text: '题二 ⟦F1⟧ ⟦T1⟧',
          image_paths: [],
          stripped_number: null,
          formulas: [formulaB],
          tables: [tableB],
        },
      ],
      multi_detected: true,
      failed: false,
      failure_reason: null,
    }

    const wrapper = mount(PasteQuestionPreview, { props: { result: multiResult } })
    const mergeBtn = wrapper.findAll('.toggle-group button').find(b => b.text().includes('合并'))!
    await mergeBtn.trigger('click')
    await flushPromises()
    await wrapper.find('button.confirm').trigger('click')
    await flushPromises()

    expect(vi.mocked(pasteApi.confirm)).toHaveBeenCalledTimes(1)
    const [, draftsArg, selectedArg] = vi.mocked(pasteApi.confirm).mock.calls[0]
    expect(draftsArg).toHaveLength(1)
    expect(selectedArg[0].content_text).toContain('题一 ⟦F1⟧')
    expect(selectedArg[0].content_text).toContain('题二 ⟦F2⟧ ⟦T1⟧')
    expect(draftsArg[0].formulas).toEqual([formulaA, formulaB])
    expect(draftsArg[0].tables).toHaveLength(1)
    expect((draftsArg[0].tables as Array<{ cells: string[][] }>)[0].cells).toEqual([['含公式 ⟦F2⟧']])
  })
})
