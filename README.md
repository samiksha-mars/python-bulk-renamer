# Python Bulk Renamer

A command-line tool to rename many files at once with find/replace, regular expressions,
prefixes, suffixes, case changes, and numbering. Uses only the Python standard library.

## Features

- **Safe by default:** shows a preview and changes nothing unless you pass `--apply`
- Literal or regex find/replace (`--replace OLD NEW`, `--regex`)
- Add a prefix or suffix, change case, or number files in order
- Keeps file extensions untouched unless `--include-ext` is given
- Refuses to run if two files would end up with the same name, or would overwrite a file that isn't being renamed
- Handles swaps and chains (`a -> b`, `b -> a`) correctly

## Usage

Every command below only **previews** the result. Add `--apply` to rename for real.

```bash
# Replace spaces with dashes and lowercase every file in the current folder
python3 bulk_renamer.py -r ' ' '-' --case lower

# Only JPGs in ~/Pictures/trip, numbered 001_, 002_, ...
python3 bulk_renamer.py ~/Pictures/trip -g '*.jpg' -n 1 --width 3

# Regex with groups: "report-2024-03.pdf" -> "2024-03 report.pdf"
python3 bulk_renamer.py -g 'report-*' -r 'report-(\d{4}-\d{2})' '\1 report' --regex

# Fix the extension itself: .JPEG -> .jpg
python3 bulk_renamer.py -g '*.JPEG' -r '.JPEG' '.jpg' --include-ext --apply
```

Example preview:

```
Holiday Pic 1.JPG  ->  holiday-pic-1.JPG
Holiday Pic 2.JPG  ->  holiday-pic-2.JPG

2 file(s) would be renamed. Run again with --apply to rename them.
```

### Options

| Option | Description |
|--------|-------------|
| `-g`, `--glob PATTERN` | Only files matching the pattern (default `*`) |
| `-r`, `--replace OLD NEW` | Replace text in the name |
| `--regex` | Treat `OLD` as a regular expression (`NEW` may use `\1`, `\2`, ...) |
| `-i`, `--ignore-case` | Case-insensitive matching |
| `--prefix TEXT` / `--suffix TEXT` | Add text before / after the name (suffix goes before the extension) |
| `--case lower\|upper\|title` | Change the case of the name |
| `-n`, `--number START` | Prefix files with a running number, in name order |
| `--width N`, `--sep TEXT` | Zero-pad numbers to N digits; separator after the number (default `_`) |
| `--include-ext` | Apply the rules to the extension too |
| `--hidden` | Include hidden files |
| `--apply` | Actually rename |

Rules are applied in this order: replace, case, number, prefix/suffix.
Only files directly inside the folder are renamed (not subfolders or their contents).

## How it stays safe

- Before renaming anything, the whole plan is checked: names must be valid, no two files may get
  the same name, and no file outside the plan may be overwritten.
- Files are first moved to temporary names and then to their final names, so swaps like
  `a -> b, b -> a` work.
- If a rename fails midway, the files already moved are put back.

## Tests

```bash
python3 -m unittest
```
