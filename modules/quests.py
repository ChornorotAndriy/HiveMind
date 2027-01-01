# Shows quests, progress and what to do next.
# Показывает квесты, прогресс и следующий шаг.
from typing import get_args

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLineEdit, QComboBox, QFrame, QCheckBox, QSpinBox

from .analysis import amount, short
from .models import FieldRun, Objective, ObjectiveType, Quest
from .route import objective_type, plan_route, record_run, waiting_for
from .widgets import Button, Dialog, choice, form, label, layout, message, panel, row, scroll


def combo_choice(catalog, current=None, optional=False):
    widget = QComboBox()
    widget.setEditable(True)
    widget.setInsertPolicy(QComboBox.NoInsert)
    widget.setMaxVisibleItems(12)
    if optional:
        widget.addItem("No combo", None)
    names = [(combo.name, combo.id) for combo in catalog.combos.values()]
    for item in catalog.revisions.values():
        if item.alias:
            names.append((f"{item.alias} → {catalog.combos[item.id].name}", item.id))
    for name, key in sorted(names):
        widget.addItem(name, key)
    widget.completer().setFilterMode(Qt.MatchContains)
    widget.setCurrentIndex(max(0, widget.findData(current)))
    return widget


def counter_text(value):
    compact = short(value)
    return compact if amount(compact) == value else str(value)


def points(score):
    return f"{score:g} pt" if score == 1 else f"{score:g} pts"


def spin(value, maximum=9999, minimum=1):
    box = QSpinBox()
    box.setRange(minimum, maximum)
    box.setValue(value)
    return box


def field_choice(catalog, value, placeholder):
    box = QComboBox()
    box.addItem(placeholder, None)
    for item in sorted(catalog.fields.values(), key=lambda f: f.name):
        box.addItem(item.name, item.id)
    box.setCurrentIndex(max(0, box.findData(value)))
    return box


def objective_options(parent, catalog, details):
    dialog = Dialog(parent, "Objective Details", 480)
    grid = form(dialog.BOX)
    kind = choice(get_args(ObjectiveType), details["kind"])
    location = field_choice(catalog, details["field"], "Any field")
    color = choice(["Any color", "Blue", "Red", "White"], details["color"] or "Any color")
    priority = choice(["1 · Normal", "2 · Important", "3 · High"])
    priority.setCurrentIndex(details["priority"] - 1)
    rounded = QCheckBox("Progress is approximate")
    rounded.setChecked(details["rounded"])
    grid.addRow("Type", kind)
    grid.addRow("Field", location)
    grid.addRow("Flower color", color)
    grid.addRow("Priority", priority)
    grid.addRow("", rounded)
    dialog.BOX.addWidget(label("Auto recognizes common pollen, Goo and combo goals. Approximate counters require an exact update before completion.", "muted", True))

    def save():
        field = location.currentData()
        selected = color.currentText() if color.currentIndex() else None
        if field and selected and not catalog.fields[field].percent[selected.lower()]:
            raise ValueError("The selected field has no flowers of this color.")
        details.update(kind=kind.currentText(), field=field, color=selected,
                       priority=priority.currentIndex() + 1, rounded=rounded.isChecked())

    dialog.actions("Apply", save)
    dialog.exec()


def quest_options(parent, details):
    dialog = Dialog(parent, "Quest Details", 480)
    grid = form(dialog.BOX)
    chain = QLineEdit(details["chain"])
    chain.setPlaceholderText("Quest name by default")
    season = QLineEdit(details["season"])
    season.setPlaceholderText("Optional")
    stage = spin(details["stage"])
    run = spin(details["run"])
    grid.addRow("Quest chain", chain)
    grid.addRow("Season", season)
    grid.addRow("Stage", stage)
    grid.addRow("Run", run)
    dialog.BOX.addWidget(label("Use the same chain for related stages. Each new run tracks its own counters.", "muted", True))
    dialog.actions("Apply", lambda: details.update(chain=chain.text().strip(), season=season.text().strip(),
                                                   stage=stage.value(), run=run.value()))
    dialog.exec()


