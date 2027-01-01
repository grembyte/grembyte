# Saving, export and import

## What Grembyte keeps per game

Grembyte identifies a game by its program and keeps for it:

- tracked addresses with their pointer chains and frozen values,
- hooks and method hooks,
- scripts and [script groups](scripts.md#script-groups),
- [Markdown notes and an achievement roadmap](notes.md),
- favorites and the chosen assemblies,
- catalogs read from Unity and Unreal games (in a cache in Grembyte's data folder, see [files](../reference/files.md)), so the catalog also opens offline.

Hook templates and settings are shared by all games. Everything lives in one SQLite database; [Files and environment](../reference/files.md) says where.

When the attached game exits, Grembyte resets the window within a second: scans, watches, freezing and hooks stop; stored addresses and hooks are kept and loaded again the next time you attach.

## Export and import

**File → Export game data …** writes the saved game data to a JSON file. Each program path includes its addresses, hooks, method hooks, favorites, scripts, script groups and notes, plus the templates its hooks were created from. The candidate chains of pointer scans are only exported when you ask for them, since they can be large.

<figure markdown="span">
  ![Export](../assets/screenshots/game-export-dark.webp#only-dark){ width="640" }
  ![Export](../assets/screenshots/game-export-light.webp#only-light){ width="640" }
</figure>

**File → Import game data …** puts the entries of a file into one saved program, whatever path they were exported from – useful when a game moved, or for another computer. It either replaces what the program holds or mixes the file's entries in, leaving out those it holds already. A template in the file is linked to a local one with the same name and code, otherwise added (under a new name if the name is taken).

**Mix** keeps existing script groups with the same name. Imported groups refer to the matching scripts in the target program, including scripts with the same name and code already there. If a group hotkey conflicts with another assignment, the existing assignment takes priority. You can assign a free key in **Scripts → Groups …**. **Replace** clears the target's groups along with its scripts, even when the file predates groups.

Both **Mix** and **Replace** keep your notes. Grembyte adds notes with new titles and appends any new sections between horizontal rules (`---`) to ordinary notes with matching titles. For the [achievement roadmap](notes.md#achievement-roadmap), it combines check marks by achievement name and adds new tasks. Use **Mix** for a roadmap file to keep the rest of the game's data.

## Where exports go

Every export – game data, the [bug report](tools.md#log-and-activity), a text from the text viewer, an object saved from the [object inspector](../engines/index.md#object-inspector) – starts in the folder you saved the last one to. The first time that is your home folder, on Windows your documents folder.

## Cleaning up

- **File → Delete saved entries …** deletes chosen addresses, pointer scans, hooks, method hooks, favorites, scripts, script groups or notes of saved programs, or the programs altogether. Tick the entries per program. The box in front of a row ticks all its entries. For several selected rows (Ctrl or Shift), the space key ticks their entries, a second time their program too, a third time nothing. Deleting addresses also deletes their pointer scans. Deleting scripts also deletes their groups. You can delete the groups alone to keep the scripts. **Remove process** deletes the program with all its entries and its assembly selection. It is saved anew when you attach to it again.
- **File → Compact database …** frees the space of deleted entries (e.g. large pointer scans) that SQLite otherwise keeps in the file.
- **Obsolete pointer scans** are offered for deletion after the start: scans whose filtering left no candidates, scans of entries with a pointer that were not filtered for 7 days, and scans not filtered for 60 days. Untick the ones to keep; they are offered again only after they were filtered or scanned anew. Grembyte compacts the database afterwards. Pointer scans are stored compressed; scans of older versions are converted once at the first start.
