"""Offline checks for matching Unicode names in Live accessibility snapshots."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from freefall.live import Resolver, match_ax

BUTTON = dict(role="AXButton", x=100, y=20, w=80, h=30)


def test_unicode_button_found_on_first_query_without_a_model():
    query = AsyncMock(return_value=[dict(BUTTON, label="保存为", x=10), dict(BUTTON, label="保存")])
    chooser = AsyncMock()
    chooser.decide.return_value = []
    resolver = Resolver(query, None, lambda: None, chooser=chooser)
    found = asyncio.run(resolver.find("保存", wait_s=0.05))
    assert found and (found.via, found.x, found.y) == ("ax", 140, 35)
    query.assert_awaited_once()
    chooser.decide.assert_not_awaited()


def test_mixed_script_waits_for_complete_name_and_uses_fresh_position():
    other = dict(BUTTON, title="导入 PDF")
    target = dict(BUTTON, title="导出 PDF", x=300)
    query = AsyncMock(side_effect=[[other], [other, target]])
    resolver = Resolver(query, None, lambda: None)
    found = asyncio.run(resolver.find("导出 PDF", wait_s=0.05))
    assert found and (found.via, found.x, found.y) == ("ax", 340, 35)
    assert query.await_count == 2


def test_unicode_title_ignores_disabled_duplicate():
    target = dict(BUTTON, title="저장")
    match = match_ax("저장", [dict(target, enabled=False, x=10), target])
    assert match and match[0] == target


@pytest.mark.parametrize(
    "candidates",
    [
        [dict(BUTTON, label="导出 PDF 副本")],
        [dict(BUTTON, label="导出 PDF"), dict(BUTTON, title="导出 PDF", x=300)],
        [dict(BUTTON, title="导出 PDF", enabled=False)],
        [dict(BUTTON, title="导出 PDF", w=0)],
        [dict(BUTTON, title="导出 PDF", h=0)],
        [dict(BUTTON, title="导出 PDF", role="AXStaticText")],
    ],
    ids=["prefix", "ambiguous", "disabled", "zero-width", "zero-height", "static-text"],
)
def test_mixed_script_never_matches_on_just_the_ascii_part(candidates):
    assert match_ax("导出 PDF", candidates) is None


def test_push_wakes_unicode_lookup_but_not_with_stale_coordinates(monkeypatch):
    from freefall.elements import ElementStore

    monkeypatch.setattr("freefall.live.resolve.AX_POLL_S", 30)

    async def run():
        store = ElementStore()
        target = dict(BUTTON, label="保存")
        query = AsyncMock(side_effect=[[], [dict(target, x=500)]])
        resolver = Resolver(query, None, lambda: None, elements=store)
        lookup = asyncio.create_task(resolver.find("保存", wait_s=30))
        await asyncio.sleep(0)
        store.receive(dict(table="a", frame_seq=1, frame=[800, 600], elements=[dict(target, n=1)]))
        result = await asyncio.wait_for(lookup, 2)
        assert result and result.x == 540 and query.await_count == 2

    asyncio.run(run())


def test_canonically_equivalent_label_and_target():
    target = dict(BUTTON, title="Cafe\u0301")
    assert match_ax("Café", [dict(BUTTON, title="Cafeteria"), target]) == (target, 1.0)


def test_disabled_control_not_offered_to_the_chooser():
    disabled = dict(BUTTON, title="保存", enabled=False)
    assert match_ax("Save", [dict(disabled, title="Save")]) is None
    chooser = AsyncMock()
    chooser.decide.return_value = []
    resolver = Resolver(AsyncMock(return_value=[disabled]), None, lambda: None, chooser=chooser)
    assert asyncio.run(resolver.find("保存", wait_s=0)) is None
    chooser.decide.assert_not_awaited()
