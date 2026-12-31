# Shows each bee swap and tracks completed steps.
# Показывает порядок перестановок пчёл и отмечает выполненные шаги.
from concurrent.futures import ThreadPoolExecutor
from sqlite3 import Error
from threading import Event

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QPlainTextEdit

from .hive import HiveMap, quest_warning
from .matches import fits, quest_conflicts
from .planner import MODES, active_layouts, compare_hives, cost_text, find_plans, recalculate
from .widgets import Button, Dialog, choice, label, message, panel, row, scroll


def comparison(parent, store, hive):
    dialog = Dialog(parent, "Compare Hives", 600)
    lines = compare_hives(store.PROFILE, hive, store.CATALOG)
    details = QPlainTextEdit()
    details.setReadOnly(True)
    details.setPlainText("\n".join(lines))
    dialog.BOX.addWidget(details)
    dialog.BOX.addWidget(Button("Close", dialog.accept))
    dialog.resize(690, 520)
    dialog.exec()


def run_search(window, key, mode, required):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    dialog = Dialog(window, "Finding Swap Plans", 450)
    progress = label("Checking bees and eligible layouts…", "muted")
    dialog.BOX.addWidget(progress)
    dialog.BOX.addWidget(Button("Cancel", dialog.reject))
    cancelled = Event()
    counts = [0, 0]

    def report(checked, options):
        counts[:] = checked, options

    worker = ThreadPoolExecutor(max_workers=1)
    future = worker.submit(find_plans, profile, catalog, key, mode, required, cancelled, report)

    def refresh():
        progress.setText(f"Assignments checked   {counts[0]:,}     Plans   {counts[1]}")
        if future.done():
            dialog.accept()

    timer = QTimer(dialog)
    timer.timeout.connect(refresh)
    timer.start(75)
    accepted = dialog.exec()
    timer.stop()
    cancelled.set()
    worker.shutdown(wait=False, cancel_futures=True)
    if accepted:
        return future.result()


def find_best(window, key=None, previous=None):
    store = window.STORE
    profile, catalog = store.PROFILE, store.CATALOG
    expected = store.ID, store.VERSION
    key = key or window.COMBO
    dialog = Dialog(window, "Find Best Plan", 540)
    dialog.BOX.addWidget(label(catalog.combos[key].name, "heading"))
    mode = choice(MODES, previous.mode if previous else MODES[0])
    dialog.BOX.addWidget(mode)
    explanation = label("", "muted", True)
    dialog.BOX.addWidget(explanation)
    goals = [(q, g) for q, g in profile.pending_goals() if g.combo and g.discovery]
    quests = choice([f"{q.npc} · {q.name} · {catalog.combos[g.combo].name}" for q, g in goals])
    quests.setCurrentIndex(next((n for n, (_, g) in enumerate(goals) if g.combo == key), 0))
    dialog.BOX.addWidget(quests)
    dialog.BOX.addWidget(label("Required active combos", "heading"))
    checks = {}
    active = [k for k, state in profile.combos.items() if state.active]
    if active:
        choices = scroll(dialog.BOX)
        for k in active:
            check = QCheckBox(catalog.combos[k].name)
            check.setChecked(bool(previous and k in previous.required))
            choices.addWidget(check)
            checks[k] = check
        choices.addStretch()
    else:
        dialog.BOX.addWidget(label("No active layouts confirmed.", "muted"))

    def explain():
        current = mode.currentText()
        quests.setVisible(current == "Discover for Quest" and bool(goals))
        hints = {
            "My Bees Only": "Use the bees you own. Fixed positions and checked layouts stay in place.",
            "Discover for Quest": "Choose an unfinished objective. Swaps never mark a quest complete."
                                  if goals else "No unfinished objectives are linked to combos.",
            "Keep Active Combos": "Reserve every confirmed active layout throughout the plan.",
            "Match Rune": "Find any combo with the same shape and orientation as the selected layout."
        }
        explanation.setText(hints[current])
        for check in checks.values():
            if current == "Keep Active Combos":
                check.setProperty("chosen", check.isChecked())
                check.setChecked(True)
                check.setEnabled(False)
            elif not check.isEnabled():
                check.setChecked(check.property("chosen"))
                check.setEnabled(True)

    def validate():
        if mode.currentText() == "Discover for Quest" and not goals:
            raise ValueError("Link a combo to an unfinished quest first.")

    mode.currentTextChanged.connect(explain)
    explain()
    dialog.actions("Find Plans", validate)
    if checks:
        dialog.resize(570, 475)
    if not dialog.exec():
        return
    if mode.currentText() == "Discover for Quest":
        key = goals[quests.currentIndex()][1].combo
    required = tuple(k for k, box in checks.items() if box.isChecked())
    result = run_search(window, key, mode.currentText(), required)
    if not result:
        return
    if expected != (store.ID, store.VERSION):
        message(window, "Profile Changed", "Search again using the current profile.")
        return
    if not result.options:
        missing = Dialog(window, "Search incomplete" if result.incomplete else "Missing Requirements", 550)
        lines = scroll(missing.BOX)
        for text in result.missing:
            lines.addWidget(label(text, "gold", True))
        lines.addWidget(label("Check unknown properties in the hive. Only confirmed bees can be swapped.", "muted", True))
        lines.addStretch()
        missing.BOX.addWidget(Button("Close", missing.accept))
        missing.resize(600, 370)
        missing.exec()
        return
    review(window, result, expected)


