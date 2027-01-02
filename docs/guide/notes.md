# Notes

While you work on a game you learn where things are: which class holds the gold, which instance the player is, which method adds experience or puts an item in the inventory. **View → Notes …** keeps that per game, in a small window you can dock beside the main window.

<figure markdown="span">
  ![Notes](../assets/screenshots/game-notes-dark.webp#only-dark)
  ![Notes](../assets/screenshots/game-notes-light.webp#only-light)
  <figcaption>Notes on the test game, docked beside the scanner, in the preview.</figcaption>
</figure>

## Opening the notes of a game

- With a game attached, **View → Notes …** opens its notes.
- Without one, Grembyte first asks for the game: the list holds every game it has saved (a game is saved once Grembyte attaches to it), with the number of its notes. Double-click a game or choose **Open notes**. This way you can read and add to your notes while the game is not running.
- If another game is attached while the notes are open, they switch to it automatically; what you wrote for the previous one is saved first. If that fails, Grembyte asks whether to discard the changes; otherwise the notes stay with the previous game.
- With the notes open, **View → Notes …** again switches them to the attached (or chosen) game.

Like a program's other entries, the notes belong to one program path: a game started under two Proton versions has two sets of notes (see [What Grembyte keeps per game](data.md#what-grembyte-keeps-per-game)).

## Writing

The first two tabs share one Markdown note. The third holds a separate [achievement roadmap](#achievement-roadmap).

- **Write** – the text in Markdown, a few characters that format it: `## Gold` is a heading, `- ` starts a list, `` `AddGold(int)` `` marks code. The [Markdown reference](../reference/markdown.md) lists what the preview understands.
  While you type, the Markdown is colored: headings bold, the formatting characters (`#`, `*`, backticks) dimmed, code and links in their own color. Code blocks marked `js`, `ts` or `json` are colored as JavaScript, `c` or `cpp` as C (see [Code](../reference/markdown.md#code)). The colors follow the theme.
- **Preview** – the text formatted, as on GitHub: headings, lists, tables, code, task lists with check boxes, in the colors of the theme (code blocks colored like in the Write tab, shaded table headers). Links open in your browser.

Grembyte saves both notes

- about two seconds after you stop typing,
- when you click **Save** or press ++ctrl+s++ (this always saves, even when nothing changed),
- when the window closes (also with ++esc++), when it switches to another game, and when Grembyte quits.

The text beside the buttons says whether there are unsaved changes or when the notes were saved last. If the notes cannot be saved (for example because the database is locked), closing the window asks whether to discard the changes; **Cancel** keeps it open with your text.

## Achievement Roadmap

Open **Achievement Roadmap** to track the achievements you earn in the game. Click an entry or focus it and press ++space++ to check or uncheck it. The counter shows your progress. **Hide unlocked** leaves only the goals you still have to complete. These check marks are personal notes and have no effect on the game or your platform account.

<figure markdown="span">
  ![Achievement roadmap](../assets/screenshots/game-notes-roadmap-dark.webp#only-dark){ width="480" }
  ![Achievement roadmap](../assets/screenshots/game-notes-roadmap-light.webp#only-light){ width="480" }
  <figcaption>The counters track achievements and collectibles separately. The total includes every checkbox.</figcaption>
</figure>

The roadmap displays [Markdown](../reference/markdown.md), including tables, lists, quotes and formatting inside tasks. Click a web link to open it in your browser. [Jump links](../reference/markdown.md#roadmap-links) take you to another section of the roadmap. Following a link to a hidden section clears **Hide unlocked** so you can see the target.

Choose **Edit** to write or reorder the list. Use one Markdown task per line. A dash with spaces on both sides separates the name from an optional hint. Use a unique name for each achievement so that imports can match it. Headings group the tasks by chapter.

```markdown
[Go to the mines](#mines)

## Chapter 1 · The village
- [x] **A01 · Setting out** – Leave the village.
- [ ] **C01** Pick up the coin beside the gate.

<a id="mines"></a>

## Chapter 2 · The mines
- [ ] **A02 · A way in** – Find the key to the abandoned mine.
```

Choose **Show list** to return to the checkboxes. Ticking a box changes `[ ]` to `[x]` in the roadmap. To clear just the roadmap, erase its text and save.

### Progress by category

Click the sliders button beside **Edit** to open **Progress by category**. Enter one prefix and label per line. For the example above, use

```text
A = Achievements
C = Collectibles
```

The example shows **1/2** achievements, **0/1** collectibles and **Total 1/3**. Prefixes use letters followed immediately by the task number. Matching ignores case. Tasks without a matching prefix still count towards the total. Clear the category list to keep only the overall counter.

Grembyte saves these labels separately from the Markdown and includes them in the game export. An import keeps your local categories if you already have some.

## Docking

**Pin to main window** docks the notes as a tab at the right of the main window, **Detach** gives them a window of their own again; the next time they open the same way (see [Docking windows](tools.md#docking-windows)). Unlike the game's tools, the notes stay open when the game ends or another program is chosen.

## What to write down

Notes are free text; a layout that works well:

```markdown
## Gold
- Class `PlayerInventory`, field `gold` (int)
- `PlayerInventory:AddGold (int)` – call it from a script, see script *Gold*

## Experience
- `CharacterStats:AddExperience (int, bool)`, second argument `false`

## Items
- `Inventory:AddItem (ItemDefinition, int)`, items from `GameDatabase.items`

## Open
- [ ] What resets the stamina?
```

Names of classes, methods and fields can be copied from the [catalog](../engines/index.md#catalog) and the [object inspector](../engines/index.md#object-inspector) (context menu **Copy cell** or **Copy row**).

## Export, import and deleting

Both notes are part of a game's [export](data.md#export-and-import). To import a roadmap, choose **File → Import game data …**, open the JSON file, select the saved game and use **Mix**. **Replace** would also clear the game's addresses, pointer scans, hooks, method hooks, favorites, scripts and script groups.

Grembyte merges notes with the same title in either mode.

- For ordinary notes, Grembyte appends new sections separated by horizontal rules (`---`).
- For the note titled `Achievement-Roadmap` in the JSON file, Grembyte matches achievements by name. A check mark in either copy counts as unlocked. Existing hints and order stay as you wrote them. New achievements are added to their sections.

**File → Delete saved entries …** has a column for notes that covers both notes together (see [Cleaning up](data.md#cleaning-up)).
