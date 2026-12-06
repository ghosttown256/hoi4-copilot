# Install on macOS

This guide takes you from nothing to your first campaign briefing. Allow about ten
minutes. You need:

- Hearts of Iron IV on this Mac;
- an AI assistant app that can use local tools, for example **Claude Desktop**
  ([other apps](CLIENTS.md));
- an internet connection for the downloads.

Nothing in these steps changes your game or your saves. The one game setting that is
changed (step 5) is shown to you first and backed up.

Co-Pilot runs on Apple Silicon and Intel Macs. The game itself runs through Rosetta on
Apple Silicon; that makes no difference, because Co-Pilot only reads the files the game
writes ([background](SAVES-AND-ROSETTA.md)).

## 1. Install Python

Co-Pilot is written in Python. The Python that comes with macOS is too old, so install a
current one:

1. Open <https://www.python.org/downloads/> and download Python for macOS
   (3.15 or newer is recommended; 3.11 is the oldest that works).
2. Open the downloaded `.pkg` file and click through the installer.
3. Check it: open **Terminal** (press ⌘ Space, type `Terminal`, press Return) and type

   ```sh
   python3 --version
   ```

   You should see `Python 3.15.2` or similar. If it shows 3.9, close Terminal, open it
   again and retry.

If you use Homebrew, `brew install python` works just as well.

## 2. Download Co-Pilot

