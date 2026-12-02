"""Start a new chapter from the standard layout, and add it to tutorial.yml.

  python tools/new_chapter.py 03 maps "Making maps"                 en/03-maps.ipynb
  python tools/new_chapter.py 03 peta "Membuat peta" --lang id      id/03-peta.ipynb
  python tools/new_chapter.py 03 maps "Making maps" --qmd           en/03-maps.qmd (a page without code)

The new chapter has the sections every chapter shares (see Chapter 2, "Writing a chapter"), with short
notes in place of content. To translate an existing chapter, use tools/translations.py start instead.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_tutorial, write_notebook  # noqa: E402

T = {
    "en": {
        "chapter": "Chapter", "intro": "One paragraph: what this chapter does, and why a reader would want it.",
        "objectives": "**Learning objectives.** By the end of this chapter you will be able to:\n\n- ...\n- ...",
        "before": "**Before running** this chapter, ... (software, data or earlier chapters it needs). Delete this paragraph if nothing is needed.",
        "s1": "## 1. Setup\n\nRead the settings and the data this chapter uses.",
        "s2": "## 2. First step\n\nExplain what the next cell does and why, then show it.",
        "look": "**Look before moving on.** What the reader should check in the output above.",
        "check": "## Checkpoint\n\nThe cell below stops with an error if the results are not what this chapter expects.",
        "trouble": "## Troubleshooting\n\n| Symptom | Cause | Fix |\n|---|---|---|\n| ... | ... | ... |",
        "next": "## What comes next\n\nOne or two sentences, with a link to the next chapter.",
        "glance": {"build": "", "needs": "", "time": "", "level": ""},
    },
    "id": {
        "chapter": "Bab", "intro": "Satu paragraf: apa yang dilakukan bab ini, dan mengapa pembaca memerlukannya.",
        "objectives": "**Tujuan pembelajaran.** Setelah menyelesaikan bab ini, Anda akan dapat:\n\n- ...\n- ...",
        "before": "**Sebelum menjalankan** bab ini, ... (perangkat lunak, data, atau bab sebelumnya yang diperlukan). Hapus paragraf ini jika tidak ada yang perlu disiapkan.",
        "s1": "## 1. Persiapan\n\nBaca pengaturan dan data yang dipakai bab ini.",
        "s2": "## 2. Langkah pertama\n\nJelaskan apa yang dilakukan sel berikut dan mengapa, lalu tampilkan selnya.",
        "look": "**Lihat dulu sebelum lanjut.** Apa yang perlu diperiksa pembaca pada keluaran di atas.",
        "check": "## Checkpoint\n\nSel di bawah berhenti dengan pesan galat jika hasilnya tidak sesuai dengan yang diharapkan bab ini.",
        "trouble": "## Pemecahan masalah\n\n| Gejala | Penyebab | Solusi |\n|---|---|---|\n| ... | ... | ... |",
        "next": "## Selanjutnya\n\nSatu atau dua kalimat, dengan tautan ke bab berikutnya.",
        "glance": {"build": "", "needs": "", "time": "", "level": ""},
    },
}

SETUP_CODE = '''from pathlib import Path

# The repository root, whether the notebook runs from en/, id/ or the root itself
ROOT = Path.cwd() if (Path.cwd() / "tutorial.yml").exists() else Path.cwd().parent
print(ROOT)'''

CHECK_CODE = '''# Replace with checks on this chapter's own results
assert ROOT.joinpath("tutorial.yml").exists()
print("checkpoint passed")'''


def front_matter(title: str, glance: dict) -> str:
    g = "\n".join(f'  {k}: "{v}"' for k, v in glance.items())
    return f'---\ntitle: {json.dumps(title, ensure_ascii=False)}\nglance:\n{g}\n---'


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def code(text: str) -> dict:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": text}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("number", help="two digits that set the chapter's place, e.g. 03")
    ap.add_argument("name", help="short name for the file, e.g. maps")
    ap.add_argument("title", help="the chapter title, without 'Chapter N'")
    ap.add_argument("--lang", choices=["en", "id"], default="en")
    ap.add_argument("--qmd", action="store_true", help="a plain page instead of a notebook")
    args = ap.parse_args()

    if not re.fullmatch(r"\d\d", args.number):
        sys.exit("number: two digits, e.g. 03")
    name = re.sub(r"[^a-z0-9]+", "-", args.name.lower()).strip("-")
    slug = f"{args.number}-{name}"
    t = T[args.lang]
    heading = f"{t['chapter']} {int(args.number)}: {args.title}"
    if any((ROOT / lang / f"{slug}{ext}").exists() for lang in ("en", "id") for ext in (".ipynb", ".qmd")):
        sys.exit(f"{slug} already exists; to translate it, use: python tools/translations.py start")

    if args.qmd:
        dest = ROOT / args.lang / f"{slug}.qmd"
        body = [f"# {heading}", t["intro"], t["objectives"], t["before"], t["s1"], t["s2"], t["look"],
                t["trouble"], t["next"]]
        dest.write_text(front_matter(heading, t["glance"]) + "\n\n" + "\n\n".join(body) + "\n", encoding="utf-8")
    else:
        dest = ROOT / args.lang / f"{slug}.ipynb"
        cells = [
            {"cell_type": "raw", "metadata": {}, "source": front_matter(heading, t["glance"])},
            md(f"# {heading}\n\n{t['intro']}"), md(t["objectives"]), md(t["before"]),
            md(t["s1"]), code(SETUP_CODE), md(t["s2"]), code("# your code"), md(t["look"]),
            md(t["check"]), code(CHECK_CODE), md(t["trouble"]), md(t["next"]),
        ]
        nb = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
              "name": "python3"}, "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
        write_notebook(dest, nb)

    # Append to tutorial.yml as text, so its comments and layout stay as they are.
    tut = ROOT / "tutorial.yml"
    text = tut.read_text(encoding="utf-8").rstrip("\n")
    if not re.search(r"^chapters:", text, re.M):
        text += "\n\nchapters:"
    text = re.sub(r"^chapters:\s*\[\]\s*$", "chapters:", text, flags=re.M)
    entry = (f"\n\n  - slug: {slug}\n    title:\n      {args.lang}: {json.dumps(args.title, ensure_ascii=False)}\n"
             f"    summary:\n      {args.lang}: \"\"")
    if args.lang != load_tutorial().get("source-language", "en"):
        entry += f"\n    source: {args.lang}"
    tut.write_text(text + entry + "\n", encoding="utf-8")
    print(f"wrote {dest.relative_to(ROOT).as_posix()} and added it to tutorial.yml")


if __name__ == "__main__":
    main()
