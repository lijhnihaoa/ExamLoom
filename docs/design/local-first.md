# 单机运行、离线安装与数据备份

Windows 安装包自带 Python 运行环境、编译好的网页界面、LibreOffice 和 WeasyPrint/GTK 所需的运行库。把安装包拷到离线电脑后，就能安装并使用电脑已有的浏览器完成导入、选题和导出。构建由 GitHub Actions 在线完成并随发布附带组件清单与校验摘要。[安装包清单](../../packaging/windows/installer.iss) · [启动器](../../packaging/windows/launcher.py) · [安装说明](../../README.md)

工作台默认连接 `127.0.0.1:4100`。浏览器从本机读取界面，向同一个本机服务发送试卷和组卷请求。拆题依赖本地规则，公式转换和 PDF 排版也在本机运行。当前服务按单机使用设计，所有能连到服务的客户端共用同一套数据和读写权限。把监听地址开放到局域网就会扩大能读写这些试卷的范围。[默认配置](../../backend/paper_splitter/config.py) · [服务入口](../../backend/paper_splitter/main.py)

| 数据 | 保存位置 |
| --- | --- |
| 原卷、题块、手动答案、组卷、题图和公式 | 用户主目录下的 `.paper_splitter/`。SQLite 保存记录，卷目录保存原件和媒体。可用 `PAPER_SPLITTER_HOME` 指定数据根目录。[存储结构](local-storage.md) |
| 导出的 Word 和 PDF | 导出器把文件返回给浏览器，浏览器按下载设置保存。已下载的成品可在应用关闭后独立打开。[下载实现](../../frontend/src/components/ExportDialog.vue) |
| 画布宽度、侧栏折叠、组卷的「隐藏答案」开关 | 这些显示偏好保存在当前浏览器的本地存储。更换浏览器后可以重新设置。[工作台布局](../../frontend/src/views/Home.vue) · [答案显示偏好](../../frontend/src/stores/projects.ts) |

备份题库时，先退出本机服务，再复制整个数据根目录。只复制数据库会遗漏原件、题图和公式文件。部分记录保存了媒体在本机的路径，恢复到原路径最稳妥。需要保留历次导出成品时，还应备份浏览器的下载文件。[目录规则](../../backend/paper_splitter/services/paths.py) · [原卷保存位置](../../backend/paper_splitter/routers/papers.py)

Windows 卸载程序默认保留用户数据。勾选「同时删除我的数据」才会清理当前用户主目录下的 `.paper_splitter`。通过 `PAPER_SPLITTER_HOME` 指定的其他目录由使用者管理。[卸载逻辑](../../packaging/windows/installer.iss)