def review(window, result, expected):
    store = window.STORE
    profile, catalog = store.PROFILE, store.CATALOG
    dialog = Dialog(window, "Best plan found" if result.incomplete else "Swap Plans", 820)
    picker = choice([f"Plan {i}    ·    {catalog.combos[o.plan.target].name}    ·    {len(o.plan.steps)} swaps"
                     f"    ·    {len(o.lost)} active layouts broken" for i, o in enumerate(result.options, 1)])
    dialog.BOX.addWidget(picker)
    body = row(dialog.BOX)
    board = panel(body, "Planned hive", 4)
    canvas = HiveMap(profile.hive, profile.levels, None, catalog=catalog)
    canvas.setEnabled(False)
    board.addWidget(canvas, 1)
    info = panel(body, "Impact", 5)
    details = scroll(info)
    summary = label("", "", True)
    warning = label("", "gold", True)
    details.addWidget(summary)
    details.addWidget(warning)
    details.addStretch()

    def current():
        return result.options[picker.currentIndex()]

    def names(keys):
        return ", ".join(catalog.combos[k].name for k in sorted(keys)) or "None"

    def show():
        option = current()
        plan = option.plan
        canvas.HIVE = plan.at(len(plan.steps))
        canvas.HIGHLIGHTS = plan.positions
        canvas.viewport().update()
        lines = [cost_text(len(plan.steps), profile.swappers),
                 "Required   ·   " + names(plan.required),
                 "Additional matches   ·   " + names(option.added)]
        notes = []
        if result.incomplete:
            notes.append("Search time reached. A better plan may exist.")
        if option.lost:
            notes.append("Active layouts broken during swaps   ·   " + names(option.lost))
        if option.conflicts:
            notes.append("Shared bees   ·   " + names(option.conflicts) + ". Confirm the active layout in game.")
        affected = {plan.target, *option.lost, *option.conflicts, *option.added}
        for quest, goal in profile.pending_goals():
            if goal.combo in affected:
                lines.append(f"{quest.npc} · {quest.name} · {goal.title} · {goal.remaining}")
        if not plan.steps:
            notes.append("Already matches. Verify activation in game.")
        if profile.swappers is not None and profile.swappers < len(plan.steps):
            notes.append("Not enough Slot-Swappers. Update your stock in Settings.")
        summary.setText("\n\n".join(lines))
        warning.setText("\n\n".join(notes))
        start.setText("View Steps" if plan.steps else "View Combo")
        start.setEnabled(profile.swappers is None or profile.swappers >= len(plan.steps))

    def begin():
        if not current().plan.steps or save_plan(dialog, store, current().plan, expected):
            dialog.accept()

    buttons = row(dialog.BOX)
    buttons.addWidget(Button("Compare", lambda: comparison(dialog, store, canvas.HIVE)))
    buttons.addStretch()
    buttons.addWidget(Button("Close", dialog.reject))
    start = Button("View Steps", begin, True)
    buttons.addWidget(start)
    picker.currentIndexChanged.connect(show)
    show()
    dialog.resize(880, 570)
    if dialog.exec():
        window.COMBO = current().plan.target
        window.COMBO_POSITIONS = current().plan.positions
        if current().plan.steps:
            steps(window)
        else:
            window.open_page(2)


