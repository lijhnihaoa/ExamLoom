# 拆题进度与首屏可用条件

一份含有旧式公式的 Word 文档，拆出题干往往比生成整卷的预览图更快。PaperMaker 先保存题块和题目与答案的配对关系，把题目区按原顺序排列的前八个题块作为首批，跳过分节标题。只有三道题时就检查这三道。首批至少有一题，且引用的题图和行内图片都能读取时，工作台就可以显示题干。旧式公式的 WMF 预览可以随后补上。[可显示条件](../../backend/paper_splitter/services/media_status.py) · [解析流程](../../backend/paper_splitter/parsers/pipeline.py)

| 试卷状态 | 到达这一阶段时 |
| --- | --- |
| `queued` → `extracting` → `splitting` → `scoring` | 原卷进入队列，后台识别文件类型、拆分题块，并给拆分结果打分。 |
| `structure_ready` | 题块和配对已入库。实时事件用 `displayable` 告诉界面能否立即加载。 |
| `preview_ready` 或 `partial_ready` | 首批公式预览已尝试转换，首批题干可显示。若其中有媒体转换失败，事件名仍为 `preview_ready`，其中的 `stage` 为 `partial_ready` 并带有警告。首批题干尚不可显示时，跳过此事件。 |
| `media_ready` → `done` | 后台检查完整卷的媒体，保存各题块的最终状态，再结束整卷任务。某道题仍缺预览时，也可以走到 `done`。 |
| `failed` | 文件类型识别或文档解析失败，试卷记录错误原因。 |

**单题的媒体状态。** `pending` 是初始值。检查时所需媒体齐备记为 `ready`，仍有缺项记为 `partial`。首批转换报错或最终检查仍有缺项时，受影响的块可标为 `failed`，并保存缺项数及原因。已经入库的正文、题号和配对关系仍可读取。后续检查实际找到缺失的预览时，该块可恢复为 `ready`。[首批转换与失败处理测试](../../backend/tests/test_pipeline_first_usable.py)

**浏览器如何更新。** 工作台同时只为当前选中的试卷保持一条 SSE 连接，其他在途试卷通过轮询列表更新。浏览器收到首批事件后，按其中的题块 ID 更新已加载的卡片，缺少这些 ID 时重新读取题块列表。`media_ready` 和 `done` 会触发与后端的核对。重新连接时，服务从数据库发送当前阶段，浏览器可以从该阶段继续显示进度。[进度接口](../../backend/paper_splitter/routers/papers.py) · [前端订阅处理](../../frontend/src/stores/papers.ts) · [重连测试](../../backend/tests/test_progress_ready_replay.py)

解析队列根据并发设置决定同时处理几份试卷。所有试卷的 LibreOffice 公式预览还共用一组转换名额，名额数量取自同一设置。这样即使一卷包含大量公式，多卷同时处理时启动的预览转换进程也有上限。导出 PDF 则在用户请求导出时单独排版。[预览并发控制](../../backend/paper_splitter/services/formula_preview.py) · [PDF 导出路径](composition-and-export.md)
