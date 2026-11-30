# Windows x64 前端与安装器工具

工具包包含 Node.js 22.18.0、npm 10.9.3、当前前端锁文件对应的 Windows x64 包，以及 Inno Setup 6.4.3 的便携编译器。首次在联网的 Windows x64 构建机上运行以下命令，选择源码目录以外的位置保存依赖。

```powershell
.\packaging\windows\offline\prepare-node-inno.ps1 -DepsDir D:\PaperMaker-kit\deps
```

同一命令可重复运行。可选参数 `-DownloadCache` 指定上游压缩包缓存位置。脚本核对下载文件的 SHA-256，根据 `frontend/package-lock.json` 填充 npm 缓存，然后在新目录中验证离线安装、前端构建及简体中文安装脚本编译。

把整个 `deps` 目录复制到离线的 Windows x64 机器。下面的命令从项目根目录运行，产物位于 `frontend/dist/`。

```powershell
$deps = 'D:\PaperMaker-kit\deps'
$env:PATH = "$deps\node;$env:PATH"
Set-Location frontend
& "$deps\node\npm.cmd" ci --offline --ignore-scripts --include=dev --include=optional --no-audit --no-fund --cache "$deps\npm-cache"
& "$deps\node\npm.cmd" run build
```

编译项目安装器时使用 `deps\inno\ISCC.exe`。编译器会从同目录的 `Languages\ChineseSimplified.isl` 载入简体中文。离线缓存包含 Rolldown 和 Lightning CSS 的 Windows x64 原生模块。更改前端锁文件或目标平台后，应为新组合重新准备并验证缓存。

## 随包保留的许可和来源

- Node.js 发行包保留了 `node\LICENSE` 及各组件的声明。npm 的许可位于 `node\node_modules\npm\LICENSE`。[Node.js 官方发行目录](https://nodejs.org/dist/v22.18.0/)
- npm 缓存保留上游包原件。各包的版本、下载地址、完整性摘要、声明的许可证及对应锁文件摘要均记录在 `npm-cache\packages.json`。再次分发时请保留各包自己的许可及版权声明。Lightning CSS 和它的 Windows 二进制采用 MPL 2.0，对应的源代码随包放在 `npm-cache\sources\lightningcss-1.32.0.tar.gz`。[对应源码](https://github.com/parcel-bundler/lightningcss/tree/7f8a861bdee476fe90c89a8badeb3fd33a99c51a)
- Inno Setup 自身的条款见 `inno\license.txt`。再分发二进制时须保留原有版权声明和网站地址。额外附带的简体中文文件取自 6.4.3 源码标签，保留译者署名及 `inno\Languages\ChineseSimplified-LICENSE.txt`。[编译器发行版](https://github.com/jrsoftware/issrc/releases/tag/is-6_4_3) · [简体中文翻译](https://github.com/kira-96/Inno-Setup-Chinese-Simplified-Translation)
