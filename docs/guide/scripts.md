# Scripts

Scripts are JavaScript function bodies that run on the game's main thread and can call its methods: give the player health every few seconds, set an attribute after loading, or run a cheat function by hand. They live in the **Scripts** tab next to **Hooks**, are stored per program and restored when that program is attached. **New …** and **Edit** open the [script editor](#the-script-editor) with the code, schedule, parameters and [overlay settings](#kde-overlay).

<figure markdown="span">
  ![Scripts tab](../assets/screenshots/scripts-tab-dark.webp#only-dark)
  ![Scripts tab](../assets/screenshots/scripts-tab-light.webp#only-light)
  <figcaption>Scripts for an Unreal game with their schedule, and the script log below.</figcaption>
</figure>

**Run now** runs the selected script at once, asking for its parameters. Click the switch in **Status** or focus it and press ++space++ to pause or resume a script. It does the same as **Pause** and **Resume**. Grembyte remembers this setting for the next start. Turning a script off stops its schedule or its manual hotkey. Changes the script has already made in the game stay in place.

**Remove** deletes a script. The context menu also has **Create copy**. Below the table the script log shows what scripts write with `ctx.log` and what they return. **Inspect** behind a returned object opens it in the [object inspector](../engines/index.md#object-inspector), and **Clear** empties the log.

## Script groups

Use **Groups …** to run several saved scripts with one hotkey. For example, after loading a save, you might want to restore the player's health once and keep a damage bonus active.

1. In **Scripts → Groups …**, click **New …**. Give the group a name such as *After loading* and an optional hotkey such as ++ctrl+f1++. Choose a combination the game, other groups and individual scripts do not use.
2. Select a script below the table and click **Add**. Add the other scripts and use the arrows to put the steps in order.
3. Choose the action for each repeating script. Leave **Continue with the next script on error** checked if the remaining steps can run independently. Clear it to stop at the first failure.
4. Click **Save**. Once the game has finished loading, press the hotkey with the game in focus or select the group and click **Run now**. You decide when to run the group after each load.

<figure markdown="span">
  ![Script group editor](../assets/screenshots/script-group-dark.webp#only-dark){ width="600" }
  ![Script group editor](../assets/screenshots/script-group-light.webp#only-light){ width="600" }
  <figcaption>Ctrl+F1 restores health and enables the repeating damage script.</figcaption>
</figure>

| Action | Effect |
| --- | --- |
| **Run once** | Runs any script immediately with its default parameters, even when paused. A delayed script runs without waiting. |
| **Enable** | Resumes a repeating script. An active script keeps its schedule. |
| **Disable** | Pauses a repeating script. A paused script stays paused. |
| **Toggle** | Switches a repeating script between active and paused. |

Use **Enable** if you want to press the same key after every load. **Run once** executes the script's own code each time, so a script that toggles a value itself may turn it off on the next press.

Grembyte waits for each step to finish before starting the next one. Pressing the hotkey again while the group is running has no effect. If a script is already running when its **Run once** step comes up, that step fails. The log shows the individual results. The [sound and KDE overlay](settings.md) give feedback once, at the end of the group.

Groups use the original scripts. You can edit a script once, use it in several groups and keep its own hotkey. Removing a group keeps its scripts. Deleting a script removes its steps from all groups and deletes groups left empty. Groups are [saved and exported](data.md) with the game and their hotkeys also work with [grembyte-cli](launch-option.md).

Scripts reach game objects and methods through the engine adapters of [Unity and Unreal games](../engines/index.md). In a game without an adapter – a native game with an engine of its own – they work on machine code instead: see [Scripts in native games](#scripts-in-native-games).

### Group overlay

Open **Scripts → Groups …**, edit a group and select **Overlay**. Choose what to see in the game and set **Display duration** from 0.1 to 60 seconds. Each group has its own settings, also used by `grembyte-cli`.

| Content | What appears after the last step |
| --- | --- |
| **Summary** (default) | **After loading – 2/2 successful** counts calls that finished without an error. A script can succeed without changing anything. |
| **Switch state** | **Boost – Enabled** or **Boost – Disabled** when all steps agree. **Partially enabled** gives both counts. **Incomplete status** lists the available counts, including unknown states, failures and skipped steps. |
| **Individual results** | The summary followed by one line per attempted step with its name and result or status. Long lines are shortened. The log keeps the full results. |

For **Switch state**, a script can return `true` for enabled or `false` for disabled. To keep a separate result such as a counter or a value change, call [`ctx.reportState(enabled)`](../reference/script-context.md) once you have confirmed the state and return your text as usual. A script that returns early without confirming a state counts as unknown. Each group run starts with a fresh count. **Enable**, **Disable** and **Toggle** report whether the repeating script is scheduled to run.

<figure markdown="span">
  ![Group overlay with Switch state selected](../assets/screenshots/script-group-overlay-dark.webp#only-dark){ width="600" }
  ![Group overlay with Switch state selected](../assets/screenshots/script-group-overlay-light.webp#only-light){ width="600" }
  <figcaption>Switch state shows the group result for 3.5 seconds.</figcaption>
</figure>

## The script editor

The editor does not block the rest of Grembyte: while it is open you can look things up in the [object inspector](../engines/index.md#object-inspector), the [object browser](object-browser.md) or your [notes](notes.md). **Pin to main window** moves it into the **Editor** tab beside **Tracked addresses**, **Hooks** and **Scripts**: there it has the window's width, the scan area folds away while the tab is in front, and the tools [docked at the side](tools.md#docking-windows) stay beside it. **Detach** gives it a window of its own again. The tab shows only while an editor is in it.

<figure markdown="span">
  ![Script editor in the Editor tab](../assets/screenshots/script-editor-tab-dark.webp#only-dark)
  ![Script editor in the Editor tab](../assets/screenshots/script-editor-tab-light.webp#only-light)
  <figcaption>A script in the Editor tab, the object inspector of the component it changes docked beside it.</figcaption>
</figure>

- **Edit** opens the editor where the last one was: in the Editor tab or in a window. The context menu of a script also offers **Edit in a window** and **Edit in the Editor tab**, for this once.
- One script is open at a time: **Edit** on another one closes the editor first, and the editor asks before it discards changes that are not saved.
- The method hook editor works the same way, with the same entries in the context menu of a method hook. It can be open beside a script's: the Editor tab holds both as tabs.

**Save** puts the code into the running script. If the game ended meanwhile, the script is saved for the next time the game is attached; if Grembyte is attached to another game by now, the editor refuses to save and stays open, so nothing typed is lost. When the game ends or another one is attached, an editor whose content is saved closes by itself; one with changes stays open.

### Objects of the code in the inspector

While **Ctrl** is held, the lookups in the code under the mouse show as links; **Ctrl+click** opens the object they give now in the [object inspector](../engines/index.md#object-inspector), next to the editor if it is docked. Grembyte evaluates the lookup on the game's main thread, as a script runs:

- the strings in `ctx.find("Class", "Name")` – the class or the object's name – and, in Unity games, in `ctx.static("Namespace.Class.Field")`;
- a variable that holds such a lookup, also read on through fields and properties (`const stats = health.m_stats;`), `.field("…")`, `.get("…")` and `[0]`, and through other such variables – wherever the variable is used.

Only lookups are links, so a click changes nothing in the game: a variable whose value calls a method of the game (`health.GetHealth()`), uses `ctx.args` or `ctx.state`, is assigned more than once or is a loop's or callback's parameter is none. A property still runs its getter, as in the inspector. When the lookup gives no object – nothing found, a number, a text – or fails, a note at the mouse says so. It works while the script's game is attached, in Unity and Unreal games, in the script editor.

The method hook editor has no Ctrl+click, and none is planned: a method hook changes what goes into a call (its arguments) or what comes out (its result), and those exist only while the method is called – there is nothing to look up beforehand. To look at the objects a method gets and returns, the [method monitor](../engines/index.md#method-monitor) records its calls and opens their objects in the inspector.

## When a script runs

| Mode | Runs |
| --- | --- |
| **Once, after a delay** | after the configured delay, each time the script starts |
| **Repeatedly, every …** | every configured interval; the next interval starts after the previous run finished, so runs do not overlap |
| **Only when run by hand** | only when you click **Run now**, or press its hotkey in the game |

### Hotkeys

A script that runs only by hand can have a **Hotkey**, for example ++ctrl+shift+g++. Pressed while the game has the focus, it runs the script with the defaults of its parameters, without asking. This also works when the game was started through [grembyte-cli](launch-option.md), with no window open. The table shows the hotkey next to *On request*.

A script that runs **repeatedly** can have one as well: it **pauses** the script, and the next press resumes it, as the pause button does (the state is kept for the next start too). Healing the hero every few seconds, for example, only for a boss fight. The table shows the hotkey next to *Every … s*. A script that runs once after some seconds has no hotkey.

- A hotkey is one key (a letter, a digit, ++f1++ to ++f12++, ++insert++, ++delete++, ++home++, ++end++, ++page-up++, ++page-down++, ++pause++ or ++space++) with any of ++ctrl++, ++shift++, ++alt++ and ++meta++. It fires once per press, only with exactly its modifiers: ++ctrl+g++ does not fire on ++ctrl+shift+g++.
- The game gets the keys as well; Grembyte only reads them. Pick a combination the game does not use.
- A paused manual script does not react to its hotkey; a paused repeating one is resumed by it.
- Once the script has run, a short **sound** says how it went (pausing and resuming a repeating script sound as switching off and on), so a hotkey is heard in a fullscreen game too: one for success, one for an error. A script that returns `true` or `false` sounds as switched on or off, each its own way; a toggle that changes a value on the first press and restores it from `ctx.state` on the second can say which it did:

    ```js
    ctx.state.on = !ctx.state.on;
    stats.Speed = ctx.state.on ? 2 : 1;
    return ctx.state.on;
    ```

    The sounds are the freedesktop sound theme's (`bell`, `dialog-warning`, `device-added`, `device-removed`), played by Grembyte through `pw-play` or `paplay`, not by the game. They sound also when the desktop's notification sounds are muted: [Settings](settings.md) → *Sound when a hotkey ran its script* turns them off, `grembyte-cli --no-sound` for one launch.
- On Linux, Grembyte reads the keyboard through X11. Games under Wayland run through XWayland, so this covers native games and Proton alike. A game that is a Wayland client itself is not seen.

### KDE overlay

On KDE Plasma, pressing a manual script's hotkey briefly shows its name and status, for example **Speed – Enabled**. To see an achievement counter while you play, open **Edit → Overlay**, select **Show script result** and save. This choice applies to the script's own hotkey in both Grembyte and [grembyte-cli](launch-option.md).

<figure markdown="span">
  ![Show script result selected in the Overlay tab](../assets/screenshots/script-editor-overlay-dark.webp#only-dark){ width="650" }
  ![Show script result selected in the Overlay tab](../assets/screenshots/script-editor-overlay-light.webp#only-light){ width="650" }
  <figcaption>With <code>return "7/10 shocks";</code> in the Code tab, F9 shows <strong>Progress – 7/10 shocks</strong>.</figcaption>
</figure>

- **Show script status** is the default. The overlay shows **Enabled** for `true`, **Disabled** for `false`, **Completed** for other successful runs and **Failed** on error.
- **Show script result** uses the string the script returns. Use `return` for the text you want to see. Messages written with `ctx.log` stay in the log. The overlay fits the text on one line and shortens long results. Empty or blank strings, other types and errors use the usual status.

Set **Display duration** to give yourself more time to read a result. The default is **1.8 seconds** for new and existing scripts. Choose between 0.1 and 60 seconds in steps of 0.1 seconds. The duration is saved with the script and also applies to its status, including **Paused** and **Resumed** for a repeating script.

The sound stays the same with either choice. Individual scripts run from **Run now** or on a timer do not trigger the overlay. A [group](#group-overlay) has its own display mode and duration.

Under [Settings → General](settings.md), you can turn **KDE overlay for script hotkeys** on or off independently of the sound. Choose an **Overlay position** and click **Preview** to check it before saving.

With **KDE default** and the default duration, Plasma controls how long a single line stays visible. For a different duration or a multi-line group result, Grembyte shows a click-through window in the center of the screen with the mouse pointer. The eight edge positions always use this window at the selected edge. It requires X11 or XWayland. If the window cannot start, Plasma shows the message with its own position and timing.

## Parameters

Scripts can have parameters of the types text, number, yes/no or choice. Running an individual script by hand asks for their values. Scheduled runs, groups and hotkeys use their defaults. The script reads them from `ctx.args`.

<figure markdown="span">
  ![Script parameters](../assets/screenshots/script-params-dark.webp#only-dark){ width="560" }
  ![Script parameters](../assets/screenshots/script-params-light.webp#only-light){ width="560" }
</figure>

A choice parameter gets its options from a short JavaScript function evaluated in the game, returning values or `{label, value}` objects. The list filters as you type; **Reload options** in the run dialog runs the options code again, e.g. after the game loaded more items. The [Unreal page](../engines/unreal.md#example-a-script-with-a-choice-parameter) shows one in Gothic 1 Remake.

## Writing scripts

The script's `ctx` gives access to the game; all fields are in the [script context reference](../reference/script-context.md). Objects of the game are [wrappers](../reference/script-context.md#object-wrappers): read and write their fields and properties and call their methods as in C# (`player.Heal(10)`). A returned object is shown as the result and can be opened in the object inspector.

While you type, the code field offers the fields of `ctx` that the attached game's engine has, Frida's pointer methods and the JavaScript keywords; **Ctrl+Space** opens the list by hand. See [completion](../reference/javascript.md#completion).

```js title="Heal the player by 10 health (GrembyteQuest, Unity Mono)"
const player = ctx.static("GrembyteQuest.GameState.Current").Player;
return `Healed ${player.Heal(10).toFixed(1)} health`;
```

```js title="Keep an attribute at a value (Unreal, Gameplay Ability System)"
const might = ctx.gas.get("Might");
if (might && might.base < 14) ctx.gas.setBase("AttributeSetCore.Might", 14);
```

```js title="Count runs and remember state"
ctx.state.total = (ctx.state.total || 0) + 1;
ctx.log(`run ${ctx.runs + 1}, total ${ctx.state.total}`);
```

Scripts are different from [hook templates](templates.md): a template changes one value at one write, a script runs on its own and calls the game.

## Scripts in native games

Without an engine adapter Grembyte looks for a function the game calls every frame on its main thread, such as `SDL_PollEvent` or `SwapBuffers`, and runs scripts each time it returns. The first run logs which one it found. A game that exports none of the known ones, for example one with SDL linked in statically, gets an error instead.

There are no class or method names to go by, so `ctx.native` finds code by its bytes: a pattern of the function's first instructions, with `??` for the bytes that change between builds (addresses, offsets). A pattern survives game updates that leave the function alone, unlike a fixed address. The [code explorer](code-explorer.md) finds the code and copies its pattern, or a whole script skeleton. The [script context reference](../reference/script-context.md#native-code-ctxnative) lists the functions.

Native scripts run with Frida's full JavaScript API, as all scripts do: memory is read and written through `NativePointer` (`pointer.add(4).readS32()`, see [Memory at an address](../reference/script-context.md#memory-at-an-address)), and `Process`, `Module` and `Memory` are available as in any Frida script. A wrong call can crash the game: check a function's parameters in the disassembly first, and try the script by hand before giving it a timer.

An example with a real game: [Underkeep's hidden debug menu](../examples/underkeep-debug-menu.md), opened and made usable by two native scripts.

<small>Gothic 1 Remake is named on this page only to illustrate how Grembyte works. All game names, trademarks and game content belong to their respective owners. Grembyte is not affiliated with, endorsed or sponsored by them.</small>
