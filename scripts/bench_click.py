"""Offline click probe. Requires Chrome and playwright==1.66.0 in the dev environment.

Use a fresh output path on each run. No user profile, desktop input, credentials or model.
"""

import argparse
import asyncio
import hashlib
import json
import random
import subprocess
from io import BytesIO
from pathlib import Path
from time import perf_counter

from PIL import Image

from freefall.live import resolve

ROOT = Path(__file__).resolve().parents[1]
MODES = ("ax-en", "ax-zh", "pixels")
ZH = [
    ("保存", "保存为", "关闭"),
    ("继续", "继续编辑", "停止"),
    ("下一步", "上一步", "返回"),
    ("导出 PDF", "导入 PDF", "取消"),
    ("打开", "打开文件夹", "新建"),
]
PAGE = """
<style>
button { position:absolute; border:none; background:#eee; color:black;
         font:bold 24px Arial; height:64px; width:216px; appearance:none }
</style><body>
<script>
document.addEventListener('click', e => {
    window.record = [e.target.tagName === 'BUTTON' ? e.target.textContent : '<background>',
                     performance.now() - window.shown]
})
</script>"""
# The fixture signals a new frame, never a position. Judge by the browser's click event.
SHOW = """async ({buttons, delay}) => {
    document.body.replaceChildren()
    window.record = [null, null]
    await new Promise(done => setTimeout(done, delay))
    await new Promise(done => requestAnimationFrame(() => {
        for (const [name, x, y] of buttons) {
            const b = document.createElement('button')
            b.style.left = x+'px'
            b.style.top = y+'px'
            b.textContent = name
            document.body.append(b)
        }
        window.shown = performance.now()
        done()
    }))
}"""


def scene(mode, index, seed):
    rng = random.Random(f"{seed}/{index}")
    names = (
        list(ZH[(index - 1) % len(ZH)]) if mode == "ax-zh" else ["GO", *rng.sample(["No", "Back", "Stop", "Wait"], 2)]
    )
    goal = names[0]
    rng.shuffle(names)
    buttons = [(name, rng.randrange(20, 560), rng.randrange(15, 70) + i * 145) for i, name in enumerate(names)]
    return goal, dict(buttons=buttons, delay=rng.randint(20, 90))


async def ax_buttons(cdp):
    tree = await cdp.send("Accessibility.getFullAXTree")
    buttons = []
    for node in tree["nodes"]:
        if node["ignored"] or node["role"]["value"] != "button":
            continue
        box = await cdp.send("DOM.getBoxModel", {"backendNodeId": node["backendDOMNodeId"]})
        x, y, right, _, _, bottom, *_ = box["model"]["border"]
        disabled = any(p["name"] == "disabled" and p["value"]["value"] for p in node.get("properties", []))
        buttons.append(
            dict(
                role="AXButton", label=node["name"]["value"], enabled=not disabled, x=x, y=y, w=right - x, h=bottom - y
            )
        )
    return buttons


def glyphs(png):
    """One line of text per band in this fixture. Use only the rendered ink."""
    ink = Image.open(BytesIO(png)).convert("L").point(lambda v: 255 if v < 128 else 0)
    start = None
    for y, present in enumerate([*ink.getprojection()[1], 0]):
        if present and start is None:
            start = y
        if not present and start is not None:
            line = ink.crop((0, start, ink.width, y))
            left, _, right, _ = line.getbbox()
            yield line.crop((left, 0, right, line.height)), ((left + right) // 2, (start + y) // 2)
            start = None


async def run_trial(page, cdp, template, mode, index, seed):
    goal, layout = scene(mode, index, seed)
    await page.evaluate(SHOW, layout)
    start = perf_counter()
    queries = 0
    observed = 0.0

    async def query():
        nonlocal queries, observed
        queries += 1
        t = perf_counter()
        buttons = await ax_buttons(cdp)
        observed += perf_counter() - t
        return buttons

    if mode == "pixels":
        png = await page.screenshot()
        observed = perf_counter() - start
        points = [xy for glyph, xy in glyphs(png) if glyph == template]
        point = points[0] if len(points) == 1 else None
    else:
        resolver = resolve.Resolver(query, None, lambda: None)
        found = await resolver.find(goal)
        point = (found.x, found.y) if found else None

    find_ms = (perf_counter() - start) * 1000
    if point is not None:
        await page.mouse.click(*point)
    clicked, click_ms = await page.evaluate("window.record")
    return dict(
        mode=mode,
        index=index,
        goal=goal,
        layout=hashlib.sha256(json.dumps(layout).encode()).hexdigest(),
        clicked=clicked,
        click_ms=click_ms,
        find_ms=round(find_ms, 3),
        queries=queries,
        observe_ms=round(observed * 1000, 3),
    )


async def run(args):
    from playwright.async_api import async_playwright

    rows = []
    data = dict(
        sha=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        source_sha256=hashlib.sha256(Path(resolve.__file__).read_bytes()).hexdigest(),
        benchmark_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        seed=args.seed,
        rows=rows,
    )
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=True)
        data["chrome"] = browser.version
        page = await browser.new_page(viewport={"width": 800, "height": 450}, offline=True, device_scale_factor=1)
        await page.set_content(PAGE)
        await page.evaluate(SHOW, {"buttons": [["GO", 100, 30]], "delay": 0})
        ((template, _),) = glyphs(await page.screenshot())
        cdp = await page.context.new_cdp_session(page)
        await cdp.send("Accessibility.enable")
        await ax_buttons(cdp)
        for mode in MODES:
            for index in range(1, args.runs + 1):
                rows.append(await run_trial(page, cdp, template, mode, index, args.seed))
            print(mode, sum(r["clicked"] == r["goal"] for r in rows[-args.runs :]), "/", args.runs, flush=True)
        await browser.close()
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(data, out, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=100)
    parser.add_argument("--seed", type=int, default=271828)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    if args.runs < 1 or args.output.exists():
        parser.error("Supply a positive run count and a new output filename.")
    asyncio.run(run(args))
