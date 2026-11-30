# 从原卷到新卷的数据流

PaperMaker 在一台电脑上完成拆题、选题和排版。浏览器运行 Vue 工作台，本机 FastAPI 服务提供界面文件、接收 Word 原卷并返回导出结果。上传时，服务先保存原件，创建试卷记录，再把解析任务放入进程内的队列。用户可以在后台处理这份原卷时继续编辑其他组卷。[服务入口](../../backend/paper_splitter/main.py) · [上传接口](../../backend/paper_splitter/routers/papers.py)

```mermaid
flowchart TD
    UI["浏览器工作台"] -->|上传、选题、导出| API["本机 FastAPI 服务"]
    API -->|保存原卷| Files["本机文件目录"]
    API -->|提交原卷路径| Queue["进程内解析队列"]
    Queue --> Parser["Word 解析器"]
    Parser -->|题块、答案配对| DB[("SQLite")]
    Parser -->|题图、公式和预览| Files
    API -->|保存组卷和画布顺序| DB
    API -->|请求排版| Export["导出器"]
    DB -->|题块和有序引用| Export
    Files -->|图片和公式对象| Export
    Export -->|返回 Word 或 PDF 供下载| UI
```

解析器按原卷的顺序建立题块，保存答案配对，再补齐媒体预览。前端通过服务器发送事件（SSE）接收进度，从题块接口读取正文和媒体信息。队列和事件订阅随服务进程运行，题块和组卷保存在 SQLite 中。重启后能读取已保存的内容，进行中的任务没有跨进程续跑机制。[解析队列](../../backend/paper_splitter/services/parse_queue.py) · [解析阶段与首屏显示](parse-lifecycle.md)

例如，把同一道题分别放进「课前练习」和「课后复习」，题库中只有一个 `Block`。两份组卷各存一条 `ProjectBlock`，记录这道题在各自画布中的位置。导出时，服务按所选组卷的顺序读取题块，取回图片和公式，再生成文件。这也解释了为什么原卷归档后，两份练习仍能再次导出。[数据模型](local-storage.md) · [组卷与导出](composition-and-export.md) · [归档与删除](archive-lifecycle.md)
