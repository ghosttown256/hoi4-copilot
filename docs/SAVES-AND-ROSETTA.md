# Save formats, freshness and Rosetta

Back to the [README](../README.md). Related: [install](INSTALL.md), [architecture](ARCHITECTURE.md).

HOI4 and the MCP are separate processes communicating indirectly through saved
files. Running the x86_64 game through Rosetta does not require an x86_64 MCP.
Use native Python on Apple Silicon; the pure Python parser has no pointer offsets
or architecture-specific game bindings.

## Supported inputs

- Uncompressed UTF-8 `.hoi4` files beginning `HOI4txt`.
- ZIP `.hoi4` containers with one `gamestate` entry beginning `HOI4txt`.
  Members are read in memory, never extracted to disk. Size/ratio limits apply.
- `HOI4bin` is detected explicitly but not decoded. Printable token extraction
  is not used as a substitute for statistics. Existing Ironman/binary files are
  not converted and achievement compatibility is not promised.

Default selection is the **actual newest file by modification time**, even if
it is unsupported. It never silently picks an older text save. Use a listed
save_id or filename to select a specific file (case-insensitive when unique;
`latest` means the newest). Copying files or restoring backups can alter
mtime ordering; always inspect the saved game date too.

Every result names its file, the game date and a wall-clock age; `debug=true`
adds the game version and the SHA-256. The
default stale threshold is ten minutes. Age reflects the file modification time
and is not proof that the game advanced or that the copy has the latest state.
Copied test saves are expected to be stale. Create a new save after meaningful
in-game changes; no live memory or automatic save trigger exists in this MCP.

## Explicit text-save preparation

The read-only MCP never modifies `settings.txt`. To prepare **future non-Ironman
text saves**, close HOI4 first and preview:

```sh
hoi4-copilot configure-text-saves
# Or on macOS isolated releases: ./launch.command configure-text-saves
```

Only when explicitly desired, apply the change:

```sh
hoi4-copilot configure-text-saves --apply
# Or on macOS isolated releases: ./launch.command configure-text-saves --apply
```

This writes `save_as_binary=no` with an exact before-copy and atomic replacement.
Restart HOI4, load the campaign, and create a **separate new save**. Check its
format through `hoi4_list_saves`; the setting does not transform existing saves.
If the game continues to write binary data, stop and inspect the installed game
mode/version rather than editing an Ironman save or renaming its extension.

## What a save cannot prove

Supply bottlenecks, current fronts, battle conditions, naval superiority and
designer stats may depend on live/modded engine state. Saved strength,
organisation, mission codes and production speed are retained as raw fields
when semantics are not verified. Screening composition is not screening
efficiency. Fuel capacity percentage is not days of fuel. Base stability is not
the fully modified in-game value. Unknown fields remain null, not fabricated
zeroes (they are omitted). Save data can expose enemy information beyond the in-game intelligence
view; say when advice relies on that.

