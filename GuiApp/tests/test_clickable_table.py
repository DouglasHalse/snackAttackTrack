"""Tests for the ClickableTable widget API, buffering and error paths."""

import pytest

from widgets.clickableTable import (
    ClickableTable,
    ClickableTableEntry,
    ClickableTablePlainLabel,
    get_str_pixel_width,
)
from widgets.uiElements.labels import AutoScrollingLabel


def make_buffered_table(columns=None, column_examples=None):
    """Build a ClickableTable whose kv rules have not run yet."""
    table = ClickableTable(**{"__no_builder": True})
    table.columns = columns or ["Name", "Value"]
    table.columnExamples = column_examples
    return table


def complete_kv_post(table):
    """Apply the class rules and run the kv post hook manually."""
    table.apply_class_lang_rules(rule_children=[])
    table.on_kv_post(table)


def make_kv_posted_table(columns=None, column_examples=None):
    """Build a ClickableTable with its kv rules and kv post hook applied."""
    table = make_buffered_table(columns, column_examples)
    complete_kv_post(table)
    return table


def header_labels(table):
    """Return the header labels in their visual (left to right) order."""
    return list(reversed(table.ids["tableHeader"].children))


@pytest.mark.asyncio
async def test_setup_columns_without_examples_uses_equal_proportions(app_with_nothing):
    table = make_kv_posted_table(["Name", "Price", "Quantity"])

    assert table.columnProportions == pytest.approx([1 / 3, 1 / 3, 1 / 3])
    labels = header_labels(table)
    assert [label.text for label in labels] == ["Name", "Price", "Quantity"]
    for label in labels:
        assert label.size_hint_x == pytest.approx(1 / 3)


@pytest.mark.asyncio
async def test_setup_columns_with_examples_uses_content_proportions(app_with_nothing):
    columns = ["Name", "Value"]
    examples = ["Long name", "14.99%"]
    table = make_kv_posted_table(columns, examples)

    widths = [
        max(get_str_pixel_width(example), get_str_pixel_width(column))
        for column, example in zip(columns, examples)
    ]
    expected = [width / sum(widths) for width in widths]

    assert table.columnProportions == pytest.approx(expected)
    labels = header_labels(table)
    assert [label.text for label in labels] == columns
    for label, proportion in zip(labels, expected):
        assert label.size_hint_x == pytest.approx(proportion)


@pytest.mark.asyncio
async def test_add_entry_before_kv_post_is_buffered(app_with_nothing):
    table = make_buffered_table()

    table.addEntry(["Snack A", "10"], "snack-a")

    assert table.is_kv_posted is False
    assert table.entries_to_add_after_kv_post == [(["Snack A", "10"], "snack-a", True)]
    assert table.hasEntry("snack-a") is True
    assert table.hasEntry("missing") is False
    assert table.getEntries() == ["snack-a"]