1. Download the ZIP: on the [project page](https://github.com/ghosttown256/hoi4-copilot)
   click the green **Code** button, then **Download ZIP**
   ([direct link](https://github.com/ghosttown256/hoi4-copilot/archive/refs/heads/main.zip)).
2. Double-click the ZIP in Finder to unpack it, then move the unpacked folder to a place
   where it can stay, for example your Documents folder.

   Your assistant starts Co-Pilot from this folder every time, so do not leave it in
   Downloads if you tidy that folder, and do not move it later (if you do, run the
   installer again).
3. Open the folder. You should see `install-macos.command` and `README.md`.

## 3. Run the installer

Double-click **`install-macos.command`**. A Terminal window opens and shows five steps.

- If macOS says the file **cannot be opened because it is from an unidentified
  developer** (or that Apple could not check it), use the Terminal way below instead. It
  does exactly the same thing, and macOS does not block it.

**The Terminal way.** Open Terminal, type `cd ` (with a space after it), drag the
Co-Pilot folder from Finder into the Terminal window, and press Return. Then type:

```sh
python3 scripts/install.py
```

The first run downloads about 30 MB of Python packages into the folder. A successful run
looks like this (your version numbers and folders will differ):

```text
1/5  Python 3.15.2
2/5  Preparing the private Python environment (.venv) ...
3/5  Installing the packages (needs the internet the first time; this can take a minute) ...
     Installed the tested set from requirements.lock.
4/5  Testing the installed server with the sample campaign ...
     Passed: the sample campaign was read as SPR on 1940.8.1.1; 27 tools; Co-Pilot 1.1.0.
     Advisor skill for upload: skill-zips/hoi4-play-advisor.zip
5/5  Looking for your game and saves ...
     Save folder: found      /Users/you/Documents/Paradox Interactive/Hearts of Iron IV/save games
     Game files:  found      /Users/you/Library/Application Support/Steam/steamapps/common/Hearts of Iron IV
```

On an Intel Mac, step 3 reports "the newest compatible versions" instead of "the tested
set". That is expected: one package of the tested set is only built for Apple Silicon,
so the installer picks the newest one that fits and then runs the same test.

Then the installer asks which assistant to connect:

- Type `1` and Return for **Claude Desktop**. It shows the settings file and the entry
  it will add; type `y` and Return to write it. A backup of the file is kept next to it.
- For Claude Code, Codex or another app, type its number: the installer prints the
  exact line to paste. Details are in [Connect your assistant](CLIENTS.md).
- Press Return to finish.

**If it says "Game files: NOT FOUND"**: your game is in another Steam library, for
example on an external disk. The installer asks for the game folder. In Steam,
right-click **Hearts of Iron IV**, choose **Manage → Browse local files**, then drag
the folder that opens from the title bar of the Finder window into the Terminal window
and press Return.

**If it says "Save folder: NOT FOUND"**: start the game once so it creates the folder.
If macOS asks whether Terminal or your assistant may access the Documents folder, allow
it: that is where the game keeps its saves.

You can run the installer again at any time: it repairs and updates the installation and
keeps the settings your assistant already has. `python3 scripts/install.py --help` lists
the options.

## 4. Restart your assistant

The assistant reads its settings only when it starts.

- **Claude Desktop**: quit it completely with **Claude → Quit Claude** (⌘ Q), then open
  it again. Under **Settings → Developer** the entry `hoi4-copilot` should be listed as
  running.

## 5. Let the game write readable saves (once)

Hearts of Iron IV normally writes saves in a compact binary form that Co-Pilot cannot
read. One line in the game's `settings.txt` switches new saves to plain text.

1. Quit the game.
2. In Terminal, in the Co-Pilot folder (see "The Terminal way" above), look at what
   would change. Nothing is written yet:

   ```sh
   .venv/bin/hoi4-copilot configure-text-saves
   ```

3. If the path it shows is your game's `settings.txt`, apply it:

   ```sh
   .venv/bin/hoi4-copilot configure-text-saves --apply
   ```

   A copy of the old file is saved next to it first.

If the game's user folder is in another place and you told the installer so with
`--data-dir`, these commands need that folder too. The installer prints the complete
command at the end, under "Next steps", together with the `settings.txt` it changes:
use that one.

Two things to know:

- **Ironman saves are always binary** and cannot be read. Use a normal campaign.
- Saves made **before** this change stay binary. Load the campaign and save it again.

## 6. Save, then ask

1. Start the game, load a campaign that is not Ironman, and save it under a new name.
2. In a new chat with your assistant, ask:

   > Brief me on my latest Hearts of Iron IV save.

The answer should name your country, the save file and the in-game date. If those are
right, everything works. Co-Pilot only sees what is in the save: save again in the game
whenever you want fresh advice.

More things to ask are listed in the [README](../README.md#what-you-can-ask).

## Folders in other places

Run the installer again with the folder that is in an unusual place. Use the options
together with `--connect claude-desktop` so they are written into the assistant's
settings:

```sh
python3 scripts/install.py --connect claude-desktop --game-dir "/Volumes/Games/SteamLibrary/steamapps/common/Hearts of Iron IV"
```

| Option | Give it | When |
|---|---|---|
| `--game-dir` | The game folder (contains `common` and `localisation`) | The game is not in Steam's default library |
| `--data-dir` | The game's user folder (contains `settings.txt` and `save games`) | It is not in `Documents/Paradox Interactive/Hearts of Iron IV` |
| `--save-dir` | A folder with `.hoi4` files; repeat the option for several | Saves are kept somewhere else, for example a cloud folder |

These options are stored in the assistant's settings. Commands that you type yourself do
not read those settings, so give them the folder too, before the command name:

```sh
.venv/bin/hoi4-copilot --data-dir "/Volumes/Games/Paradox Interactive/Hearts of Iron IV" doctor
```

`doctor` shows the folders Co-Pilot uses and whether it found the game.

## Updating

1. Download the new ZIP and unpack it to a new folder next to the old one.
2. Quit your assistant, then run the installer in the new folder (step 3) and choose
   your assistant again, so its settings point at the new folder.
3. Delete the old folder.

If you got Co-Pilot with `git clone`, run `git pull` and then the installer again.

## Removing

1. In your assistant's settings, remove the entry `hoi4-copilot`
   (Claude Desktop: **Settings → Developer → Edit Config**) and restart the assistant.
2. Move the Co-Pilot folder to the Trash. Nothing else was installed outside it.
3. Optional: to go back to binary saves, delete the line `save_as_binary=no` from the
   game's `settings.txt`, or restore the backup that was made next to it.

## Problems

| What you see | What to do |
|---|---|
| "Python 3.11 or newer was not found", or "This is Python 3.9" | Install Python (step 1), open a new Terminal window and run the installer again. |
| macOS refuses to open `install-macos.command` | Use "The Terminal way" in step 3. |
| "The Python packages could not be installed" | Check the internet connection and run the installer again. |
| The assistant does not show Co-Pilot | Quit the assistant completely (⌘ Q) and open it again. Then check **Settings → Developer**. |
| The assistant answers `NO_SAVES` | The save folder is empty or elsewhere. Save once in the game, or see [Folders in other places](#folders-in-other-places). |
| The assistant answers `BINARY_SAVE` | The newest save is binary. Do step 5, then save again in a campaign that is not Ironman. |
| Names, rules or the map are missing from answers | The game folder was not found. Run the installer again with `--game-dir` (see above). |
| An "Operation not permitted" error for the Documents folder | Allow the assistant (or Terminal) to access Documents in **System Settings → Privacy & Security → Files and Folders**. |

More help: [Installation reference and troubleshooting](INSTALL.md#troubleshooting).
