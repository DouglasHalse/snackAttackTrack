"""Tests for the Wheel of Snacks gambling feature."""

# pylint: disable=protected-access,duplicate-code
import pytest
from kivy.core.window import Window
from kivy.graphics import Rectangle

from app_types import Credits, SnackData, TransactionType
from tests.helpers import wait_frames, wait_for, wait_for_screen
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.insufficientFundsPopup import InsufficientFundsPopup
from widgets.popups.noPaymentMethodPopup import NoPaymentMethodPopup
from widgets.settingsManager import SettingName
from widgets.uiElements.WheelOfSnacksWidget import WheelWidget


async def login(app, card_id="555555555"):
    """Keep the session alive long enough and log in through the RFID reader."""
    app.screenManager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    app.screenManager.settingsManager.set_setting_value(
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0
    )

    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    await wait_for_screen(app.screenManager, "mainUserPage")


async def goto_wheel_screen(app):
    await login(app)
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")


async def wait_for_spin_to_finish(app, screen=None, timeout=15.0):
    screen = screen or app.screenManager.current_screen
    await wait_for(
        lambda: not screen.isSpinning,
        timeout=timeout,
        message="spin did not finish",
    )


def win_table_values(app):
    """Map snack id -> value column text of the current win table."""
    table = app.screenManager.current_screen.ids.win_table
    return {
        entry["entryIdentifier"]: entry["entryContents"][1]
        for entry in table.ids["rw"].data
    }


def win_table_selected(app):
    """List the snack ids currently selected in the win table."""
    table = app.screenManager.current_screen.ids.win_table
    return [
        entry["entryIdentifier"] for entry in table.ids["rw"].data if entry["selected"]
    ]


def gamble_transactions(app, patron_id=None):
    db = app.screenManager.database
    patron_id = patron_id or db.getPatronIdByCardId("555555555")
    return [
        transaction
        for transaction in db.getTransactions(patron_id)
        if transaction.transactionType == TransactionType.GAMBLE
    ]


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


def snack_ids_with_prefix(app, prefix):
    return [
        snack.snackId
        for snack in app.screenManager.database.getAllSnacks()
        if snack.snackName.startswith(prefix)
    ]


