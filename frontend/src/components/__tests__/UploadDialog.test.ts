import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import UploadDialog from '../UploadDialog.vue'
import { papersApi, type UploadResult } from '../../api/papers'

vi.mock('../../api/papers', async () => {
  const actual = await vi.importActual<typeof import('../../api/papers')>('../../api/papers')
  return {
    ...actual,
    papersApi: {
      ...actual.papersApi,
      upload: vi.fn(),
      blocks: vi.fn(),
      list: vi.fn(),
    },
  }
})

function deferred<T>() {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makeFile(name: string) {
  return new File(['dummy'], name, {
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  })
}

async function selectFiles(wrapper: ReturnType<typeof mount>, files: File[]) {
  const input = wrapper.find('input[type="file"]')
  Object.defineProperty(input.element, 'files', {
    value: files,
    configurable: true,
  })
  await input.trigger('change')
}

class FakeEventSource {
  addEventListener() {}
  close() {}
}

describe('UploadDialog', () => {
  beforeEach(() => {
    vi.stubGlobal('EventSource', FakeEventSource)
    setActivePinia(createPinia())
    vi.resetAllMocks()
    vi.mocked(papersApi.blocks).mockResolvedValue([])
  })

  afterEach(async () => {
    const { usePapers } = await import('../../stores/papers')
    const store = usePapers()
    store.stopPapersPoll()
    store.unsubscribeOne()
    vi.unstubAllGlobals()
  })

  it('上传请求未完成前再次点击「开始上传」不会重复触发上传', async () => {
    const d = deferred<UploadResult>()
    vi.mocked(papersApi.upload).mockReturnValue(d.promise)

    const wrapper = mount(UploadDialog)
    await selectFiles(wrapper, [makeFile('a.docx')])

    const startBtn = wrapper.findAll('.btns button')[1]
    await startBtn.trigger('click')
    expect(startBtn.attributes('disabled')).toBeDefined()
    expect(startBtn.text()).toContain('上传中')

    await startBtn.trigger('click')
    expect(vi.mocked(papersApi.upload)).toHaveBeenCalledTimes(1)

    d.resolve({ id: 'p1', filename: 'a.docx', file_type: 'docx', status: 'queued', progress: 0, reused: false })
    await flushPromises()
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('2 个文件中 1 成功 1 失败后重试，仅重传失败的那个文件', async () => {
    vi.mocked(papersApi.upload)
      .mockResolvedValueOnce({ id: 'p-ok', filename: 'ok.docx', file_type: 'docx', status: 'queued', progress: 0, reused: false })
      .mockRejectedValueOnce(new Error('网络错误'))
      .mockResolvedValueOnce({ id: 'p-retry', filename: 'bad.docx', file_type: 'docx', status: 'queued', progress: 0, reused: false })

    const wrapper = mount(UploadDialog)
    await selectFiles(wrapper, [makeFile('ok.docx'), makeFile('bad.docx')])

    const startBtn = () => wrapper.findAll('.btns button')[1]
    await startBtn().trigger('click')
    await flushPromises()

    expect(vi.mocked(papersApi.upload)).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).toContain('bad.docx')
    expect(wrapper.text()).not.toContain('已选 2 个')
    expect(wrapper.text()).toContain('已选 1 个')

    // 一键重试，仅上传 bad.docx
    await startBtn().trigger('click')
    await flushPromises()

    expect(vi.mocked(papersApi.upload)).toHaveBeenCalledTimes(3)
    expect(vi.mocked(papersApi.upload).mock.calls[2][0].name).toBe('bad.docx')
    expect(wrapper.emitted('close')).toHaveLength(1)
  })

  it('弹窗已关闭后上传才完成，不再强行切换当前选中的试卷', async () => {
    const d = deferred<UploadResult>()
    vi.mocked(papersApi.upload).mockReturnValue(d.promise)
    const { usePapers } = await import('../../stores/papers')
    const store = usePapers()
    const selectSpy = vi.spyOn(store, 'select')

    const wrapper = mount(UploadDialog)
    await selectFiles(wrapper, [makeFile('later.docx')])
    await wrapper.findAll('.btns button')[1].trigger('click')
    wrapper.unmount()

    d.resolve({ id: 'p-later', filename: 'later.docx', file_type: 'docx', status: 'queued', progress: 0, reused: false })
    await flushPromises()

    expect(selectSpy).not.toHaveBeenCalled()
  })
})
