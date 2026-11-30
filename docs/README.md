# PaperMaker 设计文档

从原卷导入到导出新卷，PaperMaker 分别处理题块、画布上的引用和最终排版。下表按实现问题列出相应设计，每篇都附有源码或回归测试。

| 要了解的问题 | 设计说明 |
| --- | --- |
| 同一份 Word 试卷再次上传会怎样？题目和答案何时可以开始选用？ | [试卷导入与拆题](design/question-import.md) |
| 为什么有些公式可直接显示，有些需要预览图？导出后如何保留公式？ | [公式的预览与还原](design/formulas.md) |
| 原卷归档、删除或从画布移除会影响哪些组卷？ | [本地存储与组卷引用](design/local-storage.md) |
| 同一道题用两次，题号、答案和来源标签如何对应？ | [组卷与导出](design/composition-and-export.md) |
| 修改拆题规则后，如何区分解析变化与输入文件变化？ | [解析快照的比较规则](design/parser-snapshots.md) |

首次使用请看[项目首页](../README.md)。开发环境和测试命令见[贡献指南](../CONTRIBUTING.md)。
