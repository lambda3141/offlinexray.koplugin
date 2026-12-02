# Offline X-Ray for KOReader (`offlinexray.koplugin`)

**Offline X-Ray** brings Kindle-style X-Ray (characters, places, glossary terms, historical figures, chapter timelines, story arcs, and tap-a-word popups) to **KOReader**, running **100% offline with zero API keys**.

It is a clean offline-only fork of [ultimatejimmy/xray.koplugin](https://github.com/ultimatejimmy/xray.koplugin), bundled with an automated EPUB generator (`epub-xray/`) that lets you build spoiler-free X-Ray files on your computer before copying them to your e-reader.

---

## How It Works (The Big Picture)

There are only **two parts** to this project, and you only set up Part 1 once:

1. **The KOReader Plugin (one-time setup on your e-reader):** You copy the `offlinexray.koplugin` folder onto your Kindle, Kobo, PocketBook, or Android device running KOReader.
2. **The X-Ray File for Each Book (done on your computer):** Whenever you want X-Ray for a new `.epub` book, you run the included `epub-xray` tool on your computer using **Antigravity** or **Claude Code**. It reads your book chapter by chapter (so later chapters never spoil earlier ones) and creates a single file called `xray_cache.json`. You copy that file next to the book on your e-reader, and you are done.

> **Note:** This plugin is for **KOReader** (not Amazon's built-in Kindle software). It requires **DRM-free `.epub`** books.

---

## What You Need Before Starting

- An e-reader or tablet running **KOReader** (Kindle, Kobo, PocketBook, or Android).
- A **USB cable** (or SSH / wireless transfer) to copy files between your computer and your e-reader.
- **Python 3.8 or newer** installed on your computer (free from [python.org](https://www.python.org/downloads/) — on Windows, check **"Add Python to PATH"** during installation). No extra Python packages or `pip install` commands are needed.
- Either **Antigravity** or **Claude Code** on your computer to generate the X-Ray files (no paid API keys required).
- A **DRM-free `.epub`** copy of the book you want to read.

---

## Part 1: Install the Plugin on Your E-Reader (One-Time Setup)

### Step 1: Download This Repository
1. On this GitHub page, click the green **Code** button near the top right, then click **Download ZIP**.
2. Unzip the downloaded file on your computer. You will get a folder named `offlinexray.koplugin-main`.
3. Rename that folder to **`offlinexray.koplugin`** (remove the `-main` at the end — this exact folder name is important so KOReader recognizes it as a plugin).

### Step 2: Copy the Plugin to Your E-Reader
1. Plug your e-reader into your computer with a USB cable so it shows up as a drive (for example, `D:\` on Windows or a mounted volume on Mac/Linux).
2. Open your e-reader's **`koreader/plugins/`** folder:
   - **Kindle:** `<Kindle Drive>/koreader/plugins/` (for example `D:\koreader\plugins\`)
   - **Kobo:** `<Kobo Drive>/.adds/koreader/plugins/`
   - **Android:** `Internal Storage/koreader/plugins/`
3. **If you previously installed the original `xray.koplugin`**, delete the old `xray.koplugin` folder from `plugins/` so the two plugins do not conflict.
4. Copy the **`offlinexray.koplugin`** folder into `koreader/plugins/`.
   - *Optional:* You can delete the `epub-xray` subfolder inside the copy on your e-reader to save a tiny bit of space (keep the original `offlinexray.koplugin` folder on your computer so you still have `epub-xray/` for generating book files).
5. Check that your e-reader's folder looks like this:

```text
koreader/
└── plugins/
    └── offlinexray.koplugin/
        ├── _meta.lua
        ├── main.lua
        ├── assets/
        ├── languages/
        ├── prompts/
        └── xray_*.lua
```

> **Important:** Make sure `_meta.lua` and `main.lua` are directly inside `plugins/offlinexray.koplugin/`, not inside a double-nested folder like `plugins/offlinexray.koplugin/offlinexray.koplugin/`.

### Step 3: Restart KOReader
1. Safely eject your e-reader from your computer.
2. Restart KOReader (open any menu -> **Exit** -> **Restart KOReader**).
3. Open any book, tap the top of the screen to open the top menu, and open the **Tools** (wrench/screwdriver) tab. You should see **Offline X-Ray** at the top of the list.

---

## Part 2: Generate an X-Ray File for a Book (On Your Computer)

Keep the unzipped `offlinexray.koplugin` folder somewhere convenient on your computer (for example, on your Desktop). Inside it is a folder called **`epub-xray/`**:

```text
offlinexray.koplugin/
└── epub-xray/
    ├── inbox/     <-- Put your .epub books here
    ├── work/      <-- Temporary progress & checkpoints (safe to leave alone)
    ├── output/    <-- Finished X-Ray files appear here!
    ├── scripts/   <-- Python helper scripts
    ├── prompts/   <-- Instructions for the AI
    └── workflows/ <-- Automation script for Antigravity
```

### Step 1: Drop Your Book into `inbox/`
Copy your DRM-free `.epub` file into `offlinexray.koplugin/epub-xray/inbox/`.

For example:
```text
epub-xray/inbox/Dune.epub
```

### Step 2: Run the Generator (Pick Antigravity OR Claude Code)

#### Option A: Using Antigravity
1. **One-time skill install:** Copy the folder `epub-xray/.agents/skills/epub-xray/` into your global Antigravity skills folder:
   - **Windows:** `C:\Users\<YourUsername>\.gemini\config\skills\epub-xray\`
   - **Mac / Linux:** `~/.gemini/config/skills/epub-xray/`
   - Open `SKILL.md` inside that copied folder and replace `<repo_root>` with the actual path to your `offlinexray.koplugin` folder (or simply open the `offlinexray.koplugin` folder directly as your workspace in Antigravity, where `.agents/skills/epub-xray/` is discovered automatically).
2. Start a **new chat** in Antigravity.
3. Type:
   ```text
   /epub-xray Dune.epub
   ```
   *(You can also pass a full file path anywhere on your computer, and optionally add `fiction` or `non_fiction` if you want to override auto-detection.)*
4. Sit back while Antigravity processes the book automatically in 4 stages:
   - Splits the EPUB into chapters and 15k–25k word batches.
   - Reads one batch at a time in strict order (so Chapter 20 cannot spoil Chapter 2).
   - Runs a final consolidation and spoiler-audit pass.
   - Builds and validates your final `xray_cache.json`.

#### Option B: Using Claude Code
1. Open your terminal inside the `offlinexray.koplugin/epub-xray/` folder.
2. Start Claude Code (`claude`).
3. Type:
   ```text
   /epub-xray inbox/Dune.epub
   ```
4. Claude Code will automatically use `.claude/skills/epub-xray/SKILL.md` to run the same Python scripts and sequential spoiler-isolated subagents.

> **If a long book gets interrupted mid-way:** Don't worry! Progress is saved after every single batch in `epub-xray/work/<book_name>/`. Just run the exact same `/epub-xray ...` command again and it will pick up right where it left off.

### Step 3: Find Your Finished File
When the generator finishes, look inside **`epub-xray/output/`**. You will see a `.sdr` folder named after your book containing `xray_cache.json`:

```text
epub-xray/output/Dune.sdr/xray_cache.json
```

---

## Part 3: Copy the X-Ray File to Your E-Reader

1. Plug your e-reader back into your computer via USB.
2. Go to the folder on your e-reader where your book `.epub` lives (for example `D:\documents\` or `D:\books\`).
3. Copy the **`<BookName>.sdr`** folder (or just the `xray_cache.json` file inside it) so it sits **right next to the `.epub` file** with the **exact same base filename**:

```text
documents/
├── Dune.epub
└── Dune.sdr/
    ├── metadata.epub.lua   (created automatically by KOReader once you open the book)
    └── xray_cache.json     <-- Put this file here!
```

> **Important:**
> - If `<BookName>.sdr` already exists on your e-reader (because you already opened the book in KOReader), **do not delete the folder** — just copy `xray_cache.json` *inside* that existing `.sdr` folder so you keep your bookmarks and reading progress.
> - The `.sdr` folder name must match the `.epub` filename character-for-character (for example, `Dune (1965).epub` needs `Dune (1965).sdr/xray_cache.json`).
> - This assumes KOReader's default metadata setting (`document_metadata_folder = "doc"`, which stores `.sdr` folders next to your books).

4. Safely eject your e-reader.

---

## Part 4: Using Offline X-Ray While Reading

Open the book in KOReader — `Offline X-Ray` loads `xray_cache.json` automatically in the background.

- **Browse everything:** Tap the top of the screen -> **Tools** (wrench icon) -> **Offline X-Ray**. From here you can browse Characters, Locations, Glossary/Terms, Historical Figures, Plot Timeline, Story Arcs, Author Info, and Images & Maps.
- **Look up any name on the page:** Long-press a word or highlight a name -> tap **X-Ray** in the popup menu to jump straight to that character, place, or term.
- **Spoiler-Free Mode:** Enabled automatically using chapter percentage gates, so even if you change font size or margins, descriptions, aliases, and relationships stay spoiler-free up to your current reading position.
- **Entity Underlines:** Optionally turn on subtle underlining for known X-Ray names in the Offline X-Ray menu so you can tap an underlined name for a quick bottom footnote popup.
- **Find Mentions:** Inside any character or term card, tap **Find Mentions** to scan the book locally and jump to every page where they appear.
- **Gestures & Quick Menu:** You can bind Offline X-Ray actions to any KOReader swipe/tap gesture or Quick Menu shortcut.

---

## Troubleshooting

- **"No offline X-Ray cache found for this book":** Check that `xray_cache.json` is inside `<ExactBookFileName>.sdr/` in the same folder as `<ExactBookFileName>.epub`, and that the filename is spelled `xray_cache.json` (all lowercase).
- **Offline X-Ray does not appear in Tools:** Make sure the plugin folder is named `offlinexray.koplugin` inside `koreader/plugins/`, that `_meta.lua` and `main.lua` are directly inside it (not nested one level deeper), and that you restarted KOReader.
- **"DRM-protected EPUB" error during generation:** The generator can only read DRM-free `.epub` files.
- **Book has no Table of Contents (TOC):** `parse_epub.py` will warn you if an EPUB has no TOC. Chapter-level spoiler gating requires a TOC; you can add one in Calibre before running `/epub-xray`, or proceed with full-book X-Ray without chapter gating.
- **Non-fiction books with no characters:** Supported automatically. `offlinexray.koplugin` opens normally even when a book has 0 characters and only glossary terms, concepts, or chapter takeaways.
- **Updating an existing book's X-Ray:** Simply copy the newer `xray_cache.json` over the old one in `<BookName>.sdr/`. KOReader automatically detects the newer file timestamp and reloads it.

---

## What Changed From Upstream `xray.koplugin`

- Removed API key setup, AI Settings, the startup welcome wizard, Fetch / Update / Pre-generate / Rebuild / Series AI fetch menus, weekly OTA updater checks, and dead Fetch buttons (replaced with clean offline notices).
- Renamed plugin ID to `offlinexray` (`Offline X-Ray`) so it does not collide with upstream `xray.koplugin`, while keeping `xray_cache.json` and `xray_cache.lua` sidecar formats 100% compatible.
- Fixed `hasXRayData()` and `showQuickXRayMenu()` so non-fiction books with 0 characters open normally.
- Bundled the zero-API Python stdlib `epub-xray/` generator (`scripts/`, `tests/`, `prompts/`, `workflows/`, and Antigravity / Claude Code skills).

## Credits & License

Forked from [ultimatejimmy/xray.koplugin](https://github.com/ultimatejimmy/xray.koplugin). See [`LICENSE`](./LICENSE).
