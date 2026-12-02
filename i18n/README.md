# Translation files

The Bahasa Indonesia edition of every chapter as plain text, for review. One file per chapter:

- `id/chNN.yml`: the translation. **Edit this one.**
- `en/chNN.yml`: the English it translates, generated, never edited. Entry `n` here is entry `n` there, so the two
  files can be opened side by side (or diffed) and read block by block.

A block is a markdown or raw cell of the chapter notebook (`n` is the cell's position), or, for the `.qmd` Chapter 1,
the front matter and each section. `comments` lists the code comments and figure alt texts: English on the left,
Indonesian on the right. Code and cell outputs are never translated, so every number in an output is the measured
one.

## Reviewing

1. Open `en/chNN.yml` and `id/chNN.yml` next to each other.
2. Change the Indonesian under `id:` (or the right-hand side of a comment). Keep the indentation of the block.
3. Keep `ledger Lnn` literal (the site turns it into a link), and keep code in backticks, file names and table
   values (`provisional`, `MK1 2017/18`, "0.00") as they are.
4. Rebuild the chapter and check the site:

```
python tools/i18n.py build NN
python tools/site.py render --outside E:/temp/pgci/sitebuild
```

Numbers in the Indonesian text use a decimal comma and a thousands dot (0,05; 4.455); numbers in cell outputs stay as
printed (0.05). Agreed terms and conventions: [glossary.md](glossary.md).

## When the English changes

Each entry stores `en`, a short hash of the English block it translates. `python tools/i18n.py build NN` stops and
names the entries whose English has changed: compare them in `en/chNN.yml` (refreshed by
`python tools/i18n.py en NN`), retranslate, and copy the new hash from `en/chNN.yml` into `id/chNN.yml`. A comment
that no longer exists in the English code also stops the build.

`python tools/i18n.py check` builds every chapter in memory and reports whether it matches the files in `id/`.