def save_plan(parent, store, plan, expected):
    old, _ = store.plan()
    if old and not message(parent, "Replace Saved Plan", "Replace the previous instructions, including the return path?", "Replace"):
        return False
    try:
        store.keep_plan(plan, expected)
    except (ValueError, Error) as error:
        message(parent, "Cannot Start Plan", str(error))
        return False
    return True


def paused_plan(window, plan):
    store = window.STORE
    expected = store.ID, store.VERSION
    dialog = Dialog(window, "Plan Paused", 520)
    dialog.BOX.addWidget(label("Check the current hive and stock before recalculating. Previous instructions are disabled.",
                               "gold", True))
    if plan.target in store.CATALOG.combos and not plan.returning:
        dialog.BOX.addWidget(Button("Find New Plan", lambda: dialog.done(4)))
    if plan.done and not plan.returning:
        dialog.BOX.addWidget(Button("Return to Original Hive", lambda: dialog.done(5)))
    line = row(dialog.BOX)
    line.addWidget(Button("Discard Plan", lambda: dialog.done(3)))
    line.addWidget(Button("Review Hive", lambda: dialog.done(2)))
    line.addWidget(Button("Recalculate", dialog.accept, True))
    answer = dialog.exec()
    if answer == 2:
        window.open_page(0)
    elif answer == 3:
        if message(window, "Discard Plan", "Remove the instructions and saved return path?", "Discard"):
            store.stop_plan(plan, True)
            window.render()
    elif answer == 4:
        find_best(window, plan.target, plan)
    elif answer in (1, 5):
        try:
            updated = recalculate(plan, store.PROFILE, store.CATALOG, back=answer == 5)
            remaining = len(updated.steps) - updated.done
            stock = store.PROFILE.swappers
            if stock is not None and remaining > stock:
                raise ValueError(cost_text(remaining, stock, True))
            if answer == 5 and not message(window, "Start Return", cost_text(remaining, stock, True), "Start Return"):
                return
            store.keep_plan(updated, expected)
            return updated
        except (ValueError, Error) as error:
            message(window, "Cannot Resume Plan", str(error))


