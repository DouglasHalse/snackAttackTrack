import kivy.core.text
from kivy.clock import Clock
from kivy.properties import BooleanProperty
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.recycleview.views import RecycleDataViewBehavior
from widgets.uiElements.buttons import ClickableBoxLayout
from widgets.uiElements.labels import AutoScrollingLabel


def get_str_pixel_width(string: str, **kwargs) -> int:
    return kivy.core.text.Label(**kwargs).get_extents(string)[0]


class ClickableTableColumnLabel(Label):
    def __init__(self, columnName: str, **kwargs):
        super().__init__(**kwargs)
        self.text = columnName


class ClickableTablePlainLabel(Label):
    pass


class ClickableTableEntry(RecycleDataViewBehavior, ClickableBoxLayout):
    clickableTable = None
    entryContents = None
    columnProportions = None
    entryIdentifier = None
    selected = BooleanProperty(True)
    index = None

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.opacity = 1

    def refresh_view_attrs(self, rv, index, data):
        self.clickableTable = data["clickableTable"]
        self.entryContents = data["entryContents"]
        self.columnProportions = data["columnProportions"]
        self.entryIdentifier = data["entryIdentifier"]
        self.selected = data["selected"]
        self.index = index

        plainColumns = getattr(self.clickableTable, "plainColumns", None) or []
        # If the entry has children, then we can reuse them
        if len(self.children) == len(self.entryContents):
            reversedContents = list(reversed(self.entryContents))
            reversedColumnProportions = list(reversed(self.columnProportions))
            for child, columnText, columnProportion in zip(
                self.children, reversedContents, reversedColumnProportions
            ):
                child.text = columnText
                child.size_hint_x = columnProportion
                if hasattr(child, "initLabelWidth"):
                    # Schedule the label width initialization to run in the next frame
                    Clock.schedule_once(child.initLabelWidth, 0)
        else:
            self.clear_widgets()
            for columnIndex, (columnText, columnProportion) in enumerate(
                zip(self.entryContents, self.columnProportions)
            ):
                if columnIndex in plainColumns:
                    label = ClickableTablePlainLabel(
                        text=columnText,
                        size_hint_x=columnProportion,
                    )
                else:
                    label = AutoScrollingLabel(
                        text=columnText,
                        size_hint_x=columnProportion,
                    )
                self.add_widget(label)

        # Work around to reset the opacity of the entry when it is refreashed
        # to avoid the entry being visible outside of table
        # TODO: Find a better solution for this in #311
        self.opacity = 0
        Clock.schedule_once(
            lambda dt: setattr(self, "opacity", 1 if self.selected else 0.5), 0
        )

        super().refresh_view_attrs(rv, index, data)

    def onPress(self, *largs):
        """Forward the pressed entry identifier to the table's onEntryPressed handler."""
        self.clickableTable.onEntryPressed(self.entryIdentifier)

    def on_selected(self, instance, value):
        self.opacity = 1 if value else 0.5


