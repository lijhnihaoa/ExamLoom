<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <div class="help-view">
    <header class="hv-head">
      <button class="hv-back" @click="router.push('/')">← 返回</button>
      <h2 class="hv-title">使用说明</h2>
    </header>

    <div class="hv-body">
      <section class="hv-sec">
        <h3>功能亮点</h3>
        <ul>
          <li><b>试卷分块重组</b>：上传 Word（.docx）试卷，系统按题切分成题块，可拖拽重组并导出 PDF。</li>
          <li><b>散题集</b>：零散题目随手收集到「散题集」，集中管理、随时取用。</li>
          <li><b>粘贴题目</b>：直接粘贴题目内容快速入题，无需整份文件。</li>
          <li><b>记录中心</b>：试卷与组卷可归档留存，支持批量恢复。</li>
        </ul>
      </section>

      <section class="hv-sec">
        <h3>访问与启动</h3>
        <ul>
          <li>双击桌面或开始菜单的「PaperSplitter」启动，程序会自动打开浏览器到 <code>http://127.0.0.1:4100</code>。</li>
          <li>若浏览器没有自动弹出，手动在浏览器地址栏输入 <code>http://127.0.0.1:4100</code> 即可。</li>
          <li>关闭程序窗口即停止服务，页面将无法访问。</li>
          <li>你的数据保存在用户目录下的 <code>.paper_splitter</code> 文件夹。</li>
        </ul>
      </section>

      <section class="hv-sec">
        <h3>核心操作流程</h3>
        <ol>
          <li>点击顶栏「＋ 上传试卷」，选择 .docx 文件并点击「开始上传」。PDF 不能直接上传，建议使用原始 Word 文件。</li>
          <li>系统自动解析并把试卷切分成题块。</li>
          <li>在组卷区从题块中选择、拖拽，拼成你需要的新卷；可用组卷下拉切换或新建组卷。</li>
          <li>点击顶栏「⬇ 导出」，导出为 PDF。</li>
        </ol>
      </section>

      <section class="hv-sec">
        <h3>常见问题</h3>
        <ul>
          <li><b>启动后打不开 / 服务起不来？</b> 多为 <code>4100</code> 端口被其它程序占用，关闭占用程序后重新启动。</li>
          <li><b>公式预览或导出异常？</b> 这些功能依赖随安装包捆绑的 LibreOffice，标准安装包已自带，通常无需额外安装。</li>
          <li><b>数据在哪、如何卸载？</b> 数据在用户目录的 <code>.paper_splitter</code> 文件夹；从系统「添加/删除程序」卸载，默认保留你的数据，卸载时可勾选一并删除。</li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style scoped>
.help-view { max-width: 860px; margin: 0 auto; padding: 24px 16px 64px; }
.hv-head { display: flex; align-items: center; gap: 12px; margin-bottom: 20px; }
.hv-back {
  padding: 5px 12px; border-radius: var(--radius-md);
  background: var(--color-white); color: var(--color-gray-600);
  border: 1px solid var(--color-gray-200); font-size: var(--text-base);
}
.hv-back:hover { background: var(--color-gray-50); }
.hv-title { font-size: var(--text-xl); font-weight: 600; color: var(--color-gray-900); margin: 0; }
.hv-sec { margin-bottom: 28px; }
.hv-sec h3 {
  font-size: var(--text-lg); font-weight: 600; color: var(--color-gray-900);
  margin: 0 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--color-gray-200);
}
.hv-sec ul, .hv-sec ol { margin: 0; padding-left: 22px; }
.hv-sec li { margin: 8px 0; line-height: 1.7; color: var(--color-gray-700); }
.hv-sec code {
  background: var(--color-gray-100); border-radius: var(--radius-sm);
  padding: 1px 6px; font-size: 0.92em;
}
</style>
