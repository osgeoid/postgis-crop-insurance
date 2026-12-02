"""Turn a fresh copy of the template into your tutorial: its titles, repository and web address.

Run it once, right after creating your repository from the template:

  python tools/init_tutorial.py
  python tools/init_tutorial.py --title-en "Flood maps with QGIS" --title-id "Peta banjir dengan QGIS" \
      --repo osgeoid/flood-maps --author "Your Name"
  python tools/init_tutorial.py ... --remove-examples     also delete the two example chapters

Anything not given on the command line is asked for. The defaults follow the osgeoid organisation:
repository osgeoid/<name>, website https://osgeo.id/<name>/.

It replaces the template's own title, repository and address everywhere they appear (_quarto.yml,
tutorial.yml, the home pages, CONTRIBUTING, CITATION.cff, the licence notice), and replaces README.md and
README.id.md, which describe the template, with short ones for your tutorial. It does not touch chapters.
"""
import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["_quarto.yml", "tutorial.yml", "index.qmd", "en/index.qmd", "id/index.qmd", "CONTRIBUTING.md",
         "CONTRIBUTING.id.md", "CITATION.cff", "LICENSE-CONTENT.md"]
OLD_REPO, OLD_URL = "osgeoid/tutorial-template", "https://osgeo.id/tutorial-template/"
OLD_EN, OLD_ID = "Tutorial template", "Templat tutorial"


def ask(value, prompt, default=""):
    if value:
        return value
    try:
        answer = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:                           # run from a script with no input: take the default
        print(default)
        answer = ""
    return answer or default


def readmes(title_en: str, title_id: str, repo: str, url: str) -> dict:
    return {
        "README.md": f"""# {title_en}

A tutorial by [OSGeo Indonesia](https://osgeo.id/). Bahasa Indonesia: [README.id.md](README.id.md).

**Read it at [{url.removeprefix('https://').rstrip('/')}]({url})**, in English or Bahasa Indonesia.

## Running the chapters

1. Create the environment: `conda env create -f environment.yml`.
2. Open the notebooks in `en/` or `id/` with that environment's kernel and run them in order.

The notebooks are stored with the outputs of the author's run; running them replaces those outputs with yours.

## Contributing

Corrections, new chapters and translations are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

Code under the [MIT licence](LICENSE); text and figures under [CC BY 4.0](LICENSE-CONTENT.md).
""",
        "README.id.md": f"""# {title_id}

Tutorial dari [OSGeo Indonesia](https://osgeo.id/). English: [README.md](README.md).

**Baca di [{url.removeprefix('https://').rstrip('/')}]({url})**, dalam bahasa Indonesia atau bahasa Inggris.

## Menjalankan bab-bab

1. Buat environment: `conda env create -f environment.yml`.
2. Buka notebook di `id/` atau `en/` dengan kernel environment tersebut, lalu jalankan secara berurutan.

Notebook disimpan bersama keluaran dari eksekusi penulis; menjalankannya akan mengganti keluaran itu dengan
keluaran Anda.

## Berkontribusi

Koreksi, bab baru, dan terjemahan sangat diterima: lihat [CONTRIBUTING.id.md](CONTRIBUTING.id.md).

## Lisensi

Kode berlisensi [MIT](LICENSE); teks dan gambar berlisensi [CC BY 4.0](LICENSE-CONTENT.md).
""",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--title-en")
    ap.add_argument("--title-id")
    ap.add_argument("--repo", help="owner/name on GitHub, e.g. osgeoid/flood-maps")
    ap.add_argument("--site-url", help="the website's address, ending in /")
    ap.add_argument("--author", help="for CITATION.cff and the licences; default OSGeo Indonesia")
    ap.add_argument("--remove-examples", action="store_true", help="delete the two example chapters")
    args = ap.parse_args()

    if OLD_REPO not in (ROOT / "_quarto.yml").read_text(encoding="utf-8"):
        sys.exit("This copy has already been set up (the template's repository name is no longer in _quarto.yml).")

    title_en = ask(args.title_en, "Title in English")
    title_id = ask(args.title_id, "Title in Bahasa Indonesia", title_en)
    name = re.sub(r"[^a-z0-9]+", "-", title_en.lower()).strip("-")
    repo = ask(args.repo, "GitHub repository (owner/name)", f"osgeoid/{name}")
    owner, slug = repo.split("/", 1)
    default_url = f"https://osgeo.id/{slug}/" if owner == "osgeoid" else f"https://{owner}.github.io/{slug}/"
    url = ask(args.site_url, "Website address", default_url).rstrip("/") + "/"
    author = ask(args.author, "Author or organisation", "OSGeo Indonesia")
    if not title_en:
        sys.exit("A title is needed.")

    for rel in FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        s = p.read_text(encoding="utf-8")
        new = (s.replace(OLD_REPO, repo).replace(OLD_URL, url).replace("cd tutorial-template", f"cd {slug}")
                .replace(OLD_EN, title_en).replace(OLD_ID, title_id))
        if rel == "CITATION.cff":
            new = new.replace('  - name: "OSGeo Indonesia"', f'  - name: "{author}"')
        if rel == "LICENSE-CONTENT.md":
            new = new.replace("by OSGeo Indonesia, http", f"by {author}, http")
        if new != s:
            p.write_text(new, encoding="utf-8")
            print(f"updated {rel}")
    for rel, text in readmes(title_en, title_id, repo, url).items():
        (ROOT / rel).write_text(text, encoding="utf-8")
        print(f"wrote {rel}")
    lic = ROOT / "LICENSE"
    lic.write_text(re.sub(r"Copyright \(c\) (\d{4}) .*", rf"Copyright (c) \1 {author}",
                          lic.read_text(encoding="utf-8")), encoding="utf-8")

    if args.remove_examples:
        for p in [*ROOT.glob("en/0[12]-*"), *ROOT.glob("id/0[12]-*")]:
            p.unlink()
        shutil.rmtree(ROOT / "sample-data", ignore_errors=True)
        tut = ROOT / "tutorial.yml"
        s = tut.read_text(encoding="utf-8")
        tut.write_text(s[:s.index("\nchapters:")] + "\nchapters: []\n", encoding="utf-8")
        led = ROOT / "ledger.md"
        s = led.read_text(encoding="utf-8")
        led.write_text(s[:s.index("| L1 |")], encoding="utf-8")
        print("removed the example chapters, the sample data and their ledger rows")

    print(f"\nDone. Next:\n  1. edit en/index.qmd and id/index.qmd\n"
          f"  2. python tools/new_chapter.py 01 <name> \"<title>\"\n"
          f"  3. python tools/site.py preview\n"
          f"  4. on GitHub: Settings > Pages > Source: GitHub Actions; the site will be at {url}")


if __name__ == "__main__":
    main()
