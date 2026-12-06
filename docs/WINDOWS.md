# Install on Windows

This guide takes you from nothing to your first campaign briefing. Allow about ten
minutes. You need:

- Hearts of Iron IV on this PC;
- an AI assistant app that can use local tools, for example **Claude Desktop**
  ([other apps](CLIENTS.md));
- an internet connection for the downloads.

Nothing in these steps changes your game or your saves. The one game setting that is
changed (step 5) is shown to you first and backed up.

## 1. Install Python

Co-Pilot is written in Python, so Python has to be on the PC.

1. Open <https://www.python.org/downloads/> and download Python for Windows
   (3.15 or newer is recommended; 3.11 is the oldest that works).
2. Run the download and accept the suggested options.
3. Check it: open the **Start** menu, type `PowerShell`, press Enter, then type

   ```powershell
   py --version
   ```

   You should see `Python 3.15.2` or similar. If Windows answers that `py` is not
   recognised, close PowerShell, open it again and retry; if it still fails, run the
   Python download again.

## 2. Download Co-Pilot

1. Download the ZIP: on the [project page](https://github.com/ghosttown256/hoi4-copilot)
   click the green **Code** button, then **Download ZIP**
   ([direct link](https://github.com/ghosttown256/hoi4-copilot/archive/refs/heads/main.zip)).
2. In File Explorer, right-click the ZIP, choose **Extract All…** and extract it to a
   short folder that you will keep, for example `C:\HOI4-Copilot`.

   Your assistant starts Co-Pilot from this folder every time, so do not leave it in
   Downloads if you tidy that folder, and do not move it later (if you do, run the
   installer again).
3. Open the extracted folder until you see `install-windows.bat` and `README.md`.

## 3. Run the installer

Double-click **`install-windows.bat`**.

- If a blue box says **"Windows protected your PC"**, click **More info**, then
  **Run anyway**. Windows shows this for every script that came from the internet; the
  file is a short text file that you can open in Notepad to see what it does.
- A black window opens and shows five steps. The first run downloads about 30 MB of
  Python packages into the folder.

A successful run looks like this (your version numbers and folders will differ):

```text
1/5  Python 3.15.2
2/5  Preparing the private Python environment (.venv) ...
3/5  Installing the packages (needs the internet the first time; this can take a minute) ...
     Installed the tested set from requirements.lock.
4/5  Testing the installed server with the sample campaign ...
     Passed: the sample campaign was read as SPR on 1940.8.1.1; 27 tools; Co-Pilot 1.1.0.
     Advisor skill for upload: skill-zips\hoi4-play-advisor.zip
5/5  Looking for your game and saves ...
     Save folder: found      C:\Users\you\Documents\Paradox Interactive\Hearts of Iron IV\save games
     Game files:  found      C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV
```

Then the installer asks which assistant to connect:

- Type `1` and Enter for **Claude Desktop**. It shows the settings file and the entry it
  will add; type `y` and Enter to write it. A backup of the file is kept next to it.
- For Claude Code, Codex or another app, type its number: the installer prints the
  exact line to paste. Details are in [Connect your assistant](CLIENTS.md).
- Press Enter to finish.

**If it says "Game files: NOT FOUND"**: your game is in another Steam library, for
example on drive D. The installer asks you to paste the game folder. In Steam,
right-click **Hearts of Iron IV**, choose **Manage → Browse local files**, click the
address bar of the window that opens, copy the path, paste it into the installer window
(right-click pastes) and press Enter.

**If it says "Save folder: NOT FOUND"**: start the game once so it creates the folder.
If your Documents folder is redirected (OneDrive), see
[Folders in other places](#folders-in-other-places).

You can run the installer again at any time: it repairs and updates the installation and
keeps the settings your assistant already has.

<details>
<summary>Prefer typing to double-clicking?</summary>

Open the folder in File Explorer, click the address bar, type `powershell` and press
Enter. Then:

```powershell
py scripts\install.py
```

`py scripts\install.py --help` lists the options, for example `--connect claude-desktop`
or `--game-dir "D:\SteamLibrary\steamapps\common\Hearts of Iron IV"`.

</details>

## 4. Restart your assistant

The assistant reads its settings only when it starts.

- **Claude Desktop**: closing the window is not enough. Right-click the Claude icon in
  the notification area (next to the clock) and choose **Quit**, then open Claude again.
  Under **Settings → Developer** the entry `hoi4-copilot` should be listed as running.

## 5. Let the game write readable saves (once)

Hearts of Iron IV normally writes saves in a compact binary form that Co-Pilot cannot
read. One line in the game's `settings.txt` switches new saves to plain text.

1. Close the game.
2. Open PowerShell in the Co-Pilot folder (click the address bar in File Explorer, type
   `powershell`, press Enter).
3. Look at what would change. Nothing is written yet:

   ```powershell
   .\.venv\Scripts\hoi4-copilot.exe configure-text-saves
   ```

4. If the path it shows is your game's `settings.txt`, apply it:

   ```powershell
   .\.venv\Scripts\hoi4-copilot.exe configure-text-saves --apply
   ```

   A copy of the old file is saved next to it first.

If the game's user folder is in another place and you told the installer so with
`--data-dir` (for example because OneDrive moved Documents), these commands need that
folder too. Under **Next steps**, use the installer’s command for your terminal and check
the `settings.txt` path shown below it.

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

Run the installer again with the folder that is in an unusual place. Use the same
options together with `--connect claude-desktop` so they are written into the
assistant's settings:

```powershell
py scripts\install.py --connect claude-desktop --game-dir "D:\SteamLibrary\steamapps\common\Hearts of Iron IV"
```

| Option | Give it | When |
|---|---|---|
| `--game-dir` | The game folder (contains `common` and `localisation`) | The game is not in Steam's default library |
| `--data-dir` | The game's user folder (contains `settings.txt` and `save games`) | Documents is redirected, for example to OneDrive |
| `--save-dir` | A folder with `.hoi4` files; repeat the option for several | Saves are kept somewhere else, for example a cloud folder |

To find the Documents folder Windows really uses, type this in PowerShell:

```powershell
[Environment]::GetFolderPath('MyDocuments')
```

The game's user folder is `Paradox Interactive\Hearts of Iron IV` inside it.

### Commands for PowerShell and Command Prompt

The installer includes your custom folders in the commands it prints. When you enter a
command yourself, pass those folders before the command name. If the installer shows
**PowerShell** and **Command Prompt** headings, use the line for your terminal and keep
the quotes as printed.

For example, if your game's `settings.txt` is in `D:\My $Campaigns`, you can check that
Co-Pilot finds it by running `doctor` from the Co-Pilot folder. In **PowerShell**, single
quotes keep the dollar sign in the folder name.

```powershell
.\.venv\Scripts\hoi4-copilot.exe --data-dir 'D:\My $Campaigns' doctor
```

In **Command Prompt** (`cmd.exe`), use double quotes.

```bat
.\.venv\Scripts\hoi4-copilot.exe --data-dir "D:\My $Campaigns" doctor
```

## Updating

1. Download the new ZIP and extract it to a new folder next to the old one.
2. Quit your assistant, then double-click `install-windows.bat` in the new folder and
   choose your assistant again, so its settings point at the new folder.
3. Delete the old folder.

If you got Co-Pilot with `git clone`, run `git pull` and then the installer again.

## Removing

1. In your assistant's settings, remove the entry `hoi4-copilot`
   (Claude Desktop: **Settings → Developer → Edit Config**) and restart the assistant.
2. Delete the Co-Pilot folder. Nothing else was installed outside it.
3. Optional: to go back to binary saves, delete the line `save_as_binary=no` from the
   game's `settings.txt`, or restore the backup that was made next to it.

## Problems

| What you see | What to do |
|---|---|
| "Python 3.11 or newer was not found" | Install Python (step 1), close the window and double-click the installer again. |
| The window closes at once | Run it from PowerShell instead (see "Prefer typing" above) to read the message. |
| "The Python packages could not be installed" | Check the internet connection and run the installer again. If Claude or another assistant is open, quit it first: Windows cannot replace files that are in use. |
| An error mentioning a path that is too long | Move the folder to a short path such as `C:\HOI4-Copilot` and run the installer again. |
| The assistant does not show Co-Pilot | Quit the assistant completely (notification area → Quit) and open it again. Then check **Settings → Developer**. |
| The assistant answers `NO_SAVES` | The save folder is empty or elsewhere. Save once in the game, or see [Folders in other places](#folders-in-other-places). |
| The assistant answers `BINARY_SAVE` | The newest save is binary. Do step 5, then save again in a campaign that is not Ironman. |
| Names, rules or the map are missing from answers | The game folder was not found. Run the installer again with `--game-dir` (see above). |

More help: [Installation reference and troubleshooting](INSTALL.md#troubleshooting).