def edit_quest(window, quest=None, template=None, repeat=False):
    catalog, profile = window.STORE.CATALOG, window.STORE.PROFILE
    dialog = Dialog(window, "New Run" if repeat else "Edit Quest" if quest else "Add Quest", 780)
    grid = form(dialog.BOX)
    initial = quest or template
    npc = QLineEdit(initial.npc if initial else "")
    name = QLineEdit(initial.name if initial else "")
    grid.addRow("NPC", npc)
    grid.addRow("Quest name", name)
    meta = dict(chain="", season="", stage=1, run=1)
    if template:
        meta.update(chain=template.npc if template.stage else "", season=catalog.season.season, stage=template.stage or 1)
    if quest:
        meta.update(quest.model_dump(include=set(meta)))
        if repeat:
            meta["run"] = max(q.run for q in profile.quests if q.series[:3] == quest.series[:3]) + 1
    top = row(dialog.BOX)
    info = label("", "muted", True)
    top.addWidget(info, 1)

    def refresh():
        info.setText("   ·   ".join(filter(None, (meta["season"], meta["chain"],
                                                f"Stage {meta['stage']}", f"Run {meta['run']}"))))

    def configure():
        quest_options(dialog, meta)
        refresh()

    refresh()
    top.addWidget(Button("Quest Details", configure))
    dialog.BOX.addWidget(label("Objectives   ·   Progress / target   ·   Enter whole amounts or use K, M, B or T.", "muted"))
    goals = scroll(dialog.BOX)
    items = []

    def add(goal=None):
        frame = QFrame()
        section = layout(frame, gap=4)
        line = row(section, 6)
        title = QLineEdit(goal.title if goal else "")
        title.setPlaceholderText("Objective")
        current = QLineEdit(counter_text(goal.current) if goal and not repeat else "0")
        current.setAccessibleName("Progress")
        target = QLineEdit(counter_text(goal.target) if goal else "")
        target.setPlaceholderText("Target")
        for item in (current, target):
            item.setMinimumWidth(item.fontMetrics().horizontalAdvance("0000000000") + 27)
        combo = combo_choice(catalog, goal.combo if goal else None, True)
        combo.installEventFilter(dialog)
        combo.setMinimumWidth(182)
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for item, size in ((title, 3), (current, 1), (label("/"), 0), (target, 1), (combo, 2)):
            line.addWidget(item, size)
        options = dict(kind="Auto", field=None, color=None, priority=1, rounded=False)
        if goal:
            options.update(goal.model_dump(include=set(options)))
            if repeat:
                options["rounded"] = False
            else:
                options["id"] = goal.id
                options["source"] = goal.source
        entry = (title, current, target, combo, options)
        items.append(entry)
        hint = label("", "muted", True)
        section.addWidget(hint)

        def update_hint():
            location = catalog.fields[options["field"]].name if options["field"] else ""
            hint.setText("   ·   ".join(filter(None, (options["kind"], location, options["color"],
                                                     f"Priority {options['priority']}",
                                                     "Approximate" if options["rounded"] else ""))))

        def configure_goal():
            objective_options(dialog, catalog, options)
            update_hint()

        def remove():
            items.remove(entry)
            frame.deleteLater()

        update_hint()
        line.addWidget(Button("Options", configure_goal))
        line.addWidget(Button("×", remove))
        goals.insertWidget(goals.count() - 1, frame)
        if dialog.isVisible():
            area = goals.parentWidget().parentWidget().parentWidget()
            QTimer.singleShot(0, frame, lambda: area.ensureWidgetVisible(frame))

    goals.addStretch()
    if template:
        dialog.BOX.addWidget(label("Check the counters and sticker requests in game before saving.", "gold", True))
        for goal in template.goals:
            kind = "Discover combo" if goal.kind == "discover" else "Use combo" if goal.combo else "Auto"
            if goal.kind == "anomaly":
                kind = "Anomaly"
            add(Objective(title=goal.title, current=0, target=goal.target, field=goal.field, combo=goal.combo, kind=kind))
    else:
        for goal in quest.goals if quest else [None]:
            add(goal)
    dialog.BOX.addWidget(Button("Add Objective", add))

    def save():
        if not items or not npc.text().strip() or not name.text().strip():
            raise ValueError("Enter an NPC, quest name and at least one objective.")
        objectives = []
        for title, current, target, combo, options in items:
            i = combo.findText(combo.currentText(), Qt.MatchFixedString)
            if i < 0 or not title.text().strip():
                raise ValueError("Enter an objective and choose a combo or No combo.")
            if options["kind"] == "Use combo" and not combo.itemData(i):
                raise ValueError("Choose the combo to use.")
            objectives.append(Objective(title=title.text(), current=amount(current.text()),
                                        target=amount(target.text()), combo=combo.itemData(i), **options))
        result = Quest(npc=npc.text(), name=name.text(), goals=objectives, **meta)
        quests = profile.quests.copy()
        if quest and not repeat:
            result.id = quest.id
        if any(q.id != result.id and q.series == result.series and q.stage == result.stage for q in quests):
            raise ValueError("This stage is already tracked. Edit the existing quest or choose a different run.")
        if quest and not repeat:
            old = {g.id: g for g in quest.goals}
            changes = [g.title for g in objectives if g.id in old and
                       (g.current < old[g.id].current or g.target != old[g.id].target)]
            if changes and not message(dialog, "Check Counters",
                    "Progress decreased or the target changed. Apply to this run?\n\n" + "\n".join(changes), "Apply"):
                raise ValueError("Review the counters before saving.")
            quests[quests.index(quest)] = result
        else:
            quests.append(result)
        window.QUEST_LINK = (result.id, objectives[0].id)
        window.change(quests=quests)

    dialog.actions("Save Quest", save)
    dialog.resize(940, 560)
    dialog.exec()


