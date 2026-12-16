#!/usr/bin/env python3
"""UI 居中对齐回归审计（桌面 + 移动端，明暗主题通用）。

检查项：
1. 按钮/标签/页签等居中对齐控件：图标 + 文本组合的水平中心是否与控件中心重合；
2. 横向「图标 + 文字」按钮：图标盒中心与文字行盒中心的垂直偏差（容差 1.6px，覆盖字体行盒与墨迹的光学差异）；
3. 纵向堆叠入口（底部导航 / 更多面板）：图标与文字的横向中心是否一致。

用法：python scripts/ui_alignment_audit.py [--base http://127.0.0.1:8012] [--password streamvault]
依赖：playwright（请使用已安装 Chromium 的 Python 环境）。
"""
from __future__ import annotations
import argparse, asyncio, json, os, sys
from playwright.async_api import async_playwright

AUDIT_JS = r'''() => {
  const out = { horizontal: [], vertical: [], stacked: [] };
  const visible = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.display !== 'none' && cs.visibility !== 'hidden' && el.getClientRects().length > 0; };
  const inlineContentRect = el => {
    const svgs = [...el.querySelectorAll(':scope > svg')];
    let minX = 1e9, maxX = -1e9, minY = 1e9, maxY = -1e9, hasText = false;
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let t; while ((t = walker.nextNode())) {
      if (!t.textContent.trim()) continue;
      // 绝对定位的角标（底部导航直播数量）不参与图标与文字的主轴居中判断
      if (t.parentElement && t.parentElement.closest('.bn-badge, .nav-badge')) continue;
      // 抽屉页签的数量胶囊按其整体边框盒测量，而非其中数字的墨迹
      if (t.parentElement && t.parentElement.closest('.drawer-tab .n')) continue;
      const range = document.createRange(); range.selectNodeContents(t);
      const b = range.getBoundingClientRect(); if (b.width < 0.1 || b.height < 0.1) continue;
      hasText = true; minX = Math.min(minX, b.x); maxX = Math.max(maxX, b.x + b.width);
      minY = Math.min(minY, b.y); maxY = Math.max(maxY, b.y + b.height);
    }
    for (const s of svgs) { const b = s.getBoundingClientRect(); if (!b.width) continue;
      minX = Math.min(minX, b.x); maxX = Math.max(maxX, b.x + b.width);
      minY = Math.min(minY, b.y); maxY = Math.max(maxY, b.y + b.height); }
    for (const n of el.querySelectorAll('.drawer-tab .n')) { const b = n.getBoundingClientRect(); if (!b.width) continue;
      hasText = true; minX = Math.min(minX, b.x); maxX = Math.max(maxX, b.x + b.width);
      minY = Math.min(minY, b.y); maxY = Math.max(maxY, b.y + b.height); }
    return {minX, maxX, minY, maxY, hasText, svgs};
  };
  const labelOf = el => (el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 22);
  const targets = [...document.querySelectorAll('button, a.btn, .chip, .drawer-tab, .more-item, .badge, .seg-idx, .login-submit')];
  for (const el of targets) {
    if (!visible(el)) continue;
    const cs = getComputedStyle(el), br = el.getBoundingClientRect();
    const c = inlineContentRect(el); if (c.minX > c.maxX) continue;
    const label = labelOf(el); if (!label) continue;
    const cls = (el.className || '').toString().slice(0, 46);
    const disp = cs.display;
    const isStacked = (disp.includes('flex') && cs.flexDirection === 'column') || el.classList.contains('more-item');
    const centeredX = (disp.includes('flex') && cs.justifyContent === 'center') || (disp.includes('grid') && cs.justifyItems === 'center') || cs.textAlign === 'center';
    if (centeredX && !isStacked) {
      const dx = (c.minX + c.maxX) / 2 - (br.x + br.width / 2);
      if (Math.abs(dx) > 1.0) out.horizontal.push({label, cls, dx: +dx.toFixed(2), w: +br.width.toFixed(1)});
    }
    const directSvg = el.querySelector(':scope > svg');
    if (directSvg && c.hasText && visible(directSvg)) {
      const sr = directSvg.getBoundingClientRect();
      const tx0 = (() => { const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let t, x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
        while ((t = w.nextNode())) { if (!t.textContent.trim()) continue; if (t.parentElement && t.parentElement.closest('.bn-badge, .nav-badge')) continue; const rg = document.createRange(); rg.selectNodeContents(t); const b = rg.getBoundingClientRect();
          if (b.width < 0.1 || b.height < 0.1) continue; x0 = Math.min(x0, b.x); x1 = Math.max(x1, b.x + b.width); y0 = Math.min(y0, b.y); y1 = Math.max(y1, b.y + b.height); }
        return x0 <= x1 ? {cy: (y0 + y1) / 2, cx: (x0 + x1) / 2, h: y1 - y0} : null; })();
      if (!tx0) continue;
      if (isStacked) {
        const dx = (sr.x + sr.width / 2) - tx0.cx;
        if (Math.abs(dx) > 1.0) out.stacked.push({label, cls, dx: +dx.toFixed(2)});
      } else {
        const dy = (sr.y + sr.height / 2) - tx0.cy;
        if (Math.abs(dy) > 1.6) out.vertical.push({label, cls, dy: +dy.toFixed(2), h: +br.height.toFixed(1)});
      }
    }
  }
  return out;
}'''

ROUTES = ['overview', 'works', 'live', 'tasks', 'subscriptions', 'rules', 'identity', 'storage', 'settings']

