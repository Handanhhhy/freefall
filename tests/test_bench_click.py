"""Exercise scoring and the fixture without launching a browser."""

from copy import deepcopy

import pytest

from scripts import bench_click, report_click


def run_record():
    return dict(
        sha="abc",
        source_sha256="source",
        benchmark_sha256="bench",
        chrome="test",
        seed=1,
        rows=[
            dict(
                mode="ax-zh",
                index=i,
                goal="导出",
                layout=f"layout-{i}",
                clicked=pick,
                click_ms=ms,
                find_ms=duration,
                queries=1,
                observe_ms=2,
            )
            for i, (pick, ms, duration) in enumerate([("导出", 9, 5), ("导入", 30, 24), (None, None, 1500)])
        ],
    )


def test_matching_scenes_for_english_ax_and_pixels():
    for i in range(1, 20):
        assert bench_click.scene("ax-en", i, 1) == bench_click.scene("pixels", i, 1)


def test_wrong_and_missing_clicks_are_counted_but_excluded_from_click_latency():
    record = run_record()
    page = report_click.render(record, record)
    assert "<td>1 / 3</td><td>1</td><td>1</td><td>9.00</td><td>9.00</td><td>24.00</td>" in page


@pytest.mark.parametrize("field", ["goal", "layout", "index"])
def test_unpaired_scenes_are_rejected(field):
    before = run_record()
    after = deepcopy(before)
    after["rows"][0][field] = 10
    with pytest.raises(ValueError):
        report_click.render(before, after)


def test_different_benchmark_scripts_are_rejected():
    before = run_record()
    with pytest.raises(ValueError):
        report_click.render(before, dict(before, benchmark_sha256="different"))
