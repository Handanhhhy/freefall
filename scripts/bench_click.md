# Chrome click benchmark

Compare two builds of the Live target resolver without a model, network requests from the test page, a logged-in profile or desktop input. Use the same Chrome, Python environment, harness and seed for both builds. The Chrome driver is optional for development.

With the editable project and its dev dependencies installed, run the first command once. Start with the benchmark-only commit or the version you want to measure first.

```sh
uv pip install --python .venv/bin/python playwright==1.66.0
mkdir -p runs
.venv/bin/python scripts/bench_click.py --seed 271828 --runs 100 -o runs/before.json
# After changing the resolver, run the same harness again.
.venv/bin/python scripts/bench_click.py --seed 271828 --runs 100 -o runs/after.json
.venv/bin/python scripts/report_click.py runs/before.json runs/after.json -o runs/clicks.html
```

Use a fresh JSON filename for each run. The report is self-contained. It checks the benchmark script hash, seed, sample IDs, targets and layout hashes. The JSON records HEAD and the hash of the loaded resolver source so an uncommitted build can be distinguished from its base.

- **ax-en** looks for GO. **ax-zh** cycles through five Chinese and mixed-script labels, including 导出 PDF beside 导入 PDF. Chrome supplies the accessibility names and box geometry. Freefall resolves the instruction with its usual retry policy. The fixture dispatches the click only inside the isolated test page.
- **pixels** uses the English layouts. An isolated render supplies a GO glyph template. The matcher sees only the PNG and template, and clicks only a unique match. This measures a fixed font and one button per horizontal band. It cannot estimate general visual reasoning speed.
- The page schedules a random delay and inserts the buttons on an animation frame. The runner gets a ready signal without coordinates. The click clock runs from insertion to the page's click event, before any result is read. This excludes detection of an unknown change, display scanout, speech, planning, the native macOS AX bridge and action safety checks.
- Compare misses and wrong clicks first. Click percentiles include only hits. Find times include all attempts and measured observation time, including retries. A fast click on the wrong button is an error. No target, duplicate targets and delayed updates have separate offline regression tests.

Run the focused checks with `.venv/bin/python -m pytest tests/test_bench_click.py tests/test_live_unicode.py tests/test_live.py tests/test_live_burst.py tests/test_transient_targets.py`.