def choose_template(window):
    catalog = window.STORE.CATALOG
    dialog = Dialog(window, catalog.season.season, 480)
    picker = QComboBox()
    for quest in catalog.season.quests:
        stage = f" {quest.stage}" if quest.stage else ""
        picker.addItem(f"{quest.npc}{stage} · {quest.name}")
    dialog.BOX.addWidget(picker)
    dialog.actions("Review Objectives", lambda: None)
    if dialog.exec():
        edit_quest(window, template=catalog.season.quests[picker.currentIndex()])


def field_guide(window):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    route = profile.route
    dialog = Dialog(window, "Field Guide", 690)
    current = field_choice(catalog, route.location, "Not set")
    duration = spin(route.minutes, 1440)
    travel = spin(route.travel, 1440, 0)
    controls = row(dialog.BOX)
    for title, item in (("Start", current), ("Plan (min)", duration), ("Travel (min)", travel)):
        controls.addWidget(label(title, "muted"))
        controls.addWidget(item)
    dialog.BOX.addWidget(label("Auto uses your recorded bees and field gates. Confirm special zones manually. Travel applies when changing fields.", "muted", True))
    box = scroll(dialog.BOX)
    choices = {}
    for zone in dict.fromkeys(field.zone for field in catalog.fields.values()):
        box.addWidget(label(zone, "heading"))
        for field in catalog.fields.values():
            if field.zone != zone:
                continue
            line = row(box)
            line.addWidget(label(field.name, wrap=True), 3)
            line.addWidget(label(f"{field.bees} bees" if field.bees else "No gate", "muted"), 2)
            line.addWidget(label("   ".join(f"{v:g}% {k}" for k, v in field.percent.items()), "muted", True), 5)
            picker = choice(["Auto", "Available", "Locked"])
            picker.installEventFilter(dialog)
            picker.setCurrentIndex({None: 0, True: 1, False: 2}[route.access.get(field.id)])
            choices[field.id] = picker
            line.addWidget(picker)
    box.addWidget(label("Runes and anomalies", "heading"))
    for anomaly in catalog.season.anomalies:
        box.addWidget(label(f"{catalog.fields[anomaly.field].name}   ·   {anomaly.name}"))
    for rune in catalog.season.runes:
        badge = f"Reported badge · {rune.badge}+" if rune.badge else "No badge listed"
        shape = "Reroll available" if rune.reroll else "Fixed shape"
        box.addWidget(label(f"{rune.type}   ·   {badge}   ·   {shape}", "muted"))

    def save():
        access = {key: picker.currentIndex() == 1 for key, picker in choices.items() if picker.currentIndex()}
        window.change(route=route.model_copy(update={"access": access, "location": current.currentData(),
                                                     "minutes": duration.value(), "travel": travel.value()}))

    dialog.actions("Save Route", save)
    dialog.resize(825, 570)
    dialog.exec()


