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