@pytest.mark.asyncio
async def test_value_percentages_keep_payback_ratio_after_spin(app_with_only_users):
    """Selected snacks must keep showing their payback ratio after a spin.

    Regression test: the win table was rebuilt after a spin with percentages
    relative to every snack in the store instead of the selected snacks, so an
    equal priced selection that showed 100% before the spin showed the store
    relative value afterwards.
    """
    app = app_with_only_users
    db = app.screenManager.database
    db.addCredits(userId=db.getPatronIdByCardId("555555555"), amount=Credits("100.00"))

    for i in range(3):
        db.addSnack(f"Cheap{i}", 10, f"imgCheap{i}", Credits("1.00"))
    for i in range(5):
        db.addSnack(f"Same{i}", 5, f"imgSame{i}", Credits("5.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen

    same_ids = snack_ids_with_prefix(app, "Same")
    cheap_ids = snack_ids_with_prefix(app, "Cheap")

    for snack_id in cheap_ids:
        screen.item_clicked(snack_id)
    await wait_frames(2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 5.00 credits"
    assert win_table_selected(app) == same_ids
    for snack_id in same_ids:
        assert values[snack_id] == "100.00%"
    for snack_id in cheap_ids:
        assert values[snack_id] == "N/A"

    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)
    await wait_frames(2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 5.00 credits"
    assert win_table_selected(app) == same_ids
    for snack_id in same_ids:
        assert values[snack_id] == "100.00%"
    for snack_id in cheap_ids:
        assert values[snack_id] == "N/A"


@pytest.mark.asyncio
async def test_value_percentages_track_spin_cost_after_spin(app_with_only_users):
    """Value percentages must be relative to the price of one spin.

    A snack worth the spin cost is 100%, a snack worth half of it is 50%, and
    unselected snacks have no value to gain.
    """
    app = app_with_only_users
    db = app.screenManager.database
    db.addCredits(userId=db.getPatronIdByCardId("555555555"), amount=Credits("100.00"))

    db.addSnack("Premium", 5, "imgPremium", Credits("10.00"))
    db.addSnack("Standard", 5, "imgStandard", Credits("5.00"))
    db.addSnack("Budget", 10, "imgBudget", Credits("1.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen

    premium_id = snack_ids_with_prefix(app, "Premium")[0]
    standard_id = snack_ids_with_prefix(app, "Standard")[0]
    budget_id = snack_ids_with_prefix(app, "Budget")[0]

    screen.item_clicked(budget_id)
    await wait_frames(2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 7.50 credits"
    assert values[premium_id] == "133.33%"
    assert values[standard_id] == "66.67%"
    assert values[budget_id] == "N/A"

    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)
    await wait_frames(2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 7.50 credits"
    assert win_table_selected(app) == [premium_id, standard_id]
    assert values[premium_id] == "133.33%"
    assert values[standard_id] == "66.67%"
    assert values[budget_id] == "N/A"


@pytest.mark.asyncio
async def test_gamble_option_blocked_with_fewer_than_two_snacks(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    await login(app)
    screen = app.screenManager.current_screen
    assert screen.ids.gambleOption.text == "Wheel of Snacks"

    for snacks_added in (0, 1):
        if snacks_added:
            db.addSnack("OnlySnack", 5, "imgOnly", Credits("5.00"))
        screen.ids.gambleOption.dispatch("on_release")
        await wait_for(
            lambda: find_popup(ErrorMessagePopup) is not None,
            message="error popup did not open",
        )
        popup = find_popup(ErrorMessagePopup)
        assert (
            popup.ids.errorMessagePopupLabel.text
            == "Need at least 2 snacks to spin the wheel"
        )
        assert app.screenManager.current == "mainUserPage"
        popup.dismiss(animation=False)
        await wait_for(lambda: find_popup(ErrorMessagePopup) is None)


@pytest.mark.asyncio
async def test_gamble_option_disabled_when_enable_gambling_false(app):
    app.screenManager.settingsManager.set_setting_value(
        SettingName.ENABLE_GAMBLING, False
    )
    await login(app)
    assert app.screenManager.current_screen.ids.gambleOption.disabled is True

    app.screenManager.settingsManager.set_setting_value(
        SettingName.ENABLE_GAMBLING, True
    )
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")

    assert app.screenManager.current_screen.ids.gambleOption.disabled is False


@pytest.mark.asyncio
async def test_main_user_back_button_returns_to_login(app):
    await login(app)
    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "loginScreen")


@pytest.mark.asyncio
async def test_wheel_screen_back_button_returns_to_main_user_page(app):
    await goto_wheel_screen(app)
    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")


@pytest.mark.asyncio
async def test_deselecting_all_snacks_disables_spin_and_shows_na(app):
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen

    for snack_id in list(win_table_values(app)):
        screen.item_clicked(snack_id)

    assert win_table_selected(app) == []
    assert all(value == "N/A" for value in win_table_values(app).values())
    assert screen.ids.cost_label.text == "Not enough snacks selected"
    assert screen.ids.spin_button.disabled is True


@pytest.mark.asyncio
async def test_item_click_ignored_while_spinning(app):
    snacks = {s.snackName: s for s in app.screenManager.database.getAllSnacks()}
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.item_clicked(snacks["Snack3"].snackId)
    selected_before = win_table_selected(app)
    assert len(selected_before) == 2

    screen.ids.spin_button.dispatch("on_release")
    assert screen.isSpinning is True
    screen.item_clicked(snacks["Snack3"].snackId)
    assert win_table_selected(app) == selected_before
    assert screen.ids.cost_label.text == "One spin costs: 11.00 credits"

    await wait_for_spin_to_finish(app, screen)
    assert set(win_table_selected(app)) == set(selected_before)


@pytest.mark.asyncio
async def test_spin_with_two_single_unit_snacks_removes_winner_and_returns_to_main(
    app_with_only_users,
):
    app = app_with_only_users
    db = app.screenManager.database
    db.addSnack("SingleA", 1, "imgA", Credits("5.00"))
    db.addSnack("SingleB", 1, "imgB", Credits("5.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    assert screen.ids.cost_label.text == "One spin costs: 5.00 credits"
    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)
    await wait_for_screen(app.screenManager, "mainUserPage")

    remaining = db.getAllSnacks()
    assert len(remaining) == 1
    assert remaining[0].quantity == 1
    assert app.screenManager.getCurrentPatron().totalCredits == Credits("6.00")

    gamble = gamble_transactions(app)
    assert len(gamble) == 1
    assert gamble[0].amountBeforeTransaction == Credits("11.00")
    assert gamble[0].amountAfterTransaction == Credits("6.00")
    assert len(gamble[0].transactionItems) == 1
    item = gamble[0].transactionItems[0]
    assert item.snackName != remaining[0].snackName
    assert item.quantity == 1
    assert screen.winPopup.ids.won_item_label.text == f"You won: \n{item.snackName}"


@pytest.mark.asyncio
async def test_spin_removes_single_unit_winner_and_preserves_unselected(
    app_with_only_users,
):
    app = app_with_only_users
    db = app.screenManager.database
    db.addSnack("UnitA", 1, "imgA", Credits("5.00"))
    db.addSnack("UnitB", 1, "imgB", Credits("5.00"))
    db.addSnack("KeepC", 3, "imgC", Credits("8.00"))
    snacks = {s.snackName: s for s in db.getAllSnacks()}

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.item_clicked(snacks["KeepC"].snackId)
    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)

    assert app.screenManager.current == "wheelOfSnacksScreen"
    gamble = gamble_transactions(app)
    assert len(gamble) == 1
    winner_name = gamble[0].transactionItems[0].snackName
    assert winner_name in ("UnitA", "UnitB")
    loser_name = "UnitB" if winner_name == "UnitA" else "UnitA"

    remaining = {s.snackName: s for s in db.getAllSnacks()}
    assert set(remaining) == {loser_name, "KeepC"}
    assert remaining[loser_name].quantity == 1
    assert remaining["KeepC"].quantity == 3
    assert app.screenManager.getCurrentPatron().totalCredits == Credits("6.00")

    assert win_table_selected(app) == [snacks[loser_name].snackId]
    assert win_table_values(app) == {
        snacks[loser_name].snackId: "100.00%",
        snacks["KeepC"].snackId: "N/A",
    }
    assert screen.ids.cost_label.text == "Not enough snacks selected"
    assert screen.ids.spin_button.disabled is True


@pytest.mark.asyncio
async def test_spin_updates_balance_inventory_transaction_and_popup(app):
    db = app.screenManager.database
    snacks = {s.snackName: s for s in db.getAllSnacks()}
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.item_clicked(snacks["Snack3"].snackId)
    assert screen.ids.cost_label.text == "One spin costs: 11.00 credits"

    screen.ids.spin_button.dispatch("on_release")
    assert screen.isSpinning is True
    assert screen.ids.spin_button.disabled is True
    assert screen.ids.header.ids.backButton.disabled is True
    assert screen.ids.header.ids.logoutButton.disabled is True

    await wait_for_spin_to_finish(app, screen)
    assert screen.ids.spin_button.disabled is False
    assert screen.ids.header.ids.backButton.disabled is False
    assert screen.ids.header.ids.logoutButton.disabled is False

    gamble = gamble_transactions(app)
    assert len(gamble) == 1
    assert gamble[0].amountBeforeTransaction == Credits("11.00")
    assert gamble[0].amountAfterTransaction == Credits("0.00")
    assert len(gamble[0].transactionItems) == 1
    item = gamble[0].transactionItems[0]
    assert item.snackName in ("Snack1", "Snack2")
    assert item.quantity == 1
    assert item.pricePerItem == snacks[item.snackName].pricePerItem

    assert app.screenManager.getCurrentPatron().totalCredits == Credits("0.00")
    remaining = {s.snackName: s for s in db.getAllSnacks()}
    assert set(remaining) == {"Snack1", "Snack2", "Snack3"}
    for name, snack in remaining.items():
        expected_quantity = snacks[name].quantity - (1 if name == item.snackName else 0)
        assert snack.quantity == expected_quantity

    assert screen.winPopup is not None
    assert screen.winPopup.ids.won_item_label.text == f"You won: \n{item.snackName}"
    emitter = screen.winPopup.ids.particle_emitter
    await wait_for(
        lambda: emitter.number_of_particles == 800,
        message="win popup particle burst did not start",
    )
    assert len(emitter.point_lifetimes) == 800
    assert set(win_table_selected(app)) == {
        snacks["Snack1"].snackId,
        snacks["Snack2"].snackId,
    }
    values = win_table_values(app)
    assert values[snacks["Snack1"].snackId] == "90.91%"
    assert values[snacks["Snack2"].snackId] == "109.09%"
    assert values[snacks["Snack3"].snackId] == "N/A"
    assert screen.ids.cost_label.text == "One spin costs: 11.00 credits"


@pytest.mark.asyncio
async def test_spin_with_exciting_gambling_disabled(app):
    db = app.screenManager.database
    app.screenManager.settingsManager.set_setting_value(
        SettingName.EXCITING_GAMBLING, False
    )
    snacks = {s.snackName: s for s in db.getAllSnacks()}
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.item_clicked(snacks["Snack3"].snackId)
    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)

    assert screen.isSpinning is False
    assert app.screenManager.getCurrentPatron().totalCredits == Credits("0.00")
    gamble = gamble_transactions(app)
    assert len(gamble) == 1
    assert gamble[0].amountBeforeTransaction == Credits("11.00")
    assert gamble[0].amountAfterTransaction == Credits("0.00")


@pytest.mark.asyncio
async def test_leaving_wheel_screen_stops_label_pan_animation(app):
    """Leaving the wheel screen stops the label pan animation and resets the pan."""
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    wheel_widget = screen.ids.wheel_widget
    assert wheel_widget.enable is True
    assert wheel_widget.label_pan_animation.have_properties_to_animate(wheel_widget)

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")

    assert wheel_widget.enable is False
    assert not wheel_widget.label_pan_animation.have_properties_to_animate(wheel_widget)
    assert wheel_widget.label_pan_position_scale == 0


@pytest.mark.asyncio
async def test_get_random_new_angle_without_excitement(app):
    wheel_widget = app.screenManager.get_screen("wheelOfSnacksScreen").ids.wheel_widget
    start_angle = wheel_widget.wheel_angle
    new_angle = wheel_widget.get_random_new_angle(exciting=False)
    assert start_angle + 8 * 360 <= new_angle <= start_angle + 9 * 360


@pytest.mark.asyncio
async def test_label_texture_cache_hit(app):
    wheel = app.screenManager.get_screen(
        "wheelOfSnacksScreen"
    ).ids.wheel_widget.ids.wheel
    wheel.clear_cache()
    first = wheel.get_label_texture("Snack", 20)
    assert wheel.get_label_texture("Snack", 20) is first
    assert wheel.get_label_texture("Snack", 24) is not first
    wheel.clear_cache()
    assert wheel.get_label_texture("Snack", 20) is not first


@pytest.mark.asyncio
async def test_slice_colors_fallback_and_no_adjacent_duplicates(app):
    wheel = app.screenManager.get_screen(
        "wheelOfSnacksScreen"
    ).ids.wheel_widget.ids.wheel
    assert len(wheel.get_slice_colors(1)) == 1
    for num_slices in range(2, 9):
        colors = wheel.get_slice_colors(num_slices)
        assert len(colors) == num_slices
        color_values = [
            tuple(round(channel, 6) for channel in color.rgba) for color in colors
        ]
        for index in range(num_slices):
            assert color_values[index] != color_values[(index + 1) % num_slices]


@pytest.mark.asyncio
async def test_create_wheel_long_label_overhang(app):
    wheel = WheelWidget(size=(200, 200), pos=(0, 0))
    snacks = [
        SnackData(1, "Extraordinarily Long Snack Name One", 1, "", Credits("5.00")),
        SnackData(2, "Extraordinarily Long Snack Name Two", 1, "", Credits("6.00")),
    ]
    wheel.create_wheel(snacks, label_pan_position_scale=0)
    wheel.create_wheel(snacks, label_pan_position_scale=1)
    wheel.create_wheel(snacks, label_pan_position_scale=1)
    assert len(wheel._saved_instruction_groups) == 2

    def label_x_positions(instruction_group):
        return [
            instruction.pos[0]
            for instruction in instruction_group.children
            if isinstance(instruction, Rectangle) and instruction.texture is not None
        ]

    groups = list(wheel._saved_instruction_groups.values())
    assert min(label_x_positions(groups[1])) < min(label_x_positions(groups[0]))


@pytest.mark.asyncio
async def test_on_wheel_angle_tilts_pointer_near_border(app):
    await goto_wheel_screen(app)
    await wait_frames(2)
    wheel_widget = app.screenManager.current_screen.ids.wheel_widget
    wheel_widget.set_snacks(app.screenManager.database.getAllSnacks()[:2])
    assert wheel_widget.sliceWidth == 180
    threshold = wheel_widget.width / 100
    assert threshold > 0
    pointer = wheel_widget.ids.pointer

    near_border = wheel_widget.sliceWidth - threshold / 2
    border_angle = near_border - wheel_widget.pointer_angle
    wheel_widget.on_wheel_angle(None, border_angle)
    assert wheel_widget.ids.wheel.angle == border_angle
    assert pointer.angle == pytest.approx(-10.0)

    mid_angle = wheel_widget.sliceWidth / 2 - wheel_widget.pointer_angle
    wheel_widget.on_wheel_angle(None, mid_angle)
    assert pointer.angle == 0


@pytest.mark.asyncio
async def test_angle_lookup_returns_none_without_snacks(app):
    wheel_widget = app.screenManager.get_screen("wheelOfSnacksScreen").ids.wheel_widget
    wheel_widget.set_snacks([])
    assert wheel_widget.sliceWidth == 360
    assert wheel_widget.get_current_snack_at_angle(0) is None
    assert wheel_widget.predict_snack_at_angle(0, 0) is None


@pytest.mark.asyncio
async def test_angle_lookup_prediction_matches_current_snack(app):
    wheel_widget = app.screenManager.get_screen("wheelOfSnacksScreen").ids.wheel_widget
    wheel_widget.set_snacks(app.screenManager.database.getAllSnacks())
    assert wheel_widget.sliceWidth == 120

    for total_rotation in (0, 60, 120, 179.99, 180, 240, 359.99, 360):
        predicted = wheel_widget.predict_snack_at_angle(
            read_angle=wheel_widget.pointer_angle, total_rotation=total_rotation
        )
        wheel_widget.wheel_angle = total_rotation
        current = wheel_widget.get_current_snack_at_angle(
            read_angle=wheel_widget.pointer_angle
        )
        assert predicted is current


@pytest.mark.asyncio
async def test_insufficient_funds_close_button_stays_on_wheel(app):
    db = app.screenManager.database
    await login(app, card_id="123456789")
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")
    screen = app.screenManager.current_screen
    selected_before = win_table_selected(app)
    assert len(selected_before) == 3
    patron_id = db.getPatronIdByCardId("123456789")
    assert db.getPatronData(patron_id).totalCredits == Credits("0.00")

    screen.ids.spin_button.dispatch("on_release")
    popup = screen.insufficient_funds_popup
    assert popup is not None
    popup.ids.closeButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert app.screenManager.current == "wheelOfSnacksScreen"
    assert screen.isSpinning is False
    assert win_table_selected(app) == selected_before
    assert db.getPatronData(patron_id).totalCredits == Credits("0.00")
    assert db.getTransactions(patron_id) == []


@pytest.mark.asyncio
async def test_insufficient_funds_popup_without_credits_needed(app):
    await login(app)
    screen_manager = app.screenManager
    popup = InsufficientFundsPopup(screen_manager=screen_manager, credits_needed=None)
    top_up_events = []
    popup.bind(on_top_up_pressed=lambda *args: top_up_events.append(True))
    popup.open()

    popup.on_top_up()
    await wait_for_screen(screen_manager, "topUpAmountScreen")
    assert top_up_events == [True]
    assert screen_manager.current_screen.ids.creditsToAdd.text == ""
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")


@pytest.mark.asyncio
async def test_wheel_top_up_detour_preserves_partial_selection(app):
    db = app.screenManager.database
    snacks = {s.snackName: s for s in db.getAllSnacks()}
    await login(app, card_id="123456789")
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")
    screen = app.screenManager.current_screen

    screen.item_clicked(snacks["Snack1"].snackId)
    expected_selection = {snacks["Snack2"].snackId, snacks["Snack3"].snackId}
    assert set(win_table_selected(app)) == expected_selection

    screen.ids.spin_button.dispatch("on_release")
    popup = screen.insufficient_funds_popup
    assert popup is not None
    assert popup.credits_needed == Credits("13.50")
    popup.ids.topUpButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpAmountScreen")
    assert app.screenManager.top_up_requestee == "wheelOfSnacksScreen"
    assert app.screenManager.current_screen.ids.creditsToAdd.text == "13.50"

    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")

    assert set(win_table_selected(app)) == expected_selection
    assert win_table_values(app) == {
        snacks["Snack1"].snackId: "N/A",
        snacks["Snack2"].snackId: "88.89%",
        snacks["Snack3"].snackId: "111.11%",
    }
    assert screen.ids.cost_label.text == "One spin costs: 13.50 credits"
    assert {
        snack.snackId for snack in screen.ids.wheel_widget.snacks
    } == expected_selection
    assert app.screenManager.getCurrentPatron().totalCredits == Credits("0.00")
    assert gamble_transactions(app, db.getPatronIdByCardId("123456789")) == []


@pytest.mark.asyncio
async def test_wheel_selection_survives_payment_setup_round_trip(app):
    screen_manager = app.screenManager
    snacks = {s.snackName: s for s in screen_manager.database.getAllSnacks()}
    screen_manager.settingsManager.set_setting_value(
        settingName=SettingName.PAYMENT_SWISH_NUMBER, value=""
    )
    await login(app, card_id="123456789")
    login_popup = screen_manager.no_payment_method_popup
    assert login_popup is not None
    login_popup.dismiss(animation=False)
    await wait_for(lambda: screen_manager.no_payment_method_popup is None)
    await wait_for(lambda: find_popup(NoPaymentMethodPopup) is None)

    screen_manager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(screen_manager, "wheelOfSnacksScreen")
    screen = screen_manager.current_screen

    screen.item_clicked(snacks["Snack1"].snackId)
    expected_selection = {snacks["Snack2"].snackId, snacks["Snack3"].snackId}
    assert set(win_table_selected(app)) == expected_selection

    screen.ids.spin_button.dispatch("on_release")
    popup = screen.insufficient_funds_popup
    assert popup is not None
    assert popup.credits_needed == Credits("13.50")
    popup.ids.topUpButton.dispatch("on_release")

    assert screen_manager.current == "wheelOfSnacksScreen"
    assert screen_manager.top_up_requestee is None
    payment_popup = screen_manager.no_payment_method_popup
    assert payment_popup is not None
    await wait_for(
        lambda: find_popup(NoPaymentMethodPopup) is payment_popup,
        message="payment popup was not attached to the window",
    )
    payment_popup.ids.setPaymentMethodButton.dispatch("on_release")
    await wait_for_screen(screen_manager, "editSystemSettingsScreen")

    settings_screen = screen_manager.get_screen("editSystemSettingsScreen")
    settings_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(screen_manager, "wheelOfSnacksScreen")

    assert set(win_table_selected(app)) == expected_selection
    assert screen.ids.cost_label.text == "One spin costs: 13.50 credits"
    assert {
        snack.snackId for snack in screen.ids.wheel_widget.snacks
    } == expected_selection


@pytest.mark.asyncio
async def test_gamble_statistics_labels_reflect_spin(app):
    db = app.screenManager.database
    snacks = {s.snackName: s for s in db.getAllSnacks()}
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.item_clicked(snacks["Snack3"].snackId)
    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app, screen)

    gamble = gamble_transactions(app)
    assert len(gamble) == 1
    wager = gamble[0].amountBeforeTransaction - gamble[0].amountAfterTransaction
    item = gamble[0].transactionItems[0]
    assert wager == Credits("11.00")

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.storeStatsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "storeStatsScreen")

    store_screen = app.screenManager.current_screen
    assert store_screen.ids.gambling_stats.stat_value_1 == f"{wager:.2f} credits"
    assert (
        store_screen.ids.gambling_stats.stat_value_2
        == f"{item.pricePerItem:.2f} credits"
    )
    assert store_screen.ids.sold_stats.stat_value_1 == "0 snacks"
    assert store_screen.ids.sold_stats.stat_value_2 == "0.00 credits"

    store_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.profileOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "profileScreen")
    app.screenManager.current_screen.ids.statisticsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "userStatisticsScreen")

    user_screen = app.screenManager.current_screen
    assert user_screen.ids.total_snacks_won.stat_value == "1"
    assert user_screen.ids.total_credits_spent.stat_value == f"{wager:.2f}"
    assert user_screen.ids.total_snacks_purchased.stat_value == "0"


@pytest.mark.asyncio
async def test_spin_button_ignored_while_spinning(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    db.addSnack("SpinA", 2, "imgA", Credits("5.00"))
    db.addSnack("SpinB", 2, "imgB", Credits("5.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    patron_id = db.getPatronIdByCardId("555555555")

    screen.ids.spin_button.dispatch("on_release")
    assert screen.isSpinning is True
    balance_after_spin = db.getPatronData(patron_id).totalCredits
    assert balance_after_spin == Credits("6.00")

    screen.ids.spin_button.dispatch("on_release")
    assert db.getPatronData(patron_id).totalCredits == balance_after_spin
    assert len(gamble_transactions(app)) == 1

    await wait_for_spin_to_finish(app, screen)
    assert len(gamble_transactions(app)) == 1


@pytest.mark.asyncio
async def test_duplicate_spin_tap_opens_single_insufficient_funds_popup(app):
    await login(app, card_id="123456789")
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")
    screen = app.screenManager.current_screen

    screen.ids.spin_button.dispatch("on_release")
    screen.ids.spin_button.dispatch("on_release")

    popups = [c for c in Window.children if isinstance(c, InsufficientFundsPopup)]
    assert popups == [screen.insufficient_funds_popup]

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
    await wait_for(
        lambda: not [
            c for c in Window.children if isinstance(c, InsufficientFundsPopup)
        ],
        message="insufficient funds popup was left open after leaving",
    )


@pytest.mark.asyncio
async def test_wheel_spin_without_enough_selected_snacks_does_not_latch_gate(
    app_with_only_users, monkeypatch
):
    app = app_with_only_users
    db = app.screenManager.database
    db.addSnack("SpinA", 2, "imgA", Credits("5.00"))
    db.addSnack("SpinB", 2, "imgB", Credits("5.00"))
    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    original_get_selected = screen.ids.win_table.getSelectedEntries
    selected_ids = []
    monkeypatch.setattr(
        screen.ids.win_table, "getSelectedEntries", lambda: list(selected_ids)
    )

    screen.onSpinButtonPressed()

    assert not screen.actions.is_active("spin")
    assert screen.isSpinning is False

    selected_ids.append(original_get_selected()[0])
    screen.onSpinButtonPressed()
    assert not screen.actions.is_active("spin")
    assert screen.isSpinning is False

    selected_ids.extend(original_get_selected()[:2])
    screen.onSpinButtonPressed()
    assert screen.isSpinning is True
    await wait_for_spin_to_finish(app, screen)


@pytest.mark.asyncio
async def test_wheel_spin_guard_resets_on_reentry(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    db.addSnack("SpinA", 2, "imgA", Credits("5.00"))
    db.addSnack("SpinB", 2, "imgB", Credits("5.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen
    screen.isSpinning = True
    app.screenManager.transitionToScreen("mainUserPage")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")

    assert screen.isSpinning is False
    screen.ids.spin_button.dispatch("on_release")
    assert screen.isSpinning is True
    await wait_for_spin_to_finish(app, screen)