def log_run(window, selected=None):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    dialog = Dialog(window, "Log Field Run", 530)
    grid = form(dialog.BOX)
    field = field_choice(catalog, selected or profile.route.location, "Choose a field")
    minutes = spin(15, 1440)
    grid.addRow("Field", field)
    grid.addRow("Minutes farming", minutes)
    values = {}
    for key, name in (("pollen", "Total pollen"), ("blue", "Blue pollen"), ("red", "Red pollen"),
                      ("white", "White pollen"), ("goo", "Goo")):
        item = QLineEdit()
        item.setPlaceholderText("Unknown")
        values[key] = item
        grid.addRow(name, item)
    info = label("", "muted", True)
    dialog.BOX.addWidget(info)

    def refresh():
        last = profile.route.samples.get(field.currentData())
        text = "The latest measurement replaces the previous forecast for this field. Leave unmeasured amounts blank."
        if last:
            amounts = [f"{k.title()} {short(v)}" for k, v in last.model_dump().items() if k != "minutes" and v is not None]
            text += f"\nLast run · {last.minutes} min · " + " · ".join(amounts)
        info.setText(text)

    field.currentIndexChanged.connect(refresh)
    refresh()
    apply = QCheckBox("Also add these amounts to matching objectives")
    dialog.BOX.addWidget(apply)

    def save():
        key = field.currentData()
        if not key:
            raise ValueError("Choose a field.")
        sample = FieldRun(minutes=minutes.value(), **{k: amount(v.text()) for k, v in values.items() if v.text().strip()})
        updated, changes = record_run(profile, catalog, key, sample, apply.isChecked())
        if apply.isChecked():
            preview = Dialog(dialog, "Review Progress", 560)
            rows = scroll(preview.BOX)
            for text in changes or ["No matching exact counters. Only the measurement will be saved."]:
                rows.addWidget(label(text, wrap=True))
            rows.addStretch()
            preview.actions("Save Run", lambda: None)
            preview.resize(630, 400)
            if not preview.exec():
                raise ValueError("No changes saved. Check the amounts before continuing.")
        window.change(route=updated.route, quests=updated.quests)

    dialog.actions("Save Run", save)
    dialog.exec()


def visit_combo(window, quest, goal):
    window.QUEST_LINK = (quest.id, goal.id)
    window.COMBO = goal.combo
    window.COMBO_POSITIONS = None
    window.open_page(2)


def turn_in(window, quest):
    if message(window, "Turn In Quest", f"Did you turn in {quest.name} to {quest.npc} in game?", "Confirm"):
        quests = window.STORE.PROFILE.quests.copy()
        quests[quests.index(quest)] = quest.model_copy(update={"turned_in": True})
        window.QUEST_LINK = None
        window.change(quests=quests)


def step_details(window, step):
    route = window.STORE.PROFILE.route
    dialog = Dialog(window, step.name, 575)
    dialog.BOX.addWidget(label("Score = priority × contribution for each objective. Direct counts as 1, conditional as 0.5.", "muted", True))
    if step.field_id:
        dialog.BOX.addWidget(label(f"Plan   {route.minutes} min     Travel   {step.moves * route.travel} min"
                                   "     Estimates use your latest field run.", "muted", True))
    box = scroll(dialog.BOX)
    for impact in step.impacts:
        quest, goal = impact.quest, impact.goal
        card = panel(box)
        card.addWidget(label(f"{quest.npc} · {quest.name}", "heading", True))
        if goal:
            card.addWidget(label(f"{goal.title}   ·   {goal.remaining}", wrap=True))
        kind = "Direct" if impact.weight == 1 else "Conditional"
        priority = goal.priority if goal else 1
        card.addWidget(label(f"{kind}   ·   Priority {priority}   ·   {points(impact.weight * priority)}", "gold"))
        card.addWidget(label(impact.reason, "muted", True))
        if impact.forecast is not None:
            eta = f"   ·   About {impact.minutes:,} min to finish" if impact.minutes else ""
            card.addWidget(label(f"Estimated progress   +{impact.forecast:,}{eta}", wrap=True))
    box.addStretch()
    actions = row(dialog.BOX)
    actions.addWidget(Button("Close", dialog.reject))
    actions.addStretch()
    first = step.impacts[0]
    if step.field_id:
        actions.addWidget(Button("Log Run", dialog.accept, True))
    elif step.combo:
        actions.addWidget(Button("View Combo", dialog.accept))
        actions.addWidget(Button("Find Best Plan", lambda: dialog.done(2), True))
    else:
        actions.addWidget(Button("Edit Quest" if first.goal else "Turn In", dialog.accept, True))
    dialog.resize(655, 510)
    result = dialog.exec()
    if not result:
        return
    if step.field_id:
        log_run(window, step.field_id)
    elif step.combo:
        visit_combo(window, first.quest, first.goal)
        if result == 2:
            from .plan_dialog import find_best
            find_best(window, step.combo)
    elif first.goal:
        edit_quest(window, first.quest)
    else:
        turn_in(window, first.quest)


