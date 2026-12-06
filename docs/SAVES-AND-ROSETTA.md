# Saves: formats, freshness and text saves

Back to the [README](../README.md). Related: [installation reference](INSTALL.md),
[known issues](KNOWN-ISSUES.md), [architecture](ARCHITECTURE.md).

Co-Pilot and the game are two separate programs. They never talk to each other: the
game writes a save file, and Co-Pilot reads it. This page explains which saves can be
read, how to make the game write them, and how to tell that an answer is up to date.

## Which saves can be read

| Save | Read? |
|---|---|
| A text save (the file starts with `HOI4txt`) | Yes |
| A compressed text save (a ZIP file that holds one `gamestate` text) | Yes. It is read in memory and never unpacked to disk. |
| A binary save (the file starts with `HOI4bin`) | No. This is the game's default and the only format of Ironman. It is recognised and answered with `BINARY_SAVE`. |

Co-Pilot does not decode or convert binary saves, and it does not pick readable words
out of them: numbers taken from a format it does not understand would be guesses.
Ironman campaigns therefore cannot be read, and switching to text saves does not
change that.

`hoi4_list_saves` shows every save in the save folders with its format, so the
assistant can tell you which ones are readable.

## Switching to text saves

The game writes binary saves unless a line in its `settings.txt` says otherwise. The
MCP server never changes that file. You do it once, with a command you run yourself:

1. **Close the game.** It rewrites `settings.txt` when it exits.
2. Look at the change first. In the Co-Pilot folder run

   ```sh
   .venv/bin/hoi4-copilot configure-text-saves
   ```

   on macOS and Linux, or on Windows

   ```bat
   .venv\Scripts\hoi4-copilot.exe configure-text-saves
   ```

   This only prints what would change.
3. Apply it by adding `--apply` to the same command. It writes `save_as_binary=no`
   and keeps a copy of the previous file next to it. If the file cannot be written
   (read-only, or the game is still open) it stops with `SETTINGS_NOT_WRITABLE` and
   changes nothing.
4. Start the game, load your campaign and **save once more** under a new name. The
   setting only affects saves made from now on; existing saves keep their format.

If the game keeps writing binary saves after this, the campaign is an Ironman
campaign, or the game was open while the setting was changed. Renaming a file or
changing its ending does not help.

To go back, remove the line `save_as_binary=no` from `settings.txt` or restore the
copy.

## Which save is used

Without a name, Co-Pilot uses **the newest file** in the save folders, judged by the
time the file was last written. That includes autosaves.

- If the newest file is binary or damaged, the answer is an error that names it. An
  older text save is offered, never used silently: an answer about last week's save
  that looks like an answer about today would be worse than no answer.
- To read another save, ask for it by name ("use my save Spain_1939"). The assistant
  passes the file name, or the id that `hoi4_list_saves` shows, as `save_name`.
- Copying or restoring files changes their time stamps. When you keep several
  campaigns, check the country and the in-game date at the top of the answer.
- Saves kept somewhere else (a second folder, a cloud folder) are found when that
  folder is listed in `HOI4_SAVE_DIRS`
  ([settings](INSTALL.md#settings)).

## How fresh an answer is

Every answer that reads a save starts with the save it used:

```json
"save": {"file": "Spain_1940.hoi4", "date": "1940.8.1.1", "player": "SPR", "age": "3 min"}
```

`date` is the in-game date and `age` is how long ago the file was written.

- A save older than ten minutes is marked `"stale": true` and carries the warning
  `STALE_SAVE`. Ten minutes is fixed; there is no setting for it. A stale save is still
  answered. It only means: this may not be what is on your screen now.
- A save whose time lies ahead of the computer's clock has no age and carries the
  warning `SAVE_TIME_IN_FUTURE`. This happens with files copied from another computer
  or after the clock was changed.
- Age says when the file was written, not that the game has moved on since. If you
  paused and saved an hour ago, the save is "old" and still exact.

Co-Pilot cannot make the game save. **Save in the game** (or wait for an autosave)
**whenever you want advice on the current situation.**

## What a save can and cannot tell

A save is a complete record of the campaign, but not of everything the game shows.

- **Missing means unknown.** A value the save does not hold is left out of the answer.
  It is never shown as zero. An empty list is different: it means the save was read
  and shows none. The assistant is told to keep the two apart.
- **Some numbers exist only while the game runs**: current stability and war support
  (the save holds the base values), the supply flow, front lines as drawn, the air
  superiority shown in the air window. Co-Pilot gives estimates for some of them and
  says what the estimate leaves out. [Known issues](KNOWN-ISSUES.md) has the list.
- **A save holds more than you can see in game.** It contains the exact state of every
  country, including what your intelligence network would not show you. The assistant
  is asked to say so when its advice relies on such information. If you want to play
  without it, tell the assistant not to look at other countries' details.
- **Mods are not read.** The save of a modded campaign is read, but rules and names
  come from the unmodded game ([details](KNOWN-ISSUES.md#mods)).

## macOS, Apple Silicon and Rosetta

On a Mac with Apple Silicon the game itself runs through Rosetta, Apple's translation
layer for Intel programs. Co-Pilot does not need Rosetta and does not care how the
game runs: it only reads the files the game writes. Use an ordinary, native Python as
described in the [macOS guide](MACOS.md).

## Limits

A save may be up to 512 MiB (also after unpacking a compressed one). A save that is
still being written is read a second time and, if it keeps changing, answered with
`SAVE_CHANGING`: wait until the game has finished saving and ask again. The other
limits are listed in [Known issues](KNOWN-ISSUES.md#limits).
