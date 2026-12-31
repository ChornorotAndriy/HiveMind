# HiveMind

**English** | [Русский](#русский) | [Screenshots](#screenshots) | [Run](#run)

HiveMind is a Windows app for Bee Swarm Simulator. Start with a screenshot of your hive, try out bee swaps and find a field where you can work on several quests at once.

HiveMind processes screenshots and saves profiles on your computer. You don't need to log in to Roblox.

![Hive Analyzer showing a 45-bee hive with Gummy Bee selected](docs/screenshots/hive-analyzer.png)

## Features

**Hive Analyzer** - check bee levels and gifted bonuses, then try out swaps in a draft of your hive.

**Hive Scanner** - import your hive from a screenshot and correct any bees or levels the scanner missed.

**Smart Quest Assistant** - see which fields help with the most objectives across your active quests.

**Hive Combo Helper** - check which bees are already in the right spots and what you need to move to complete a combo.

**Amulet Analyzer** - compare your current amulet with a new one and see which stats matter for your hive.

**Stats** - log your honey and time spent farming to see how much honey you earn per hour.

## Import your hive

1. Take a screenshot with the whole hive in view. Make sure the level numbers are easy to read.
2. Paste it into HiveMind with `Ctrl+V`, drop the file into the window or click **Add Screenshot**. You can also use **Capture Area** to select the hive on your screen.
3. Recognition starts automatically. If another hive is in the shot, drag a box around yours and click **Crop** to scan it again. Use **Recognize** to repeat the scan manually.
4. Check each bee and its level against the screenshot. Make sure gifted bees are marked **Gifted**. You can fill in details marked `Unknown` or `?` by hand.
5. If the screenshot shows your whole hive and every bee is identified, check **This is the entire hive** to update the hive size. For a partial screenshot, use **Align** to select the first visible cell.
6. If the screenshot conflicts with saved details, HiveMind keeps the saved values by default. Check **Replace conflicting saved details** to use the new values instead.
7. Click **Review Changes** to see what will change in your profile, then click **Save Changes**. Use **Undo Import** to undo the last import.

## Run

Open PowerShell in the project folder and choose one of the two methods below.

### With [uv](https://docs.astral.sh/uv/) (recommended)

`uv` usually installs dependencies much faster than `pip`. This command sets up the environment and starts HiveMind.

```powershell
uv run --python 3.12 --with-requirements requirements.txt python main.py
```

### With venv and pip

Make sure `python` runs Python 3.12. Create and activate a virtual environment, then install the dependencies and start HiveMind.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

In a new PowerShell window, run `.\venv\Scripts\Activate.ps1` and then `python main.py`.

## Stack

Python 3.12, PySide6, Pydantic, SQLite, OpenCV, NumPy and RapidOCR.

# Русский

[English](#hivemind) | **Русский** | [Скриншоты](#screenshots) | [Запуск](#запуск)

HiveMind - приложение для Bee Swarm Simulator на Windows. Вставь скриншот улья, чтобы не расставлять пчёл вручную. Дальше можешь прикинуть, кого заменить, сравнить амулеты или выбрать поле, где за один заход продвинешься сразу в нескольких квестах.

Скриншоты обрабатываются на твоём компьютере. Профили хранятся там же. Входить в Roblox не нужно.

## Что умеет HiveMind

**Hive Analyzer** - открой [карту улья](docs/screenshots/hive-analyzer.png), проверь уровни пчёл и бонусы от одарённых пчёл. В черновике можно попробовать разные перестановки.

**Hive Scanner** - перенеси улей со скриншота и поправь виды пчёл или уровни, если сканер где-то ошибся.

**Smart Quest Assistant** - подскажет, где фармить сразу для нескольких квестов. Например, в Pine Tree Forest можно собирать синюю пыльцу для двух квестов и Goo для третьего.

**Hive Combo Helper** - узнай, какие пчёлы уже стоят на своих местах и кого нужно переставить, чтобы собрать комбо.

**Amulet Analyzer** - сравни новый амулет с тем, который носишь сейчас, и посмотри, какие бонусы полезнее для твоего улья.

**Stats** - укажи, сколько мёда ты собрал и сколько времени потратил на фарм. На графике увидишь, сколько мёда выходит в час.

## Как перенести улей со скриншота

1. Сделай скриншот так, чтобы улей целиком попал в кадр, а цифры уровней хорошо читались.
2. Вставь скриншот в HiveMind через `Ctrl+V`, перетащи файл в окно или нажми **Add Screenshot**. Ещё можно нажать **Capture Area** и выделить улей прямо на экране.
3. Распознавание начнётся автоматически. Если в кадр попал соседний улей, выдели свой и нажми **Crop**. Сканер заново проверит выделенную область. Чтобы запустить сканирование ещё раз, нажми **Recognize**.
4. Сверь виды и уровни пчёл со скриншотом. Проверь, что у одарённых пчёл стоит **Gifted**. Пропуски с пометкой `Unknown` или `?` можно заполнить вручную.
5. Если улей целиком в кадре и все виды пчёл указаны, поставь галочку **This is the entire hive**, чтобы обновить размер улья. Если видна только часть улья, нажми **Align** и укажи первую видимую ячейку.
6. Если данные на скриншоте отличаются от тех, что уже есть в профиле, HiveMind оставит прежние значения. Чтобы заменить их новыми, поставь галочку **Replace conflicting saved details**.
7. Нажми **Review Changes** и проверь, что изменится в профиле. Если всё верно, нажми **Save Changes**. Отменить последний импорт можно кнопкой **Undo Import**.

## Запуск

Открой PowerShell в папке проекта и выбери один из двух способов запуска.

### Через [uv](https://docs.astral.sh/uv/) (рекомендуется)

`uv` обычно устанавливает зависимости намного быстрее, чем `pip`. Одной команды хватит, чтобы подготовить окружение и запустить HiveMind.

```powershell
uv run --python 3.12 --with-requirements requirements.txt python main.py
```

### Через venv и pip

Убедись, что команда `python` запускает Python 3.12. Сначала создай и активируй виртуальное окружение, затем установи зависимости и запусти HiveMind.

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

Когда снова откроешь PowerShell в папке проекта, выполни `.\venv\Scripts\Activate.ps1`, а затем `python main.py`.

## Технологии

Python 3.12, PySide6, Pydantic, SQLite, OpenCV, NumPy и RapidOCR.

## Screenshots

### Hive Scanner

Reviewing a 45-cell hive before import / Проверка улья из 45 ячеек перед импортом

![Hive Scanner showing a sample hive and the bees it recognized](docs/screenshots/hive-scanner.png)

### Smart Quest Assistant

Four objectives in Pine Tree Forest / Четыре цели в Pine Tree Forest

![Smart Quest Assistant ranking fields for three active quests](docs/screenshots/quest-assistant.png)

### Hive Combo Helper

All four bees match the Bubblegum Grenades combo / Все четыре пчелы на своих местах для комбо Bubblegum Grenades

![Hive Combo Helper showing a complete Bubblegum Grenades layout](docs/screenshots/hive-combo-helper.png)

### Amulet Analyzer

Comparing two Supreme Star amulets / Сравнение двух амулетов Supreme Star

![Amulet Analyzer comparing stats for a blue hive](docs/screenshots/amulet-analyzer.png)
