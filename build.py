#!/usr/bin/env python3
"""Build the garden.

    docs/**/*.md          -> site/<slug>.html   (flat, like 100r)
    journal/coffee/*.md   -> site/coffee-journal.html + one page per coffee
    journal/books/*.md    -> site/books.html     (one file per book)
    journal/movies.txt    -> site/movies.html    (one line per movie)
    journal/beers.txt     -> site/beers.html     (one line per beer)
    journal/log.txt       -> hand-written lines on the home log
    media/                -> site/media/        (photos resized)

Usage:  python build.py            # build into site/
        python build.py --dither   # 1-bit dithered photos
"""
import html
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import markdown

try:
    from PIL import Image, ImageOps
except ImportError:  # photos are then copied as-is
    Image = None

# --- settings -----------------------------------------------------------------

SITE_NAME = "pacocp"
SOURCE_URL = "https://github.com/pacocp/digital-garden"
BRANCH = "main"  # the add page commits here
IMG_MAX = 1200  # px, longest side
DITHER = "--dither" in sys.argv

# Which section a page belongs to. Anything not listed is "knowledge".
SECTIONS = {
    "papers": "collections", "quotes": "collections", "coffee": "collections",
    "languages": "collections", "useful-resources": "collections",
}

# label, page, drawing in theme/art/
NAV = [("log", "index.html", "log"), ("knowledge", "knowledge.html", "knowledge"),
       ("books", "books.html", "books"), ("collections", "collections.html", "collections"),
       ("coffee", "coffee-journal.html", "coffee")]

ROOT = Path(__file__).resolve().parent
DOCS, JOURNAL, MEDIA = ROOT / "docs", ROOT / "journal", ROOT / "media"
COFFEE = JOURNAL / "coffee"
THEME, OUT = ROOT / "theme", ROOT / "site"
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

# --- helpers ------------------------------------------------------------------

esc = html.escape