def blocked_steps(window, blocked):
    dialog = Dialog(window, "Unavailable Steps", 550)
    box = scroll(dialog.BOX)
    for text in blocked:
        box.addWidget(label(text, wrap=True))
    box.addStretch()
    dialog.actions("Field Guide", lambda: None, "Close")
    dialog.resize(630, 410)
    if dialog.exec():
        field_guide(window)


def render_quests(window, parent):
    profile, catalog = window.STORE.PROFILE, window.STORE.CATALOG
    quests = profile.quests
    line = row(parent)
    active = sum(q.active(profile.combos) for q in quests)
    line.addWidget(label("1 active quest" if active == 1 else f"{active} active quests", "muted"), 1)
    line.addWidget(Button("Field Guide", lambda: field_guide(window)))
    line.addWidget(Button("Log Run", lambda: log_run(window)))
    line.addWidget(Button(catalog.season.season, lambda: choose_template(window)))
    line.addWidget(Button("Add Quest", lambda: edit_quest(window), True))
    cards = scroll(parent)
    if not quests:
        panel(cards, "No quests yet").addWidget(label("Add objectives or select a seasonal quest to plan your next step.", "muted", True))
    steps, blocked = plan_route(profile, catalog)
    if steps or blocked:
        route = panel(cards)
        top = row(route)
        top.addWidget(label("Next step", "heading"), 1)
        if blocked:
            top.addWidget(Button(f"Unavailable ({len(blocked)})", lambda: blocked_steps(window, blocked)))
        if not steps:
            route.addWidget(label("No available steps. Check access and requirements.", "muted", True))
        for i, step in enumerate(steps):
            line = row(route)
            line.addWidget(label(f"{i + 1}.   {step.name}", "" if not i else "muted", True), 1)
            count = len(step.impacts)
            unit = "objective" if count == 1 else "objectives"
            coverage = f"{count} {unit}" if step.impacts[0].goal else "Ready to turn in"
            line.addWidget(label(f"{coverage}    ·    {points(step.score)}", "muted"))
            line.addWidget(Button("Details", lambda s=step: step_details(window, s), not i))
    for quest in sorted(quests, key=lambda q: (q.turned_in, not q.active(profile.combos))):
        card = panel(cards)
        header = row(card)
        header.addWidget(label(f"{quest.npc}  ·  {quest.name}", "heading", True), 1)
        if quest.turned_in:
            header.addWidget(Button("New Run", lambda q=quest: edit_quest(window, q, repeat=True)))
        else:
            if not quest.active(profile.combos) and not waiting_for(profile, quest):
                header.addWidget(Button("Turn In", lambda q=quest: turn_in(window, q), True))
            header.addWidget(Button("Edit Quest", lambda q=quest: edit_quest(window, q)))
        meta = [quest.season, quest.chain, f"Stage {quest.stage}", f"Run {quest.run}"]
        if quest.turned_in:
            meta.append("Turned in")
        card.addWidget(label("   ·   ".join(filter(None, meta)), "muted", True))
        if quest.turned_in:
            continue
        for goal in quest.goals:
            line = row(card)
            _, location, color = objective_type(goal, catalog)
            text = goal.title
            if location and catalog.fields[location].name not in text:
                text += " · " + catalog.fields[location].name
            if color and color.casefold() not in text.casefold():
                text += " · " + color
            if goal.priority > 1:
                text += f" · P{goal.priority}"
            name = label(text, "", True)
            line.addWidget(name, 2)
            progress = f"{counter_text(goal.current)} / {counter_text(goal.target)}   ·   {goal.remaining}"
            if not goal.pending(profile.combos):
                progress = "Discovery confirmed" if goal.discovery and goal.left else "Complete"
            line.addWidget(label(progress, "muted", True), 2)
            if goal.combo:
                line.addWidget(Button(catalog.combos[goal.combo].name + "  →",
                                      lambda q=quest, g=goal: visit_combo(window, q, g)))
            if window.QUEST_LINK == (quest.id, goal.id):
                area = cards.parentWidget().parentWidget().parentWidget()
                QTimer.singleShot(0, name, lambda a=area, w=name: a.ensureWidgetVisible(w))
    cards.addStretch()
