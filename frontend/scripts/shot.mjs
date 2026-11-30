// 可视化验证小工具:用无头 chromium 打开页面,测量元素坐标并截图。
//
// 用法:
//   node scripts/shot.mjs [selector] [out] [url]
//   npm run shot -- [selector] [out] [url]
//
// 参数(都可省略):
//   selector  要测量/截图的 CSS 选择器,默认 body(全页)
//   out       截图输出路径,默认 /tmp/shot.png
//   url       页面地址,默认 http://localhost:5173
//
// 例:
//   npm run shot -- .pl-head /tmp/head.png
//   node scripts/shot.mjs '.pl-head .ico' /tmp/ico.png http://localhost:5173
//
// 前置:需要 chromium —— 首次运行执行一次 `npx playwright install chromium`。
import { chromium } from 'playwright'

const selector = process.argv[2] || 'body'
const out = process.argv[3] || '/tmp/shot.png'
const url = process.argv[4] || 'http://localhost:5173'
const PAD = 8 // 截图在元素外留白,便于看清边界

const browser = await chromium.launch()
const page = await browser.newPage({
  viewport: { width: 1400, height: 900 },
  deviceScaleFactor: 2,
})
await page.goto(url, { waitUntil: 'networkidle' })
await page.waitForTimeout(800)

const box = await page.locator(selector).first().boundingBox()
if (box) {
  console.log(JSON.stringify({ selector, box }, null, 2))
  await page.screenshot({
    path: out,
    clip: {
      x: Math.max(0, box.x - PAD),
      y: Math.max(0, box.y - PAD),
      width: box.width + PAD * 2,
      height: box.height + PAD * 2,
    },
  })
} else {
  console.log(`未找到 "${selector}",改截全页`)
  await page.screenshot({ path: out, fullPage: true })
}
console.log('saved →', out)
await browser.close()