def slugify(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()  # días -> dias
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def month_id(ym):  # "2026-12" -> "dec2026"
    y, m = ym.split("-")
    return MONTHS[int(m) - 1][:3].lower() + y


def month_name(ym):
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def stars(n):
    n = max(0, min(5, round(float(n))))
    return "★" * n + "☆" * (5 - n)


MD = markdown.Markdown(extensions=["footnotes", "fenced_code", "tables", "toc", "sane_lists"])


def render_md(text):
    MD.reset()
    return MD.convert(text)


def front_matter(text):
    """Split '---\\nkey: value\\n---\\nbody' into (dict, body)."""
    if not text.startswith("---"):
        return {}, text
    _, fm, body = text.split("---", 2)
    meta = {}
    for line in fm.strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip()
    return meta, body.strip()


def git_history():
    """Return {path: [dates newest first]} for every committed file."""
    try:
        out = subprocess.run(
            ["git", "log", "--format=@%ad", "--date=short", "--name-only"],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return {}
    hist, day = defaultdict(list), None
    for line in out.splitlines():
        if line.startswith("@"):
            day = line[1:]
        elif line.strip():
            hist[line.strip()].append(day)
    return hist


def process_image(src, dst_dir, stem, keep_name=False):
    """Resize (and maybe dither) a photo; return its file name in dst_dir."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    if Image is None or src.suffix.lower() == ".gif":
        shutil.copy2(src, dst_dir / src.name)
        return src.name
    img = ImageOps.exif_transpose(Image.open(src))
    img.thumbnail((IMG_MAX, IMG_MAX))
    if keep_name:  # images linked from pages keep their name and format
        if src.suffix.lower() in (".jpg", ".jpeg"):
            img = img.convert("RGB")
        img.save(dst_dir / src.name, optimize=True)
        return src.name
    if DITHER:
        name = stem + ".png"
        img.convert("L").convert("1").save(dst_dir / name, optimize=True)
    else:
        name = stem + ".jpg"
        img.convert("RGB").save(dst_dir / name, quality=82, optimize=True, progressive=True)
    return name


# --- 1-bit art ----------------------------------------------------------------
# theme/art/*.txt are pixel drawings: '#' ink, ':' 50% dither, anything else blank.
# They become inline SVGs in the text colour, so they follow dark mode.

def art(name, cls="art"):
    f = THEME / "art" / f"{name}.txt"
    if not f.exists():
        return ""
    rows = [r.rstrip("\n") for r in f.read_text().splitlines() if r.strip()]
    w, h = max(map(len, rows)), len(rows)
    path = []
    for y, row in enumerate(rows):
        def ink(x):
            return row[x] == "#" or (row[x] == ":" and (x + y) % 2 == 0)
        x = 0
        while x < len(row):
            if ink(x):
                start = x
                while x < len(row) and ink(x):
                    x += 1
                path.append(f"M{start} {y}h{x - start}v1h-{x - start}z")
            else:
                x += 1
    return (f'<svg class="{cls}" viewBox="0 0 {w} {h}" shape-rendering="crispEdges" '
            f'aria-hidden="true"><path fill="currentColor" d="{"".join(path)}"/></svg>')


# --- pages --------------------------------------------------------------------

TEMPLATE = (THEME / "page.html").read_text()
TODAY = date.today().isoformat()


def write_page(slug, title, body, here=None, head=""):
    nav = " ".join(
        f'<a href="{href}"{" class=here" if label == here else ""}>{art(icon, "icon")}{label}</a>'
        for label, href, icon in NAV)
    page = (TEMPLATE.replace("{{site}}", esc(SITE_NAME))
            .replace("{{title}}", esc(title))
            .replace("{{nav}}", nav)
            .replace("{{mark}}", art("mark", "icon"))
            .replace("{{head}}", head)
            .replace("{{body}}", body)
            .replace("{{year}}", TODAY[:4])
            .replace("{{source}}", SOURCE_URL)
            .replace("{{updated}}", TODAY))
    (OUT / f"{slug}.html").write_text(page)


def load_docs(hist):
    pages = {}
    for src in sorted(DOCS.rglob("*.md")):
        rel = src.relative_to(ROOT).as_posix()
        text = src.read_text()
        m = re.search(r"^#\s+(.+)$", text, re.M)
        title = m.group(1).strip() if m else src.stem.replace("-", " ")
        if m:
            text = text[:m.start()] + text[m.end():]
        slug = "index" if src.stem == "index" else slugify(src.stem)
        folder = src.parent.name if src.parent != DOCS else None
        dates = hist.get(rel) or [date.fromtimestamp(src.stat().st_mtime).isoformat()]
        pages[slug] = dict(slug=slug, title=title, text=text, folder=folder,
                           section=SECTIONS.get(slug, "knowledge"),
                           updated=dates[0], edits=sorted(set(dates)), links=set())
    return pages


def link_pages(pages):
    """Rewrite [x](path.md#a) and [[Page]] links to flat slug.html links."""
    by_title = {slugify(p["title"]): s for s, p in pages.items()}
    for p in pages.values():
        def md_link(m):
            slug = slugify(Path(m.group(1)).stem)
            p["links"].add(slug)
            return f"]({slug}.html{m.group(2) or ''})"

        def wiki_link(m):
            target, label = m.group(1).strip(), (m.group(2) or m.group(1)).strip()
            slug = slugify(target)
            slug = slug if slug in pages else by_title.get(slug, slug)
            p["links"].add(slug)
            return f"[{label}]({slug}.html)"

        t = re.sub(r"\]\((?!https?:|mailto:|#)([^)\s]+?)\.md(#[^)\s]*)?\)", md_link, p["text"])
        p["text"] = re.sub(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", wiki_link, t)


def build_docs(pages):
    backlinks = defaultdict(set)
    for s, p in pages.items():
        for t in p["links"]:
            if t != s:
                backlinks[t].add(s)
    for s, p in pages.items():
        if s == "index":
            continue
        body = render_md(p["text"])
        foot = []
        if backlinks[s]:
            refs = ", ".join(f'<a href="{b}.html">{esc(pages[b]["title"])}</a>'
                             for b in sorted(backlinks[s], key=lambda b: pages[b]["title"].lower())
                             if b in pages)
            foot.append(f"linked from {refs}")
        foot.append(f"updated {p['updated']}")
        body += f'<p class="pagefoot">{" · ".join(foot)}</p>'
        write_page(s, p["title"], body, here=p["section"])


def section_list(pages, section):
    """Pages of one section; a folder's pages nest under its hub page."""
    items = [p for p in pages.values() if p["section"] == section and p["slug"] != "index"]
    hubs = {p["folder"]: p for p in items if p["folder"] and p["slug"] == slugify(p["folder"])}
    out = ["<ul class=index>"]
    for p in sorted(items, key=lambda p: p["title"].lower()):
        if p["folder"] and p is not hubs.get(p["folder"]):
            continue  # listed under its hub
        out.append(f'<li><a href="{p["slug"]}.html">{esc(p["title"])}</a>')
        kids = [k for k in items if p["folder"] and k["folder"] == p["folder"] and k is not p]
        if kids:
            out.append("<ul>" + "".join(
                f'<li><a href="{k["slug"]}.html">{esc(k["title"])}</a></li>'
                for k in sorted(kids, key=lambda k: k["title"].lower())) + "</ul>")
        out.append("</li>")
    out.append("</ul>")
    return "".join(out)


# --- coffee journal -----------------------------------------------------------

def load_coffee():
    entries = []
    for src in sorted(COFFEE.glob("*.md")) if COFFEE.exists() else []:
        if src.name.startswith("_"):
            continue  # templates
        meta, body = front_matter(src.read_text())
        day = meta.get("date") or src.stem[:10]
        name = meta.get("coffee") or src.stem[11:].replace("-", " ") or "coffee"
        roaster = meta.get("roaster", "")
        image = None
        candidates = [COFFEE / meta["image"]] if meta.get("image") else \
            [src.with_suffix(e) for e in IMAGE_EXT] + [src.with_suffix(e.upper()) for e in IMAGE_EXT]
        for c in candidates:
            if c.exists():
                image = "media/coffee/" + process_image(c, OUT / "media" / "coffee", src.stem)
                break
        entries.append(dict(
            id=src.stem, date=day, name=name, roaster=roaster,
            coffee_slug="coffee-" + slugify(f"{roaster} {name}"),
            origin=meta.get("origin", ""), process=meta.get("process", ""),
            method=meta.get("method", ""), rating=meta.get("rating", ""),
            notes=[n.strip() for n in meta.get("notes", "").split(",") if n.strip()],
            image=image, body=render_md(body) if body else ""))
    return sorted(entries, key=lambda e: (e["date"], e["id"]), reverse=True)


def entry_html(e, link_name=True):
    title = esc(e["name"])
    if link_name:
        title = f'<a href="{e["coffee_slug"]}.html">{title}</a>'
    by = f' <span class="by">— {esc(e["roaster"])}</span>' if e["roaster"] else ""
    meta = [e["date"]] + [esc(x) for x in (e["method"], e["origin"], e["process"]) if x]
    if e["rating"]:
        meta.append(f'<span class="rating" title="{esc(e["rating"])}/5">{stars(e["rating"])}</span>')
    out = [f'<article class="entry" id="{e["id"]}">']
    if e["image"]:
        out.append(f'<img src="{e["image"]}" alt="{esc(e["name"])}" loading="lazy">')
    out.append(f"<h3>{title}{by}</h3>")
    out.append(f'<p class="meta">{" · ".join(meta)}</p>')
    if e["notes"]:
        out.append(f'<p class="notes">{esc(", ".join(e["notes"]))}</p>')
    out.append(e["body"])
    out.append("</article>")
    return "".join(out)


def build_coffee(entries):
    groups = defaultdict(list)
    for e in entries:
        groups[e["date"][:7]].append(e)

    body = ['<p>What I brew at home, and what I think of it. '
            'For places I have had coffee, see <a href="coffee.html">coffee shops</a>.</p>']
    if not entries:
        body.append("<p><i>No entries yet.</i></p>")
    for ym, es in groups.items():
        body.append(f'<h2 id="{month_id(ym)}">{month_name(ym)}</h2>')
        body.extend(entry_html(e) for e in es)

    # tasting notes index
    notes = defaultdict(list)
    for e in entries:
        for n in e["notes"]:
            notes[n.lower()].append(e)
    if notes:
        body.append('<h2 id="notes">tasting notes</h2><ul class="tags">')
        for n, es in sorted(notes.items()):
            links = sorted({f'<a href="{e["coffee_slug"]}.html">{esc(e["name"])}</a>' for e in es})
            body.append(f"<li><b>{esc(n)}</b> {', '.join(links)}</li>")
        body.append("</ul>")
    write_page("coffee-journal", "coffee journal", "".join(body), here="coffee")

    # one page per coffee (a bag, over several brews)
    coffees = defaultdict(list)
    for e in entries:
        coffees[e["coffee_slug"]].append(e)
    for slug, es in coffees.items():
        first = es[-1]
        rated = [float(e["rating"]) for e in es if e["rating"]]
        facts = [esc(x) for x in (first["roaster"], first["origin"], first["process"]) if x]
        facts.append(f"{len(es)} brew{'s' if len(es) != 1 else ''}")
        if rated:
            facts.append(f"average {stars(sum(rated) / len(rated))}")
        top = Counter(n.lower() for e in es for n in e["notes"]).most_common(8)
        body = [f'<p class="meta">{" · ".join(facts)}</p>']
        if top:
            body.append(f'<p class="notes">{esc(", ".join(n for n, _ in top))}</p>')
        body.extend(entry_html(e, link_name=False) for e in es)
        body.append('<p class="pagefoot">back to the <a href="coffee-journal.html">coffee journal</a></p>')
        write_page(slug, first["name"], "".join(body), here="coffee")
    return coffees


# --- one-line lists (movies, beers) -------------------------------------------
# journal/<name>.txt, one line each: date | title | two details | rating | comment
# date can be 2026-12-09, 2026-12, 2026, or "-" when unknown.

LISTS = [
    dict(name="movies", title="Movies", details=("director", "year"),
         intro="Movies and series I have watched, newest first."),
    dict(name="beers", title="Beers", details=("brewery", "style"),
         intro="Beers I have tried, newest first."),
]


def inline_md(text):
    return re.sub(r"^<p>|</p>$", "", render_md(text)) if text else ""


def load_list(name):
    f = JOURNAL / f"{name}.txt"
    items, seen = [], Counter()
    for n, line in enumerate(f.read_text().splitlines() if f.exists() else [], 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        when, title, d1, d2, rating, comment = ([x.strip() for x in line.split("|", 5)] + [""] * 6)[:6]
        if not re.fullmatch(r"-|\d{4}(-\d{2}(-\d{2})?)?", when) or not title:
            print(f"journal/{name}.txt:{n}: skipped, expected 'date | title | ...': {line}")
            continue
        iid = slugify(f"{title} {d2}") or "item"
        seen[iid] += 1
        if seen[iid] > 1:  # had it again
            iid += f"-{seen[iid]}"
        items.append(dict(id=iid, date="" if when == "-" else when, title=title,
                          details=[d for d in (d1, d2) if d],
                          rating=rating if re.fullmatch(r"[0-5](\.5)?", rating) else "",
                          comment=inline_md(comment)))
    items.sort(key=lambda i: i["date"], reverse=True)  # stable: same date keeps file order
    return items


def build_list(spec, items):
    years = defaultdict(list)
    for i in items:
        years[i["date"][:4] or "earlier"].append(i)
    body = [f"<p>{spec['intro']}</p>"]
    if len(years) > 1:
        body.append('<p class="months">' + " ".join(f'<a href="#y{y}">{y}</a>' for y in years) + "</p>")
    for y, its in years.items():
        body.append(f'<h2 id="y{y}">{y} <span class="mute">({len(its)})</span></h2><ul class="films">')
        for i in its:
            line = f'<b>{esc(i["title"])}</b>'
            if i["details"]:
                line += f' <span class="mute">{esc(", ".join(i["details"]))}</span>'
            if i["rating"]:
                line += f' <span class="rating">{stars(i["rating"])}</span>'
            if i["comment"]:
                line += f'<br><span class="comment">{i["comment"]}</span>'
            body.append(f'<li id="{i["id"]}">{line}</li>')
        body.append("</ul>")
    write_page(spec["name"], spec["name"], "".join(body), here="collections")


# --- books (one file per book) -------------------------------------------------
# journal/books/<date>-<name>.md with front matter: date, title, author, rating, cover.
# cover can be an image URL or the name of an image in journal/books/;
# an image with the same name as the entry file is picked up too.

BOOKS = JOURNAL / "books"


def load_books():
    books = []
    for src in sorted(BOOKS.glob("*.md")) if BOOKS.exists() else []:
        if src.name.startswith("_"):
            continue
        meta, body = front_matter(src.read_text())
        m = re.match(r"\d{4}(-\d{2}(-\d{2})?)?", src.stem)
        when = meta.get("date") or (m.group(0) if m else "")
        cover, local = meta.get("cover", ""), []
        if not re.match(r"https?://", cover):
            local, cover = ([BOOKS / cover] if cover else []), None
        for c in local + [src.with_suffix(e) for e in IMAGE_EXT] + [src.with_suffix(e.upper()) for e in IMAGE_EXT]:
            if c.exists():
                cover = "media/books/" + process_image(c, OUT / "media" / "books", src.stem)
                break
        books.append(dict(id=src.stem, date=when, title=meta.get("title") or src.stem,
                          author=meta.get("author", ""), rating=meta.get("rating", ""),
                          cover=cover, body=render_md(body) if body else ""))
    books.sort(key=lambda b: b["date"], reverse=True)
    return books


def build_books(books):
    years = defaultdict(list)
    for bk in books:
        years[bk["date"][:4] or "earlier"].append(bk)
    body = ["<p>Books I have read, and what I thought of them.</p>"]
    if len(years) > 1:
        body.append('<p class="months">' + " ".join(f'<a href="#y{y}">{y}</a>' for y in years) + "</p>")
    for y, bks in years.items():
        body.append(f'<h2 id="y{y}">{y} <span class="mute">({len(bks)})</span></h2>')
        for bk in bks:
            meta = [esc(x) for x in (bk["author"],) if x]
            if len(bk["date"]) > 4:
                meta.append(f"read {bk['date']}")
            if bk["rating"]:
                meta.append(f'<span class="rating">{stars(bk["rating"])}</span>')
            short = "" if bk["body"] else " short"
            out = [f'<article class="entry book{short}" id="{bk["id"]}">']
            if bk["cover"]:
                out.append(f'<img class="cover" src="{esc(bk["cover"])}" alt="{esc(bk["title"])}" '
                           f'loading="lazy" referrerpolicy="no-referrer">')
            out.append(f'<h3>{esc(bk["title"])}</h3>')
            if meta:
                out.append(f'<p class="meta">{" · ".join(meta)}</p>')
            out.append(bk["body"] + "</article>")
            body.append("".join(out))
    write_page("books", "books", "".join(body), here="books")


# --- home log -----------------------------------------------------------------

def load_log_lines():
    """journal/log.txt: one line per note, 'YYYY-MM-DD  text in markdown'."""
    f = JOURNAL / "log.txt"
    items = []
    if f.exists():
        for line in f.read_text().splitlines():
            m = re.match(r"(\d{4}-\d{2}-\d{2})\s+(.+)", line.strip())
            if m:
                inline = render_md(m.group(2))
                items.append((m.group(1), re.sub(r"^<p>|</p>$", "", inline)))
    return items


def build_home(pages, entries, journals):
    """journals: [(label, page, items)] whose items have date, id, title, rating."""
    months = defaultdict(lambda: dict(notes=[], coffee=[], edits=set(), journals=defaultdict(list)))
    for label, page, items in journals:
        for i in items:
            if len(i["date"]) >= 7:  # only things with at least a month go on the log
                months[i["date"][:7]]["journals"][(label, page)].append(i)
    for day, text in load_log_lines():
        months[day[:7]]["notes"].append(text)
    for e in entries:
        months[e["date"][:7]]["coffee"].append(e)
    for p in pages.values():
        if p["slug"] != "index":
            for d in p["edits"]:
                months[d[:7]]["edits"].add(p["slug"])

    intro = pages.get("index", {}).get("text", "")
    body = [art("home", "scene"), render_md(intro)]
    order = sorted(months, reverse=True)
    body.append('<p class="months">' + " ".join(
        f'<a href="#{month_id(ym)}">{month_name(ym)[:3].lower()} {ym[:4]}</a>' for ym in order) + "</p>")
    for ym in order:
        m = months[ym]
        body.append(f'<h2 id="{month_id(ym)}">{month_name(ym)}</h2>')
        photo = next((e for e in m["coffee"] if e["image"]), None)
        if photo:
            body.append(f'<a href="coffee-journal.html#{photo["id"]}"><img class="banner" '
                        f'src="{photo["image"]}" alt="{esc(photo["name"])}" loading="lazy"></a>')
        items = [f"<li>{t}</li>" for t in m["notes"]]
        if m["coffee"]:
            cups = ", ".join(
                f'<a href="coffee-journal.html#{e["id"]}">{esc(e["name"])}</a>'
                + (f' <span class="rating">{stars(e["rating"])}</span>' if e["rating"] else "")
                for e in m["coffee"])
            items.append(f"<li><b>Coffee:</b> {cups}</li>")
        for (label, page), its in m["journals"].items():
            things = ", ".join(
                f'<a href="{page}.html#{i["id"]}">{esc(i["title"])}</a>'
                + (f' <span class="rating">{stars(i["rating"])}</span>' if i["rating"] else "")
                for i in its)
            items.append(f"<li><b>{label}:</b> {things}</li>")
        if m["edits"]:
            edited = ", ".join(f'<a href="{s}.html">{esc(pages[s]["title"])}</a>'
                               for s in sorted(m["edits"], key=lambda s: pages[s]["title"].lower()))
            items.append(f"<li><b>Garden:</b> tended {edited}</li>")
        body.append("<ul class=log>" + "".join(items) + "</ul>")
    write_page("index", "home", "".join(body), here="log")


def build_all_pages(pages, coffees):
    rows = sorted([(p["title"], p["slug"], p["updated"]) for p in pages.values() if p["slug"] != "index"]
                  + [(es[0]["name"] + " (coffee)", s, es[0]["date"]) for s, es in coffees.items()],
                  key=lambda r: r[0].lower())
    body = "<ul class=index>" + "".join(
        f'<li><a href="{s}.html">{esc(t)}</a> <span class="mute">{d}</span></li>' for t, s, d in rows) + "</ul>"
    write_page("pages", "all pages", body)


# --- main ---------------------------------------------------------------------

def main():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copy2(THEME / "style.css", OUT / "style.css")
    if MEDIA.exists():
        for src in MEDIA.rglob("*"):
            if src.is_file() and not src.name.startswith("."):
                dst = OUT / "media" / src.relative_to(MEDIA)
                if src.suffix.lower() in IMAGE_EXT:
                    process_image(src, dst.parent, src.stem, keep_name=True)
                else:
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)

    pages = load_docs(git_history())
    link_pages(pages)
    build_docs(pages)
    journals = []
    for spec in LISTS:
        items = load_list(spec["name"])
        build_list(spec, items)
        journals.append((spec["title"], spec["name"], items))
    books = load_books()
    build_books(books)
    journals.insert(0, ("Books", "books", books))
    for label, page, items in journals:  # list them with the collections
        dated = [i["date"] for i in items if i["date"]]
        pages[page] = dict(slug=page, title=label, folder=None, section="collections",
                           updated=max(dated) if dated else TODAY, edits=[], links=set())
    for section in ("knowledge", "collections"):
        write_page(section, section, section_list(pages, section), here=section)
    entries = load_coffee()
    coffees = build_coffee(entries)
    build_home(pages, entries, journals)
    build_all_pages(pages, coffees)
    repo = SOURCE_URL.rstrip("/").split("github.com/")[1]
    add = ((THEME / "add.html").read_text().replace("{{repo}}", repo)
           .replace("{{repo_name}}", repo.split("/")[1]).replace("{{branch}}", BRANCH))
    write_page("add", "add", add, head='<meta name="robots" content="noindex">')
    counts = ", ".join(f"{len(items)} {page}" for _, page, items in journals)
    print(f"built {len(pages)} pages, {len(entries)} coffee entries, {counts} -> {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
