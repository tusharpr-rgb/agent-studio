"""Browser verification with Playwright (uses the installed Edge/Chrome) and image comparison."""
import io
import os
import sys

VIEWPORTS = {"desktop": (1440, 900), "tablet": (820, 1180), "mobile": (390, 844)}

PAGE_CHECKS = """() => {
  const w = document.documentElement.clientWidth;
  const name = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
    (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\\s+/)[0] : '');
  return {
    horizontal_overflow: document.documentElement.scrollWidth > w + 1,
    elements_past_right_edge: [...document.querySelectorAll('body *')]
      .filter(e => e.getBoundingClientRect().right > w + 1).slice(0, 8).map(name),
    broken_images: [...document.images].filter(i => i.complete && !i.naturalWidth).map(i => i.getAttribute('src')),
  };
}"""


async def check(url, viewports=("desktop", "tablet", "mobile"), actions=None, size=None):
    """Load url, run optional actions, return per-viewport report and PNG bytes."""
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only http(s) URLs can be opened.")
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        opts = {}
        if os.environ.get("AGENT_BROWSER_PATH"):
            opts["executable_path"] = os.environ["AGENT_BROWSER_PATH"]
        elif sys.platform == "win32":
            opts["channel"] = "msedge"
        browser = await pw.chromium.launch(headless=True, **opts)
        results = []
        try:
            for vp in ([None] if size else viewports):
                width, height = size or VIEWPORTS[vp]
                page = await browser.new_page(viewport={"width": width, "height": height})
                errors = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.on("requestfailed", lambda r: errors.append(f"request failed: {r.url.split('?')[0]}"))
                await page.goto(url, wait_until="load", timeout=30000)
                await page.wait_for_timeout(600)
                for a in actions or []:
                    if a["type"] == "click":
                        await page.click(a["selector"], timeout=8000)
                    elif a["type"] == "fill":
                        await page.fill(a["selector"], a.get("value", ""), timeout=8000)
                    elif a["type"] == "goto":
                        await page.goto(a["value"], timeout=30000)
                    await page.wait_for_timeout(400)
                report = await page.evaluate(PAGE_CHECKS)
                text = (await page.inner_text("body"))[:1500]
                png = await page.screenshot(full_page=not size)
                results.append({"viewport": vp or f"{width}x{height}", "console_errors": errors[:15],
                                "visible_text": text, **report, "png": png})
                await page.close()
        finally:
            await browser.close()
        return results


def compare(reference: bytes, actual: bytes):
    """Return (percent of pixels that differ, side-by-side PNG: reference | result | differences)."""
    from PIL import Image, ImageChops, ImageDraw
    ref = Image.open(io.BytesIO(reference)).convert("RGB")
    got = Image.open(io.BytesIO(actual)).convert("RGB").resize(ref.size)
    mask = ImageChops.difference(ref, got).convert("L").point(lambda v: 255 if v > 30 else 0)
    percent = round(100 * mask.histogram()[255] / (ref.width * ref.height), 1)
    marked = got.copy()
    marked.paste(Image.new("RGB", ref.size, (255, 0, 90)), mask=mask)
    sheet = Image.new("RGB", (ref.width * 3 + 20, ref.height + 24), "white")
    draw = ImageDraw.Draw(sheet)
    for i, (label, img) in enumerate([("REFERENCE", ref), ("RESULT", got), ("DIFFERENCE", marked)]):
        x = i * (ref.width + 10)
        draw.text((x + 4, 6), label, fill="black")
        sheet.paste(img, (x, 24))
    sheet.thumbnail((2200, 2200))
    out = io.BytesIO()
    sheet.save(out, "PNG")
    return percent, out.getvalue()