async def audit_viewport(browser, base: str, password: str, width: int, height: int, tag: str) -> dict:
    ctx = await browser.new_context(viewport={'width': width, 'height': height})
    page = await ctx.new_page()
    errors: list[str] = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    await page.goto(base + '/')
    await page.fill('#login-password', password)
    await page.keyboard.press('Enter')
    await page.wait_for_selector('.shell')
    await page.wait_for_timeout(450)

    agg = {'horizontal': {}, 'vertical': {}, 'stacked': {}}
    overflow: list[str] = []
    def merge(res, where):
        for k in agg:
            for item in res[k]:
                key = (item['label'], item['cls'])
                if key not in agg[k]:
                    agg[k][key] = {**item, 'where': []}
                if where not in agg[k][key]['where']:
                    agg[k][key]['where'].append(where)

    for route in ROUTES:
        await page.evaluate(f"location.hash='#/{route}'")
        await page.wait_for_timeout(420)
        merge(await page.evaluate(AUDIT_JS), route)
        if await page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1'):
            overflow.append(route)
    # 弹窗：修改密码（含底部按钮与输入框）
    await page.evaluate("location.hash='#/settings'")
    await page.wait_for_timeout(350)
    btn = page.locator('[data-action="change-password"]').first
    if await btn.count():
        await btn.click()
        await page.wait_for_timeout(280)
        merge(await page.evaluate(AUDIT_JS), 'change-password-modal')
        if await page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1'):
            overflow.append('change-password-modal')
        await page.keyboard.press('Escape')
        await page.wait_for_timeout(200)
    # 作品抽屉（媒体 / 评论 / 详情）
    await page.evaluate("location.hash='#/works'")
    await page.wait_for_timeout(500)
    card = page.locator('.work-card').first
    if await card.count():
        await card.click()
        await page.wait_for_timeout(500)
        merge(await page.evaluate(AUDIT_JS), 'work-drawer-media')
        tabs = page.locator('.drawer-tab')
        for idx, name in [(1, 'work-drawer-comments'), (2, 'work-drawer-detail')]:
            if await tabs.count() > idx:
                await tabs.nth(idx).click()
                await page.wait_for_timeout(350)
                merge(await page.evaluate(AUDIT_JS), name)
        await page.keyboard.press('Escape')
        await page.wait_for_timeout(250)
    # 任务抽屉
    await page.evaluate("location.hash='#/tasks'")
    await page.wait_for_timeout(500)
    task = page.locator('.task-card').first
    if await task.count():
        await task.click()
        await page.wait_for_timeout(500)
        merge(await page.evaluate(AUDIT_JS), 'task-drawer')
        await page.keyboard.press('Escape')
        await page.wait_for_timeout(250)
    # 直播详情（含片段行、弹幕分类 chips）
    await page.evaluate("location.hash='#/live'")
    await page.wait_for_timeout(700)
    # 会话列表默认仅看「活跃」，切到「全部」才能覆盖已下播 / 已停止的会话与片段操作按钮
    all_filter = page.locator('[data-action="live-filter-sessions"][data-value="all"]')
    if await all_filter.count():
        await all_filter.first.click()
        await page.wait_for_timeout(500)
    ses = page.locator('.session-row').last
    if await ses.count():
        await ses.click()
        await page.wait_for_timeout(700)
        merge(await page.evaluate(AUDIT_JS), 'live-detail')
        await page.keyboard.press('Escape')
        await page.wait_for_timeout(250)
    # 移动端更多面板
    if width <= 900:
        more = page.locator('#bn-more')
        if await more.count():
            await more.click()
            await page.wait_for_timeout(280)
            merge(await page.evaluate(AUDIT_JS), 'more-sheet')
    await ctx.close()
    return {'tag': tag, 'width': width, 'agg': agg, 'errors': errors, 'overflow': overflow}

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default=os.environ.get('STREAMVAULT_AUDIT_BASE', 'http://127.0.0.1:8012'))
    ap.add_argument('--password', default=os.environ.get('STREAMVAULT_AUDIT_PASSWORD', 'streamvault'))
    ap.add_argument('--chromium', default=os.environ.get('CHROMIUM_PATH') or ('/usr/local/bin/chromium' if os.path.exists('/usr/local/bin/chromium') else None))
    args = ap.parse_args()
    async with async_playwright() as p:
        launch_kwargs = {'args': ['--no-sandbox']}
        if args.chromium:
            launch_kwargs['executable_path'] = args.chromium
        browser = await p.chromium.launch(**launch_kwargs)
        results = []
        for w, h, tag in [(1440, 900, 'desktop'), (1024, 768, 'laptop'), (820, 1180, 'tablet'), (390, 844, 'mobile'), (360, 780, 'mobile-sm')]:
            results.append(await audit_viewport(browser, args.base.rstrip('/'), args.password, w, h, tag))
        await browser.close()
    failed = False
    for res in results:
        agg = res['agg']
        bad = {k: list(v.values()) for k, v in agg.items() if v}
        count = sum(len(v) for v in bad.values())
        print(f"[{res['tag']:<9}] {res['width']}px  issues={count}  overflow={res['overflow']}  pageerrors={res['errors']}")
        for k, items in bad.items():
            for it in items[:12]:
                print('   ', k, json.dumps(it, ensure_ascii=False))
        if count or res['errors'] or res['overflow']:
            failed = True
    print('RESULT', 'FAIL' if failed else 'PASS')
    sys.exit(1 if failed else 0)

if __name__ == '__main__':
    asyncio.run(main())