class ClickableTable(GridLayout):
    """
    A table that can have clickable entries

    Entry presses call ``self.onEntryPressed(entryIdentifier)``. Screens that
    react to row taps bind that handler in kv (``onEntryPressed: root.handler``)
    or assign a callable to the instance; the handler receives the
    entryIdentifier assigned when the entry was added with addEntry. The
    handler is optional: the default implementation ignores the press, so
    read-only tables can leave it unbound.

    columns: list[str]
        The column names of the table
    plainColumns: list[int]
        Zero-based column indices rendered as plain labels instead of
        AutoScrollingLabel cells. Columns whose contents always fit should be
        listed here; the default (empty) keeps every cell scrolling.
    """

    columns = None
    columnExamples = None
    plainColumns = None

    def __init__(
        self,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.columnProportions = []
        self.is_kv_posted = False
        self.entries_to_add_after_kv_post = []

    def _setup_columns(self):
        if self.columnExamples:
            assert len(self.columns) == len(self.columnExamples)
            columnExampleWidths = []
            for columnExample, columnName in zip(self.columnExamples, self.columns):
                widestContent = max(
                    get_str_pixel_width(columnExample), get_str_pixel_width(columnName)
                )
                columnExampleWidths.append(widestContent)

            columnWidthSum = sum(columnExampleWidths)
            self.columnProportions = [i / columnWidthSum for i in columnExampleWidths]

        else:
            self.columnProportions = [
                1 / len(self.columns) for _ in range(len(self.columns))
            ]

        for columnName, columnProportion in zip(self.columns, self.columnProportions):
            self.ids["tableHeader"].add_widget(
                ClickableTableColumnLabel(
                    columnName=columnName, size_hint_x=columnProportion
                )
            )

    def on_kv_post(self, base_widget):
        self.is_kv_posted = True

        self._setup_columns()

        for (
            entryContents,
            entryIdentifier,
            selected,
        ) in self.entries_to_add_after_kv_post:
            self._appendEntry(entryContents, entryIdentifier, selected)
        self.entries_to_add_after_kv_post = []
        return super().on_kv_post(base_widget)

    def addEntry(self, entryContents: list[str], entryIdentifier):
        """
        Add an entry to the table

        entryContents: list[str]
            The contents of the row
        entryIdentifier: any
            The identifier of the row that will be passed to the onEntryPressed handler when the entry is pressed

        This function schedules the addition of the entry to the table data
        to ensure that it is added after the table has been initialized
        """
        if not self.is_kv_posted:
            self.entries_to_add_after_kv_post.append(
                (entryContents, entryIdentifier, True)
            )
            return

        self._appendEntry(entryContents, entryIdentifier, True)

    def _appendEntry(self, entryContents, entryIdentifier, selected):
        self.ids["rw"].data.append(
            {
                "clickableTable": self,
                "entryContents": entryContents,
                "columnProportions": self.columnProportions,
                "entryIdentifier": entryIdentifier,
                "selected": selected,
            }
        )

    def hasEntry(self, entryIdentifier):
        """
        Check if an entry with the given entryIdentifier exists in the table

        entryIdentifier: any
            The identifier of the entry to check
        """

        if not self.is_kv_posted:
            return any(
                entryIdentifier == eid
                for _, eid, _ in self.entries_to_add_after_kv_post
            )

        for entry in self.ids["rw"].data:
            if entry["entryIdentifier"] == entryIdentifier:
                return True
        return False

    def getEntries(self):
        """
        Get a list of all entries in the table

        Returns: list[entryIdentifier]
            A list of all entryIdentifiers of the entries in the table
        """
        if not self.is_kv_posted:
            return [eid for _, eid, _ in self.entries_to_add_after_kv_post]

        return [entry["entryIdentifier"] for entry in self.ids["rw"].data]

    def toggleSelected(self, entryIdentifier, selected=None):
        """
        Toggle the selected state of an entry in the table

        entryIdentifier: any
            The identifier of the entry to toggle
        selected: bool or None
            The new selected state of the entry. If None, the selected state will be toggled
        """
        if not self.is_kv_posted:
            for i, (entryContents, eid, currentSelected) in enumerate(
                self.entries_to_add_after_kv_post
            ):
                if eid == entryIdentifier:
                    newSelected = not currentSelected if selected is None else selected
                    self.entries_to_add_after_kv_post[i] = (
                        entryContents,
                        eid,
                        newSelected,
                    )
                    return
            raise ValueError(f"Entry with identifier {entryIdentifier} not found")

        for entry in self.ids["rw"].data:
            if entry["entryIdentifier"] == entryIdentifier:
                currentSelected = entry.get("selected", False)
                entry["selected"] = (
                    not currentSelected if selected is None else selected
                )
                self.ids["rw"].refresh_from_data()
                return
        raise ValueError(f"Entry with identifier {entryIdentifier} not found")

    def getSelectedEntries(self):
        """
        Get a list of all selected entries in the table

        Returns: list[entryIdentifier]
            A list of all entryIdentifiers of the selected entries in the table
        """
        if not self.is_kv_posted:
            return [
                eid
                for _, eid, selected in self.entries_to_add_after_kv_post
                if selected
            ]

        return [
            entry["entryIdentifier"]
            for entry in self.ids["rw"].data
            if entry.get("selected", False)
        ]

    def getUnselectedEntries(self):
        """
        Get a list of all unselected entries in the table

        Returns: list[entryIdentifier]
            A list of all entryIdentifiers of the unselected entries in the table
        """
        if not self.is_kv_posted:
            return [
                eid
                for _, eid, selected in self.entries_to_add_after_kv_post
                if not selected
            ]

        return [
            entry["entryIdentifier"]
            for entry in self.ids["rw"].data
            if not entry.get("selected", False)
        ]

    def removeEntry(self, entryIdentifier):
        """
        Remove an entry from the table

        entryIdentifier: any
            The identifier of the entry to remove
        """
        if not self.is_kv_posted:
            for i, (_, eid, _) in enumerate(self.entries_to_add_after_kv_post):
                if eid == entryIdentifier:
                    del self.entries_to_add_after_kv_post[i]
                    return
            raise ValueError(f"Entry with identifier {entryIdentifier} not found")

        for entry in self.ids["rw"].data:
            if entry["entryIdentifier"] == entryIdentifier:
                self.ids["rw"].data.remove(entry)
                return
        raise ValueError(f"Entry with identifier {entryIdentifier} not found")

    def updateEntry(self, entryIdentifier, newEntryContents: list[str]):
        """
        Update the contents of an entry in the table

        entryIdentifier: any
            The identifier of the entry to update
        newEntryContents: list[str]
            The new contents of the row
        """

        if not self.is_kv_posted:
            for i, (_, eid, selected) in enumerate(self.entries_to_add_after_kv_post):
                if eid == entryIdentifier:
                    self.entries_to_add_after_kv_post[i] = (
                        newEntryContents,
                        entryIdentifier,
                        selected,
                    )
                    return
            raise ValueError(f"Entry with identifier {entryIdentifier} not found")

        for entry in self.ids["rw"].data:
            if entry["entryIdentifier"] == entryIdentifier:
                entry["entryContents"] = newEntryContents
                self.ids["rw"].refresh_from_data()
                return
        raise ValueError(f"Entry with identifier {entryIdentifier} not found")

    def clearEntries(self):
        """
        Clear all entries from the table
        """
        if not self.is_kv_posted:
            self.entries_to_add_after_kv_post = []
            return

        self.ids["rw"].data = []

        # Scroll back to the top when cleared
        self.ids["rw"].scroll_y = 1.0

    def onEntryPressed(self, entryIdentifier):
        """Default no-op handler for entry presses.

        Leaving ``onEntryPressed`` unbound makes the table read-only. Bind or
        assign a callable that takes the pressed entry's ``entryIdentifier``
        to react to row taps.
        """
