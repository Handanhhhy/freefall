"""Build a self-contained comparison of two matching offline Chrome click runs."""

import argparse
import json
import math
from html import escape
from pathlib import Path
from statistics import median
from string import Template

MODES = {"ax-en": "英文 AX", "ax-zh": "中文及混排 AX", "pixels": "截图模板"}
VERSIONS = ("原版", "改版")
PAGE = Template("""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Freefall · Chrome 点击对照</title>
<style>
*{box-sizing:border-box}
body{background:#f3f6f7;margin:0;color:#163145;font:15px/1.65 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1090px;margin:auto;padding:34px 20px 70px}
h1{font-size:clamp(24px,4vw,34px);margin:6px 0}h2{font-size:19px;margin:30px 0 10px}
b,summary{color:#007260}summary,select{cursor:pointer}
p,details{font-size:14px;color:#485f70;margin:9px 0}code{overflow-wrap:anywhere}
.box{overflow:auto;border:1px solid #d8e2e6;border-radius:12px;background:white}
table{border-collapse:separate;border-spacing:0;width:100%;white-space:nowrap;font-size:14px}
th,td{text-align:right;border-bottom:1px solid #e1e9ec;padding:11px 12px}
th{position:sticky;top:0;background:#e5edf1;color:#364e60;font-weight:550}
td:first-child,th:first-child{text-align:left}
tr[data-version="改版"]{background:#effaf6}
[data-status="误点"] td:nth-child(5),[data-status="未点"] td:nth-child(5){color:#a43c12;font-weight:600}
#log{max-height:64vh}form{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
select{font:inherit;color:inherit;padding:6px;border:1px solid #c8d8df;border-radius:6px;background:white}
output{color:#526777;font-size:14px}
@media(max-width:630px){main{padding:22px 12px}th,td{padding:9px 7px}table,form{font-size:13px}}
</style></head>
<body><main>
<b>FREEFALL　/　Chrome 离线实验</b>
<h1>按钮出现后，多久能点中？</h1>
<p>无头 Chrome，每版 $count 轮，随机种子 $seed。两版按组别、轮次、目标与布局指纹配对。所有时间均为毫秒，窄屏可横向滑动表格。</p>
<div class="box" tabindex="0"><table aria-label="各组表现"><thead><tr>
<th>组别</th><th>版本</th><th>命中 / 总数</th><th>误点</th><th>未点</th>
<th>点击 P50</th><th>点击 P95</th><th>查找 P50</th><th>查找 P95</th><th>AX 查询总数</th>
</tr></thead><tbody>$summary</tbody></table></div>
<p>点击时间从动画帧回调（rAF）插入按钮计到页面收到点击，仅统计命中。没有命中时显示 —。两版命中数差距较大时，应先比较误点、未点与全部轮次的查找耗时。
查找时间从收到显示通知到选定目标或放弃，包含误点与未点轮次。P50 为中位数，P95 取升序第 ⌈0.95 × 样本数⌉ 项。</p>
<p>两版分批运行，Chrome 负载和响应时间可能不同。AX 从 Chrome 的辅助功能树读取文字，用浏览器提供的边框确定坐标，调用 Freefall 本地查找器，保留默认 1.5 秒等待，不调用模型。观察时间累计每轮 AX 树和矩形查询耗时，截图组仅计 PNG 截图耗时。截图组只匹配固定字形，数据不代表通用视觉模型或语音控制性能。</p>
<details><summary>查看基准提交、源码指纹和 Chrome 版本</summary>$versions</details>
<h2>逐轮记录</h2>
<form>
<select aria-label="组别" name="mode"><option value="">全部组别</option>$options</select>
<select aria-label="版本" name="version"><option value="">两版</option><option>原版</option><option>改版</option></select>
<select aria-label="结果" name="status"><option value="">全部结果</option><option>命中</option><option>误点</option><option>未点</option></select>
<output aria-live="polite"></output>
</form>
<div class="box" id="log" tabindex="0"><table aria-label="逐轮记录"><thead><tr>
<th>组别</th><th>轮次</th><th>版本</th><th>目标</th><th>结果</th><th>实际点击</th>
<th>点击</th><th>查找</th><th>观察</th><th>AX 查询</th><th>布局指纹</th>
</tr></thead><tbody>$details</tbody></table></div>
<script>
const log = document.querySelector('#log')
const filters = Array.from(document.querySelectorAll('select'))
function update() {
  let visible = 0
  for (const row of log.querySelectorAll('tbody tr')) {
    row.hidden = filters.some(f => f.value && row.dataset[f.name] !== f.value)
    if (!row.hidden) visible++
  }
  log.scrollTop = 0
  document.querySelector('output').value = visible + ' 条记录'
}
document.querySelector('form').onchange = update
update()
</script>
</main></body></html>
""")


