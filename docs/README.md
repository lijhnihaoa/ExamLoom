# PaperMaker 设计文档

第一次阅读可以从数据流图开始，跟随一道题从 Word 原卷走到导出文件。各篇说明都链接到当前实现或回归测试。

| 要了解的问题 | 设计说明 |
| --- | --- |
| 导入、选题和导出分别由哪些组件负责？ | [系统架构与数据流](design/system-architecture.md) |
| Windows 离线安装需要准备什么？备份题库和已导出的成品要复制哪些文件？ | [单机运行与数据备份](design/local-first.md) |
| 同一份 Word 试卷再次上传会怎样？解析器怎样判断题号和答案区？ | [试卷导入与拆题](design/question-import.md) |
| 整卷与散题各自保留哪些信息？粘贴的草稿什么时候进入题库？ | [输入与题块模型](design/input-model.md) |
| 为什么题干能先显示？一卷已经显示完成，个别题为什么还标着媒体失败？ | [解析阶段与首屏显示](design/parse-lifecycle.md) |
| 为什么有些公式可直接显示，有些需要预览图？导出后如何保留公式？ | [公式的预览与还原](design/formulas.md) |
| 原卷、手动答案和每次放上画布的题目在数据库里如何对应？ | [本地存储与组卷引用](design/local-storage.md) |
| 想让旧卷退出列表，同时保留成品供重印，要选择归档还是删除？ | [归档、删除与组卷引用](design/archive-lifecycle.md) |
| 同一道题用两次，题号、答案和来源标签如何对应？ | [组卷与导出](design/composition-and-export.md) |
| 修改拆题规则后，如何区分解析变化与输入文件变化？ | [解析快照的比较规则](design/parser-snapshots.md) |
| 外部贡献者怎样提交修改？PR 会自动检查什么？ | [贡献与自动审核](design/contribution-and-review.md) |
| 给版本 Tag 后，Windows 安装器怎样自动构建并发布？ | [版本发布与 Windows 安装包](design/release-and-distribution.md) |
| 一个标准开源项目怎样处理安全、社区、依赖和发布追溯？ | [开源项目维护基线](design/open-source-maintenance.md) |

首次使用请看[项目首页](../README.md)。开发环境和测试命令见[贡献指南](../CONTRIBUTING.md)。