@pytest.mark.asyncio
async def test_toggle_selected_before_kv_post_toggles(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")

    # Buffered entries default to selected, matching post-kv entries.
    table.toggleSelected("snack-a")

    assert table.entries_to_add_after_kv_post == [(["Snack A", "10"], "snack-a", False)]

    table.toggleSelected("snack-a")

    assert table.entries_to_add_after_kv_post == [(["Snack A", "10"], "snack-a", True)]


@pytest.mark.asyncio
async def test_toggle_selected_before_kv_post_with_explicit_state(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")

    table.toggleSelected("snack-a", selected=False)

    assert table.entries_to_add_after_kv_post == [(["Snack A", "10"], "snack-a", False)]


@pytest.mark.asyncio
async def test_toggle_selected_before_kv_post_unknown_identifier_raises(
    app_with_nothing,
):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")

    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.toggleSelected("missing")


@pytest.mark.asyncio
async def test_get_selected_entries_before_kv_post(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")

    assert table.getSelectedEntries() == ["snack-a"]
    assert table.getUnselectedEntries() == []

    table.toggleSelected("snack-a", selected=False)

    assert table.getSelectedEntries() == []
    assert table.getUnselectedEntries() == ["snack-a"]


@pytest.mark.asyncio
async def test_get_unselected_entries_before_kv_post(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")
    table.toggleSelected("snack-a", selected=False)

    assert table.getUnselectedEntries() == ["snack-a"]


@pytest.mark.asyncio
async def test_remove_entry_before_kv_post(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")
    table.addEntry(["Snack B", "20"], "snack-b")

    table.removeEntry("snack-a")
    assert table.getEntries() == ["snack-b"]
    assert table.hasEntry("snack-a") is False

    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.removeEntry("missing")


@pytest.mark.asyncio
async def test_update_entry_before_kv_post(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")
    table.toggleSelected("snack-a", selected=False)

    table.updateEntry("snack-a", ["Snack A updated", "12"])
    assert table.entries_to_add_after_kv_post == [
        (["Snack A updated", "12"], "snack-a", False)
    ]

    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.updateEntry("missing", ["Nothing", "0"])


@pytest.mark.asyncio
async def test_clear_entries_before_kv_post(app_with_nothing):
    table = make_buffered_table()
    table.addEntry(["Snack A", "10"], "snack-a")
    table.addEntry(["Snack B", "20"], "snack-b")

    table.clearEntries()

    assert table.entries_to_add_after_kv_post == []
    assert table.getEntries() == []
    assert table.hasEntry("snack-a") is False


@pytest.mark.asyncio
async def test_on_kv_post_flushes_buffered_entries(app_with_nothing):
    table = make_buffered_table(["Name", "Value"])
    table.addEntry(["Snack A", "10"], "snack-a")
    table.addEntry(["Snack B", "20"], "snack-b")
    table.toggleSelected("snack-b", selected=False)

    assert table.is_kv_posted is False
    complete_kv_post(table)

    assert table.is_kv_posted is True
    assert table.entries_to_add_after_kv_post == []
    assert table.getEntries() == ["snack-a", "snack-b"]
    assert table.getSelectedEntries() == ["snack-a"]
    assert table.getUnselectedEntries() == ["snack-b"]
    assert table.hasEntry("snack-a") is True
    assert [entry["entryContents"] for entry in table.ids["rw"].data] == [
        ["Snack A", "10"],
        ["Snack B", "20"],
    ]
    assert [entry["selected"] for entry in table.ids["rw"].data] == [True, False]
    assert table.columnProportions == pytest.approx([0.5, 0.5])
    assert [label.text for label in header_labels(table)] == ["Name", "Value"]


@pytest.mark.asyncio
async def test_entry_api_after_kv_post(app_with_nothing):
    table = make_kv_posted_table()
    table.addEntry(["Snack A", "10"], "snack-a")
    table.addEntry(["Snack B", "20"], "snack-b")

    assert table.is_kv_posted is True
    assert table.hasEntry("snack-a") is True
    assert table.hasEntry("missing") is False
    assert table.getEntries() == ["snack-a", "snack-b"]

    table.toggleSelected("snack-a")
    assert table.getSelectedEntries() == ["snack-b"]
    assert table.getUnselectedEntries() == ["snack-a"]

    table.updateEntry("snack-a", ["Snack A updated", "12"])
    assert table.ids["rw"].data[0]["entryContents"] == ["Snack A updated", "12"]

    table.removeEntry("snack-b")
    assert table.getEntries() == ["snack-a"]

    table.clearEntries()
    assert table.ids["rw"].data == []


@pytest.mark.asyncio
async def test_unknown_identifier_after_kv_post_raises(app_with_nothing):
    table = make_kv_posted_table()
    table.addEntry(["Snack A", "10"], "snack-a")

    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.toggleSelected("missing")
    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.removeEntry("missing")
    with pytest.raises(ValueError, match="Entry with identifier missing not found"):
        table.updateEntry("missing", ["Nothing", "0"])


@pytest.mark.asyncio
async def test_entry_press_forwards_identifier_to_table_handler(app_with_nothing):
    table = make_kv_posted_table()
    pressed = []
    table.onEntryPressed = pressed.append
    entry = ClickableTableEntry()
    entry.clickableTable = table
    entry.entryIdentifier = "snack-a"

    entry.onPress()

    assert pressed == ["snack-a"]


@pytest.mark.asyncio
async def test_entry_press_without_table_handler_is_noop(app_with_nothing):
    table = make_kv_posted_table()
    entry = ClickableTableEntry()
    entry.clickableTable = table
    entry.entryIdentifier = "snack-a"

    entry.onPress()

    assert table.onEntryPressed("snack-a") is None


@pytest.mark.asyncio
async def test_entry_uses_auto_scrolling_labels_without_plain_columns(app_with_nothing):
    table = make_kv_posted_table(["Snack name", "Quantity", "Price"])
    entry = ClickableTableEntry()
    entry.refresh_view_attrs(
        None,
        0,
        {
            "clickableTable": table,
            "entryContents": ["Banana", "10", "0.42"],
            "columnProportions": table.columnProportions,
            "entryIdentifier": 1,
            "selected": True,
        },
    )

    labels = list(reversed(entry.children))
    assert [label.text for label in labels] == ["Banana", "10", "0.42"]
    assert all(isinstance(label, AutoScrollingLabel) for label in labels)


@pytest.mark.asyncio
async def test_entry_uses_plain_labels_for_plain_columns(app_with_nothing):
    table = make_kv_posted_table(["Snack name", "Quantity", "Price"])
    table.plainColumns = [1, 2]
    entry = ClickableTableEntry()
    data = {
        "clickableTable": table,
        "entryContents": ["Banana", "10", "0.42"],
        "columnProportions": table.columnProportions,
        "entryIdentifier": 1,
        "selected": True,
    }
    entry.refresh_view_attrs(None, 0, data)

    labels = list(reversed(entry.children))
    assert isinstance(labels[0], AutoScrollingLabel)
    assert all(isinstance(label, ClickableTablePlainLabel) for label in labels[1:])
    assert [label.text for label in labels] == ["Banana", "10", "0.42"]

    data["entryContents"] = ["Apple", "7", "1.05"]
    entry.refresh_view_attrs(None, 0, data)
    assert list(reversed(entry.children)) == labels
    assert [label.text for label in labels] == ["Apple", "7", "1.05"]


@pytest.mark.asyncio
async def test_entry_is_visible_immediately_after_refresh(app_with_nothing):
    table = make_kv_posted_table(["Snack name", "Quantity", "Price"])
    entry = ClickableTableEntry()
    data = {
        "clickableTable": table,
        "entryContents": ["Banana", "10", "0.42"],
        "columnProportions": table.columnProportions,
        "entryIdentifier": 1,
        "selected": True,
    }

    entry.refresh_view_attrs(None, 0, data)
    assert entry.opacity == 1

    data["selected"] = False
    entry.refresh_view_attrs(None, 0, data)
    assert entry.opacity == 0.5