def index_rows(run):
    rows = {}
    for r in run["rows"]:
        key = r["mode"], r["index"]
        if key in rows or key[0] not in MODES or not r["goal"] or not r["layout"]:
            raise ValueError(f"duplicate or invalid sample: {key}")
        if (r["clicked"] is None) != (r["click_ms"] is None):
            raise ValueError(f"inconsistent click: {key}")
        rows[key] = r
    return rows


def ms(value):
    return "—" if value is None else f"{value:.2f}"


def cells(*values):
    return "".join(f"<td>{escape(str(v))}</td>" for v in values) + "</tr>"


def summarize(name, version, rows, pixels):
    hits = sorted(r["click_ms"] for r in rows if r["clicked"] == r["goal"])
    missed = sum(r["clicked"] is None for r in rows)
    counts = (f"{len(hits)} / {len(rows)}", len(rows) - len(hits) - missed, missed)
    p50 = ms(median(hits)) if hits else "—"
    p95 = ms(hits[math.ceil(0.95 * len(hits)) - 1]) if hits else "—"
    finds = sorted(r["find_ms"] for r in rows)
    queries = "—" if pixels else sum(r["queries"] for r in rows)
    return f'<tr data-version="{version}">' + cells(
        name, version, *counts, p50, p95, ms(median(finds)), ms(finds[math.ceil(0.95 * len(finds)) - 1]), queries
    )


def render(before, after):
    if before["benchmark_sha256"] != after["benchmark_sha256"]:
        raise ValueError("benchmark script mismatch")
    runs = [index_rows(run) for run in (before, after)]
    if before["seed"] != after["seed"] or not runs[0] or runs[0].keys() != runs[1].keys():
        raise ValueError("runs need the same seed and non-empty mode/index pairs")
    summary, details, versions, options = [], [], [], []
    for version, run in zip(VERSIONS, (before, after)):
        sha, digest, chrome = (escape(str(run[k])) for k in ("sha", "source_sha256", "chrome"))
        title = f"{version} · Chrome {chrome} · base HEAD <code>{sha}</code>"
        versions.append(f"<p>{title}<br>源码 SHA-256 <code>{digest}</code></p>")
    for mode, name in MODES.items():
        keys = sorted(k for k in runs[0] if k[0] == mode)
        if not keys:
            continue
        options.append(f'<option value="{mode}">{name}</option>')
        for version, data in zip(VERSIONS, runs):
            summary.append(summarize(name, version, [data[k] for k in keys], mode == "pixels"))
        for key in keys:
            if any(runs[0][key][field] != runs[1][key][field] for field in ("goal", "layout")):
                raise ValueError(f"goal or layout mismatch: {key}")
            for version, data in zip(VERSIONS, runs):
                r = data[key]
                clicked = r["clicked"]
                status = "未点" if clicked is None else "命中" if clicked == r["goal"] else "误点"
                tag = f'<tr data-mode="{mode}" data-version="{version}" data-status="{status}">'
                label = (name, key[1], version, r["goal"], status, clicked or "—")
                times = (ms(r["click_ms"]), ms(r["find_ms"]), ms(r["observe_ms"]))
                queries = r["queries"] if mode != "pixels" else "—"
                details.append(tag + cells(*label, *times, queries, r["layout"][:12]))
    return PAGE.substitute(
        count=len(runs[0]),
        seed=escape(str(before["seed"])),
        versions="".join(versions),
        summary="".join(summary),
        details="".join(details),
        options="".join(options),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() in (args.before.resolve(), args.after.resolve()):
        parser.error("output must differ from input files")
    try:
        page = render(*(json.loads(p.read_text(encoding="utf-8")) for p in (args.before, args.after)))
        args.output.write_text(page, encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
