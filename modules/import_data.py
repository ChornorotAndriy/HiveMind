# Reads quest and amulet text and prepares changes for review.
# Разбирает текст квестов и амулетов и готовит изменения к проверке.

import re
from dataclasses import dataclass, field
from difflib import get_close_matches

from .analysis import amount, stat_names
from .models import Bee, Cell, Objective, Quest
from .route import objective_type


@dataclass
class Line:
    text: str
    x: int
    y: int
    width: int
    height: int
    confidence: float


@dataclass
class CellGuess:
    species: str = ""
    level: int | None = None
    gifted: bool | None = None
    options: tuple = ()
    box: tuple = ()


@dataclass
class Card:
    family: str = ""
    tier: str = ""
    role: str = ""
    stats: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


@dataclass
class CounterRow:
    title: str
    current: str
    target: str
    raw: str
    warning: str = ""


@dataclass
class QuestCard:
    npc: str = ""
    name: str = ""
    stage: int = 1
    rows: list = field(default_factory=list)


NUMBER = r"\d[\d,.]*(?:[ \u00a0]\d{3})*\s*[KMBT]?"
COUNTER = re.compile(rf"({NUMBER})\s*(?:/|\bof\b)\s*({NUMBER})", re.I)
ROLES = {"keep": "Current", "current": "Current", "old": "Current", "replace": "New", "new": "New"}