def steps(window):
    store = window.STORE
    plan, stale = store.plan()
    if plan and (stale or plan.paused):
        plan = paused_plan(window, plan)
    if not plan:
        return

    catalog = store.CATALOG
    title = catalog.combos[plan.target].name if plan.target in catalog.combos else "Draft"
    dialog = Dialog(window, f"Swap Instructions   ·   {title}", 810)
    body = row(dialog.BOX)
    board = panel(body, stretch=4)
    canvas = HiveMap(plan.start, store.PROFILE.levels, None, catalog=catalog)
    canvas.setEnabled(False)
    board.addWidget(canvas, 1)
    right = panel(body, stretch=5)
    heading = label("", "heading")
    right.addWidget(heading)
    info = scroll(right)
    task = label("", "", True)
    warning = label("", "gold", True)
    info.addWidget(task)
    info.addWidget(warning)
    info.addStretch()
    index = plan.done

    def show():
        hive = plan.at(index)
        canvas.HIVE = hive
        count = len(plan.steps)
        stock = store.PROFILE.swappers
        current = index == plan.done
        finished = index == count
        action = "Return" if plan.returning else "Swap"
        if finished:
            heading.setText("Swaps complete")
            canvas.HIGHLIGHTS = plan.positions
            task.setText("Check activation in game. Discovery, rewards and quest progress are recorded separately."
                         if plan.target else "The hive now matches the planned arrangement.")
            warning.setText(cost_text(count, stock, True).replace("Swaps", "Return", 1))
        else:
            heading.setText(f"{action} · Step {index + 1} of {count}" + ("" if current else "   ·   Preview"))
            a, b = plan.steps[index]
            canvas.HIGHLIGHTS = [a, b]
            bees = []
            for pos in (a, b):
                bee = hive.cells[pos].bee
                bees.append(f"{catalog.bees[bee.species].name} · Level {bee.level or '?'}"
                            + (" · Gifted" if bee.gifted else "")
                            + f"\nMutation   {bee.mutation}     Beequip   {bee.beequip}")
            task.setText("Swap the two highlighted bees.\n\n" + "\n\n".join(bees)
                         + f"\n\nCost   1 Slot-Swapper\nRemaining steps   {count - plan.done}"
                         + f"\nStock   {stock if stock is not None else 'Unknown'}")
            after = plan.at(index + 1)
            lost = [catalog.combos[k].name for k, p in active_layouts(store.PROFILE)
                    if fits(hive, catalog.combos[k], p) and not fits(after, catalog.combos[k], p)]
            text = "Confirm only after the swap in game. Each confirmation uses one item and cannot be undone."
            if lost:
                text = "Breaks   ·   " + ", ".join(lost) + "\n\n" + text
            if not current:
                text = "Preview only. Go to the current step to confirm."
            conflicts = quest_conflicts(store.PROFILE, catalog, after, hive)
            if conflicts:
                text = "Quest conflict\n" + "\n".join(msg for msg, _ in conflicts) + "\n\n" + text
            warning.setText(text)
        canvas.viewport().update()
        prev.setEnabled(index > 0)
        nxt.setEnabled(index + 1 < count or index < plan.done)
        confirm.setText("Finish" if finished else "Confirm Swap" if current else "Current Step")
        back.setVisible(plan.done > 0 and not plan.returning)
        mismatch.setVisible(not finished)

    def move(offset):
        nonlocal index
        index += offset
        show()

    def confirm_step():
        nonlocal plan, index
        if index != plan.done:
            index = plan.done
            show()
            return
        if index == len(plan.steps):
            if message(dialog, "Finish Plan", "Clear the saved return path and keep the current hive?", "Finish"):
                store.stop_plan(plan, True)
                dialog.accept()
            return
        conflicts = quest_conflicts(store.PROFILE, catalog, plan.at(index + 1))
        if conflicts and not quest_warning(dialog, store, conflicts, "Confirm Swap"):
            return
        try:
            updated = store.confirm_swap(plan)
        except (ValueError, Error) as error:
            message(dialog, "Plan Paused", str(error))
            dialog.reject()
            return
        if updated is None:
            message(dialog, "Return Complete", "Original bee positions restored. Verify active combos in game.")
            dialog.accept()
            return
        plan = updated
        index = plan.done
        show()

    def start_return():
        nonlocal plan, index
        stock = store.PROFILE.swappers
        cost = cost_text(plan.done, stock, True)
        if stock is not None and stock < plan.done:
            message(dialog, "Insufficient Stock", cost)
            return
        if message(dialog, "Start Return", f"Replace this plan with the reverse of the confirmed swaps?\n\n{cost}", "Start Return"):
            reverse = plan.reverse(plan.done)
            try:
                store.keep_plan(reverse, (store.ID, store.VERSION))
            except (ValueError, Error) as error:
                message(dialog, "Cannot Return", str(error))
                return
            plan, index = reverse, 0
            show()

    def stop():
        store.stop_plan(plan)
        dialog.done(2)

    def discard():
        if message(dialog, "Discard Plan", "Remove these instructions? Confirmed swaps and spent items stay recorded.", "Discard"):
            store.stop_plan(plan, True)
            dialog.accept()

    controls = row(right)
    prev = Button("Previous", lambda: move(-1))
    nxt = Button("Next", lambda: move(1))
    confirm = Button("Confirm Swap", confirm_step, True)
    for control in (prev, nxt, confirm):
        controls.addWidget(control)
    line = row(dialog.BOX)
    mismatch = Button("Hive Differs", stop)
    back = Button("Start Return", start_return)
    line.addWidget(mismatch)
    line.addWidget(back)
    line.addWidget(Button("Discard Plan", discard))
    line.addStretch()
    line.addWidget(Button("Save & Close", dialog.reject))
    show()
    dialog.resize(870, 560)
    answer = dialog.exec()
    if answer == 2 or plan.target not in catalog.combos:
        window.open_page(0)
    else:
        window.COMBO = plan.target
        window.COMBO_POSITIONS = plan.positions or None
        window.open_page(2)