def normalized(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def detect_kind(lines, catalog):
    text = " ".join(line.text for line in lines)
    letters = [c for c in text if c.isalpha()]
    if letters and sum(not c.isascii() for c in letters) > len(letters) / 2:
        return ""
    if re.search(r"amulet\b|\b(passive|convert rate|critical chance|capacity)\b|[+×]\s*\d", text, re.I):
        return "Amulets"
    if COUNTER.search(text) or any(q.name.casefold() in text.casefold() for q in catalog.season.quests):
        return "Quests"
    return ""


def read_cards(lines, width, catalog):
    tiers = catalog.book.amulets
    passives = {s.casefold().replace(" ", ""): s for tier in tiers for s in tier.passives}
    names = {name.casefold(): name for tier in tiers for s in tier.ranges for name in stat_names(s)}
    compact = {key.replace(" ", ""): name for key, name in names.items()}
    headers = [line for line in lines if "amulet" in line.text.casefold()]
    if len(headers) == 1:
        lines = [line for line in lines if line.y >= headers[0].y]

    def read(group):
        card = Card()
        group = sorted(group, key=lambda l: (l.y, l.x))
        skip = False
        for i, line in enumerate(group):
            if skip:
                skip = False
                continue
            text = line.text.strip()
            key = normalized(text)
            first = key.partition(" ")[0]
            if key == "keepold":
                first = "keep"
            if first in ROLES:
                card.role = ROLES[first]
            if "amulet" in key or key in [t.name.casefold() for t in tiers]:
                for item in tiers:
                    if item.name.casefold().replace(" ", "") in key.split("amulet")[0].replace(" ", ""):
                        card.family = item.name
                        if item.tier and item.tier.casefold() in key:
                            card.tier = item.tier
                            break
                if not card.family:
                    card.warnings.append("Check the family.")
                continue
            if first in ROLES:
                continue
            passive = re.sub(r"^\+?\s*passive\s*:?\s*", "", text, flags=re.I).casefold().replace(" ", "")
            if passive in passives:
                card.stats.append("Passive: " + passives[passive])
            else:
                stat = re.fullmatch(r"([+\-×xX]?)\s*(\d[\d,.]*)\s*(%?)\s*([A-Za-z].*)", text)
                if not stat:
                    if text:
                        options = get_close_matches(passive, passives, n=3, cutoff=.55)
                        hint = ", ".join(passives[x] for x in options)
                        card.warnings.append(f"Check {text}" + (f" · {hint}" if hint else ""))
                    continue
                sign, value, unit, name = stat.groups()
                key = name.casefold().replace(" ", "")
                if i + 1 < len(group):
                    joined = key + group[i+1].text.casefold().replace(" ", "")
                    if joined in compact:
                        key = joined
                        skip = True
                name = compact.get(key, name)
                if re.fullmatch(r"\d{1,3}(,\d{3})+", value) and sign == "+" and not unit:
                    value = value.replace(",", "")
                if not sign and not unit:
                    card.warnings.append(f"Check the unit · {text}")
                if name.casefold() not in names:
                    options = get_close_matches(name.casefold(), names, n=3)
                    card.warnings.append(f"Check {name} · " + ", ".join(names[x] for x in options))
                card.stats.append(f"{sign}{value}{unit} {name}")
            if line.confidence < .85:
                card.warnings.append(f"Low text confidence · {text}")
        return card

    left = [line for line in lines if line.x + line.width / 2 < width / 2]
    right = [line for line in lines if line.x + line.width / 2 >= width / 2]
    a, b = read(left), read(right)
    if not (a.stats or a.family or a.role) or not (b.stats or b.family or b.role):
        return [read(lines)]
    if a.role == "New" or b.role == "Current":
        a, b = b, a
    if len(headers) == 1 and a.stats and b.stats:
        a.family = b.family = a.family or b.family
        b.tier = b.tier or a.tier
        a.tier = ""
        if b.tier:
            a.warnings.append("Check the current tier. The heading describes the new amulet.")
    return [a, b]


def quest_count(value):
    value = value.replace(" ", "").replace("\u00a0", "")
    if "." in value and re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", value):
        return re.sub(r"[.,]", "", value)
    return value


def objective_key(title):
    return normalized(title).replace(" ", "")


def counter_text(text):
    return re.sub(r"(?<!\w)O(?=\s*/\s*\d)", "0", text)


def objective_title(text):
    # Restore word boundaries lost by OCR. Keep the original reading in row.raw.
    text = re.sub(r"(?<=[a-z])(?=[A-Z][a-z]|\d)|(?<=\d)(?=[A-Za-z])", " ", text)
    text = re.sub(r'(\d)\s*"([^"]+)"\s*', r'\1 "\2" ', text).strip()
    text = re.sub(r"\bG[0o][0o]\b", "Goo", text)
    text = re.sub(r"(Quests|Combos|Upgrade|higher)in\b", r"\1 in", text)
    text = re.sub(r"\s*DDoS\s*", " DDoS ", text).strip()
    return text.replace("orhigher", "or higher").replace("togiveto", "to give to")


def read_quests(lines, catalog):
    cards, card = [], QuestCard()
    templates = {objective_key(t.name): t for t in catalog.season.quests}
    templates.update({objective_key(f"{t.npc}'s {t.name}"): t for t in catalog.season.quests})
    npcs = {objective_key(t.npc): t.npc for t in catalog.season.quests}
    previous = ""
    for line in sorted(lines, key=lambda l: (l.y, l.x)):
        text = line.text.strip()
        if text.replace(" ", "").casefold() in ("questmenu", "alwayspin") or text == "X":
            previous = ""
            continue
        corrected = counter_text(text)
        match = COUNTER.search(corrected)
        complete = None
        if text == "Complete!":
            complete = re.match(r"(?:Collect|Defeat|Donate)\s*(\d[\d,.]*\d|\d)([KMBT]\b)?", previous, re.I)
        if match or complete:
            raw = f"{previous} {text}".strip()
            if match:
                title = f"{previous} {text[:match.start()]}".strip(" .:-(")
                current, target = map(quest_count, match.groups())
            else:
                title = previous.rstrip(".")
                current = target = quest_count(complete[1] + (complete[2] or ""))
            title = objective_title(title)
            warning = "Check the numbers." if line.confidence < .85 or corrected != text or complete else ""
            try:
                amount(current)
                amount(target)
            except ValueError:
                warning = "Check the number separators."
            card.rows.append(CounterRow(title, current, target, raw, warning))
            previous = ""
            continue
        if objective_key(text) in npcs:
            if card.rows:
                cards.append(card)
            card = QuestCard(npc=npcs[objective_key(text)])
            previous = ""
            continue
        stage = re.fullmatch(r"(?:stage|part)\s*#?\s*(\d{1,3})", text, re.I)
        if stage:
            card.stage = max(1, int(stage[1]))
            continue
        header = re.fullmatch(r"(.{1,50}?)\s*:\s*(.+)", text)
        template = templates.get(objective_key(header[2] if header else text))
        if template and header and objective_key(template.npc) != objective_key(header[1]):
            template = None
        if template or header:
            if card.rows:
                cards.append(card)
            if template:
                card = QuestCard(template.npc, template.name, template.stage or 1)
            else:
                card = QuestCard(header[1].strip(), header[2].strip())
            previous = ""
        elif text:
            if card.npc and not card.name and not card.rows:
                card.name = text
                previous = ""
                continue
            if previous and not card.name and not card.rows:
                card.name = previous
            elif previous:
                text = f"{previous} {text}"
            previous = text
    if card.rows or card.name:
        cards.append(card)
    return cards or [card]


def merge_quest(profile, card, quest_id=None, replace=False, run=1, catalog=None):
    quests = [q.model_copy(deep=True) for q in profile.quests]
    quest = next((q for q in quests if q.id == quest_id), None)
    if quest_id and not quest:
        raise ValueError("Choose the quest again.")
    if not card.rows:
        raise ValueError("Enter at least one objective with its progress.")
    goals = list(quest.goals) if quest else []
    seen = set()
    for row in card.rows:
        title = row.title.strip()
        if not title or not row.current.strip() or not row.target.strip():
            raise ValueError("Enter the objective, current count and target.")
        current, target = amount(row.current), amount(row.target)
        if target <= 0 or current > target:
            raise ValueError(f"Check the counts for {title}.")
        key = objective_key(title)
        if key in seen:
            raise ValueError(f"Repeated objective · keep the latest reading for {title}.")
        seen.add(key)
        matches = [g for g in goals if objective_key(g.title) == key]
        if not matches:
            matches = [g for g in goals if g.source and objective_key(COUNTER.split(counter_text(g.source), 1)[0]) == key]
        if len(matches) > 1:
            raise ValueError(f"More than one objective matches {title}. Rename one before importing.")
        rounded = any(re.search(r"[KMBT]$", v.strip(), re.I) for v in (row.current, row.target))
        data = dict(current=current, target=target, rounded=rounded, source=row.raw)
        if matches:
            old = matches[0]
            if not replace and (current < old.current or target != old.target):
                raise ValueError(f"{title} · confirm the lower progress or changed target.")
            if current == old.current and target == old.target and rounded and not old.rounded and not replace:
                continue
            goals[goals.index(old)] = old.model_copy(update=data)
        else:
            goal = Objective(title=title, **data)
            if catalog:
                template = next((t for t in catalog.season.quests if t.name == card.name and t.npc == card.npc), None)
                entry = next((g for g in template.goals if objective_key(g.title) == key), None) if template else None
                if entry:
                    goal.field, goal.combo = entry.field, entry.combo
                    if goal.combo:
                        goal.kind = "Discover combo" if entry.kind == "discover" else "Use combo"
                    elif entry.kind == "anomaly":
                        goal.kind = "Anomaly"
                if goal.kind == "Auto":
                    kind, location, color = objective_type(goal, catalog)
                    if kind != "Manual":
                        goal.kind, goal.field, goal.color = kind, location, color
            goals.append(goal)
    if quest:
        if quest.turned_in:
            raise ValueError("This quest was turned in. Choose a new run.")
        quest.goals = goals
    else:
        if not card.name.strip() or not card.npc.strip():
            raise ValueError("Enter the NPC and quest name.")
        quest = Quest(npc=card.npc, name=card.name, goals=goals, stage=card.stage, run=run)
        if any(q.series == quest.series and q.stage == quest.stage for q in quests):
            raise ValueError("Select the existing quest or choose a different run.")
        quests.append(quest)
    return quests


def merge_hive(hive, guesses, full=False, replace=False, start=0):
    result = hive.model_copy(deep=True)
    if not guesses or start < 0 or start + len(guesses) > 50:
        raise ValueError("Check the visible hive size and starting position.")
    if full and not start and all(g.species for g in guesses):
        if not replace and any(cell.bee or cell.fixed for cell in result.cells[len(guesses):]):
            raise ValueError("Confirm replacing saved cells before reducing this hive.")
        result.cells = result.cells[:len(guesses)]
    if start + len(guesses) > len(result.cells):
        if not full or start or not all(g.species for g in guesses):
            raise ValueError("The fragment does not fit. Check the first cell or import a complete hive.")
        result.cells.extend(Cell() for _ in range(start + len(guesses) - len(result.cells)))
    for i, guess in enumerate(guesses, start):
        cell = result.cells[i]
        if not guess.species:
            if cell.state == "Empty":
                result.cells[i] = Cell(state="Not visible", fixed=cell.fixed)
            continue
        if cell.bee and cell.bee.species == guess.species:
            for key in ("level", "gifted"):
                value = getattr(guess, key)
                if value is not None and (replace or getattr(cell.bee, key) is None):
                    setattr(cell.bee, key, value)
        elif cell.state in ("Empty", "Not visible") or replace:
            bee = Bee(species=guess.species, level=guess.level, gifted=guess.gifted)
            result.cells[i] = Cell(state="Occupied", bee=bee, fixed=cell.fixed)
    return result
