#!/usr/bin/env python3
"""
CROISSANT CREW - recipe site builder
====================================

COMMANDS (run from ~/croissant-crew)
    python3 croissant.py all         fetch + rewrite + categorise + build (the usual one)
    python3 croissant.py fetch       download recipes from urls.txt and read the paste/ folder
    python3 croissant.py rewrite     ask the AI to reword the method of new recipes
    python3 croissant.py categorise  label recipes that have no category yet
    python3 croissant.py build       rebuild the website files in docs/ (no AI needed)

PASTE FILE FORMATS (paste/*.txt)
    Recipe from a site that blocks scripts:  line 1 = the recipe link, then the copied recipe text
    Your own recipe (no link):               line 1 = own: Recipe Name, then your recipe text
                                             (don't rename the file afterwards or it counts as a new recipe)

HOW THE DATA FLOWS
    urls.txt / paste/*.txt  ->  data/raw/<id>.json        (recipe as found on the original page)
                            ->  data/recipes/<slug>.json  (reworded method + category)
                            ->  docs/*.html + docs/style.css  (the website GitHub Pages shows)

WHERE TO CHANGE THINGS (search for the section number below)
    LM Studio port or model name ........ SECTION 1  (SETTINGS)
    Add or rename a category ............ SECTION 1  (CATEGORIES) + a badge colour in SECTION 6
    What the AI is told to do ........... SECTION 5  (PROMPTS)
    Colours, fonts, spacing ............. SECTION 6  (CSS)
    Search box / filter buttons ......... SECTION 6  (JS)
    Page layout (HTML) .................. SECTION 7  (BUILDING THE WEBSITE)
"""
import hashlib
import html
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlparse


# =============================================================================
# SECTION 1 - SETTINGS
# Things you might need to change. Everything else reads from here.
# =============================================================================
ROOT = Path(__file__).parent          # the folder this script lives in
URLS = ROOT / "urls.txt"              # your list of recipe links
PASTE = ROOT / "paste"                # recipes you copy-pasted (for sites that block scripts)
RAW = ROOT / "data" / "raw"           # recipes as downloaded
DONE = ROOT / "data" / "recipes"      # recipes after the AI rewrite
SITE = ROOT / "docs"                  # the website (GitHub Pages serves this folder)

API = "http://10.0.2.2:1235/v1/chat/completions"   # LM Studio address. Port must match LM Studio
MODEL = "google/gemma-4-12b"                        # must match the model ID shown in LM Studio
SITE_NAME = "Croissant Crew"
FAVICON_EMOJI = "🥐"   # the emoji shown on the browser tab (any single emoji works)

# Recipe categories: "name": "what belongs in it" (the description is shown to the AI).
# To add one, add a line here AND add a .badge.<name> colour rule in the CSS (Section 6).
CATEGORIES = {
    "sweet": "desserts, biscuits, cakes, sweet baking, sweet drinks, sweet breakfasts",
    "savoury": "mains, sides, soups, salads, savoury baking, snacks",
}

for folder in (PASTE, RAW, DONE, SITE):
    folder.mkdir(parents=True, exist_ok=True)


# =============================================================================
# SECTION 2 - SMALL HELPERS
# Little tools used all over the script.
# =============================================================================
def clean(text):
    """Remove HTML tags and tidy up spaces."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(text)))).strip()


def slugify(text):
    """'Melting Moments!' -> 'melting-moments' (used for file names and web addresses)."""
    text = re.sub(r"[\u2019']", "", text.lower())       # "Nana's" -> "nanas", not "nana-s"
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60] or "recipe"


def numbers(text):
    """All whole numbers in some text. Used to spot quantities/temperatures the AI dropped or invented."""
    return set(re.findall(r"\d+", text))


def recipe_id(url):
    """A short, stable ID made from the recipe link. Names the file in data/raw."""
    return hashlib.md5(url.encode()).hexdigest()[:10]


def title_from_url(url):
    """Backup title taken from the link, e.g. .../melting-moments-2/<uuid> -> 'Melting Moments'."""
    parts = [x for x in urlparse(url).path.split("/") if x]
    if len(parts) >= 2 and re.fullmatch(r"[0-9a-f-]{20,}", parts[-1]):
        name = parts[-2]                          # taste.com.au style: /recipes/<name>/<uuid>
    else:
        name = parts[-1] if parts else "recipe"
    name = re.sub(r"\.\w+$", "", name)            # drop .html
    name = re.sub(r"-\d+$", "", name)             # drop trailing -2
    return name.replace("-", " ").title()


def load_json(path):
    return json.loads(path.read_text())


def save_json(path, data):
    path.write_text(json.dumps(data, indent=2))


def load_recipes():
    """Every finished recipe in data/recipes, as a list of dicts."""
    return [load_json(p) for p in sorted(DONE.glob("*.json"))]


# =============================================================================
# SECTION 3 - TALKING TO THE AI (LM Studio)
# Every AI request in the script goes through llm().
# =============================================================================
def llm(prompt, required=None):
    """Send a prompt to LM Studio and return its JSON reply as a dict.

    Tries up to 3 times. If `required` is given (for example "steps"), a reply
    that is missing that key counts as a failed attempt.
    A 'Connection refused' error means LM Studio is not reachable: see the SOP.
    """
    for attempt in range(1, 4):
        body = json.dumps({
            "model": MODEL, "temperature": 0.2, "max_tokens": 12000,
            "messages": [
                {"role": "system", "content": "You are a careful recipe editor. Reply with a single JSON object "
                                              "and nothing else. No explanations and no code fences."},
                {"role": "user", "content": prompt},
            ]}).encode()
        req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as response:
            result = json.load(response)
        choice = result["choices"][0]
        reply = (choice["message"].get("content") or "").strip()
        text = re.sub(r"<think>.*?</think>", "", reply, flags=re.S)   # ignore any "thinking" text
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start:end + 1])
                if not required or data.get(required):
                    return data
            except ValueError:
                pass
        usage = result.get("usage") or {}
        print(f"  Reply was not usable (attempt {attempt}, finish reason: {choice.get('finish_reason')}).")
        print(f"  Start of reply: {reply[:200]!r}")
        print(f"  Tokens: prompt={usage.get('prompt_tokens')}, reply={usage.get('completion_tokens')}, "
              f"hidden thinking text present: {bool(choice['message'].get('reasoning_content'))}")
        if choice.get("finish_reason") == "length":
            # Retrying would hit the same limit, so stop here (see SOP > Troubleshooting)
            print("  The model ran out of room before answering: raise Context Length in LM Studio, or use a non-thinking model.")
            break
    raise ValueError("the model did not return usable JSON")


# =============================================================================
# SECTION 4 - FETCHING RECIPES
# Three ways a recipe gets in, tried in this order:
#   A) the page has standard recipe data  -> read it directly (fast, exact)
#   B) the page has no standard data      -> the AI reads the page text
#   C) the site blocks scripts (403)      -> you paste the text into paste/*.txt
# =============================================================================
def get(url):
    """Download a web page as text."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal recipe collector)"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def find_recipe(node):
    """Search the page's embedded data for the part that describes a Recipe."""
    if isinstance(node, list):
        for item in node:
            found = find_recipe(item)
            if found:
                return found
    elif isinstance(node, dict):
        kind = node.get("@type")
        if kind == "Recipe" or (isinstance(kind, list) and "Recipe" in kind):
            return node
        return find_recipe(node.get("@graph"))
    return None


def flatten_steps(data):
    """Recipe steps come in many shapes (text, lists, sections). Turn them all into a flat list of text."""
    out = []
    if isinstance(data, str):
        out.append(clean(data))
    elif isinstance(data, list):
        for item in data:
            out += flatten_steps(item)
    elif isinstance(data, dict):
        if "itemListElement" in data:
            out += flatten_steps(data["itemListElement"])
        elif "text" in data:
            out.append(clean(data["text"]))
    return [s for s in out if s]


def nice_time(iso):
    """'PT1H30M' -> '1 hr 30 min'."""
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?", iso or "")
    if not match:
        return ""
    hours, mins = match.groups()
    return " ".join(p for p in [f"{hours} hr" if hours else "", f"{mins} min" if mins else ""] if p)


def page_to_text(page_html):
    """Strip a web page down to readable lines of text (for the AI to read in method B)."""
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|form)\b.*?</\1>", " ", page_html)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|ul|ol)>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in html.unescape(t).splitlines()]
    return "\n".join(line for line in lines if line)


def store(rid, url, title, ingredients, steps, prep="", cook="", servings="", own=False):
    """Save a freshly fetched recipe to data/raw/<id>.json."""
    save_json(RAW / f"{rid}.json", {
        "id": rid, "url": url, "source": urlparse(url).netloc.replace("www.", ""),
        "title": title, "ingredients": ingredients, "steps": steps,
        "prep": prep, "cook": cook, "yield": servings, "own": own,   # own=True: no web source
    })
    print("  Saved:", title)


def read_structured(page_html):
    """Method A: find the recipe data most sites embed in the page. Returns (recipe, steps) or None."""
    pattern = r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>'
    for block in re.findall(pattern, page_html, re.S | re.I):
        try:
            rec = find_recipe(json.loads(block))
        except Exception:
            continue
        steps = flatten_steps(rec.get("recipeInstructions")) if rec else []
        if rec and steps:
            return rec, steps
    return None


def from_text(rid, url, text, own=False, title=""):
    """Method B and C: ask the AI to pull the recipe out of plain text.
    own=True is for your own recipes (no link). `title` is the name you gave after "own:"."""
    prompt = (
        "Below is the text of a web page that contains a recipe. Extract the recipe exactly as written. "
        "Do not add, remove or change any quantity, temperature or time. "
        "Ignore comments, adverts, life stories and navigation.\n"
        'Reply with JSON only: {"title": "", "ingredients": [""], "steps": [""], "prep": "", "cook": "", "yield": ""}\n'
        'If there is no recipe in the text, reply with {"title": "", "ingredients": [], "steps": []}.\n\n'
        "PAGE TEXT:\n" + text[:14000])
    try:
        result = llm(prompt)
    except Exception as ex:
        print("  The model could not read it:", ex)
        return
    ingredients = [clean(i) for i in result.get("ingredients", []) if str(i).strip()]
    steps = [clean(s) for s in result.get("steps", []) if str(s).strip()]
    if not ingredients or not steps:
        print("  The model could not find a recipe in that text - skipped")
        return
    # Safety check: warn about any number the AI produced that is not in the original text
    odd = sorted(numbers(" ".join(ingredients + steps)) - numbers(text))
    if odd:
        print(f"  CHECK: these numbers are not in the page text: {odd}")
    # Title priority: the name you typed > the AI's guess > a name made from the link
    title = clean(title) or clean(result.get("title", "")) or (title_from_url(url) if url else "")
    if not title:
        print("  No recipe title found - put it on the first line like:  own: Nana's Lasagne")
        return
    store(rid, url, title, ingredients, steps,
          clean(result.get("prep", "")), clean(result.get("cook", "")), clean(result.get("yield", "")), own)


def fetch_links():
    """Go through urls.txt (lines starting with # are ignored)."""
    lines = URLS.read_text().splitlines() if URLS.exists() else []
    urls = [u.strip() for u in lines if u.strip() and not u.startswith("#")]
    for url in urls:
        rid = recipe_id(url)
        if (RAW / f"{rid}.json").exists():
            continue                                   # already have it
        print("Fetching:", url)
        try:
            page_html = get(url)
        except Exception as ex:
            print("  Could not download:", ex)
            print("  Tip: put the recipe text in the paste folder instead")
            continue
        found = read_structured(page_html)
        if found:                                      # method A
            rec, steps = found
            servings = rec.get("recipeYield", "")
            if isinstance(servings, list):
                servings = servings[0] if servings else ""
            store(rid, url, clean(rec.get("name", "")) or title_from_url(url),
                  [clean(i) for i in rec.get("recipeIngredient", [])], steps,
                  nice_time(rec.get("prepTime")), nice_time(rec.get("cookTime")), clean(servings))
        else:                                          # method B
            print("  No standard recipe data - asking the model to read the page text")
            from_text(rid, url, page_to_text(page_html))


def read_paste_folder():
    """Method C: paste/*.txt files. The first line says what the file is (see the top of this script)."""
    for path in sorted(PASTE.glob("*.txt")):
        first_line, _, body = path.read_text(errors="replace").partition("\n")
        first_line = first_line.strip()
        if first_line.lower().startswith("own:"):          # your own recipe, no link
            url, own, title = "", True, first_line[4:].strip()
            rid = recipe_id("own:" + path.name)
        elif first_line.startswith("http"):                # copied from a website
            url, own, title = first_line, False, ""
            rid = recipe_id(url)
        else:
            print(f"Skipping {path.name}: the first line must be the recipe link, or 'own: Recipe Name'")
            continue
        if (RAW / f"{rid}.json").exists():
            continue
        print("Reading pasted text:", path.name)
        from_text(rid, url, body, own, title)


def cmd_fetch():
    fetch_links()
    read_paste_folder()


# =============================================================================
# SECTION 5 - REWRITING AND CATEGORISING (the AI jobs)
# PROMPTS are the instructions given to the AI. Edit the wording here if the
# results are not what you want.
# =============================================================================
def rewrite_prompt(title, ingredients, method):
    return (
        "Rewrite the cooking method below in your own words, in a friendly, clear style for a family recipe site.\n"
        "Rules:\n"
        "- Keep every quantity, temperature, time and ingredient exactly as in the original.\n"
        "- Do not invent steps, ingredients or tips. Keep the same order.\n"
        "- Use clear short steps.\n"
        'Reply with JSON only: {"intro": "one short sentence describing the dish", "steps": ["step 1", "step 2"]}\n\n'
        f"Recipe: {title}\nIngredients:\n{ingredients}\n\nOriginal method:\n{method}\n")


def category_prompt(title, ingredients):
    options = "\n".join(f"- {name}: {desc}" for name, desc in CATEGORIES.items())
    names = " or ".join(f'"{name}"' for name in CATEGORIES)
    return (
        f"Which category best fits this recipe?\n{options}\n"
        f'Reply with JSON only, like {{"category": "{next(iter(CATEGORIES))}"}}. The category must be {names}.\n\n'
        f"Recipe: {title}\nIngredients:\n{ingredients}")


def intro_prompt(title, ingredients):
    return ("Write one short, friendly sentence describing this dish for a family recipe site.\n"
            'Reply with JSON only: {"intro": "your sentence"}\n\n'
            f"Recipe: {title}\nIngredients:\n{ingredients}")


def write_intro(recipe):
    """For your own recipes the method is kept as you wrote it; the AI only writes the one-line intro."""
    try:
        return str(llm(intro_prompt(recipe["title"], "\n".join(recipe["ingredients"][:25])), required="intro")["intro"])
    except Exception as ex:
        print("  Could not write an intro:", ex)
        return ""


def classify(recipe):
    """Ask the AI for a category. Returns '' if it cannot decide (fix those by hand in data/recipes)."""
    try:
        answer = llm(category_prompt(recipe["title"], "\n".join(recipe["ingredients"][:25])))
        category = str(answer.get("category", "")).strip().lower()
    except Exception as ex:
        print("  Could not classify:", ex)
        return ""
    return category if category in CATEGORIES else ""


def cmd_rewrite():
    """Turn each recipe in data/raw that has no finished version yet into data/recipes/<slug>.json."""
    done_ids = {r["id"] for r in load_recipes()}
    warnings = []
    for path in sorted(RAW.glob("*.json")):
        raw = load_json(path)
        if raw["id"] in done_ids:
            continue
        if raw.get("own"):
            # Your own recipe: keep your method exactly as written, only add a one-line intro
            print("Adding your own recipe:", raw["title"])
            new_steps, missing, intro = [str(s) for s in raw["steps"]], [], write_intro(raw)
        else:
            print("Rewriting:", raw["title"])
            original = "\n".join(f"{n}. {s}" for n, s in enumerate(raw["steps"], 1))
            try:
                result = llm(rewrite_prompt(raw["title"], "\n".join(raw["ingredients"]), original), required="steps")
            except Exception as ex:
                print("  FAILED - will try again next run:", ex)
                continue
            new_steps = [str(s) for s in result["steps"]]
            intro = str(result.get("intro", ""))
            # Safety check: numbers in the original method that vanished from the rewrite
            # (compares the raw steps, not 'original', which has step numbers 1. 2. 3. added)
            missing = sorted(numbers(" ".join(raw["steps"])) - numbers(" ".join(new_steps)))
        slug = slugify(raw["title"])
        if (DONE / f"{slug}.json").exists():           # two recipes with the same name
            slug += "-" + raw["id"][:4]
        raw.update({"slug": slug, "intro": intro, "steps_rewritten": new_steps,
                    "numbers_missing": missing, "category": classify(raw), "added": str(date.today())})
        save_json(DONE / f"{slug}.json", raw)
        if missing:
            warnings.append((raw["title"], missing))
    for title, missing in warnings:
        print(f"CHECK: '{title}' - these numbers from the original are missing in the rewrite: {missing}")


def cmd_categorise():
    """Label finished recipes that have no (valid) category. Hand-set categories are never changed."""
    for path in sorted(DONE.glob("*.json")):
        recipe = load_json(path)
        if recipe.get("category") in CATEGORIES:
            continue
        category = classify(recipe)
        if category:
            recipe["category"] = category
            save_json(path, recipe)
        print(f"Category for '{recipe['title']}':", category or "could not decide - edit the file by hand")


# =============================================================================
# SECTION 6 - WEBSITE LOOK: CSS (style) AND JS (search + filter buttons)
# The CSS is saved once as docs/style.css and every page links to it, so a
# colour change here changes the whole site on the next build.
# =============================================================================
# Roboto is hosted on our own site (docs/fonts/) so no outside website is needed.
# See the SOP: download these 3 files once into ~/croissant-crew/docs/fonts/
FONT_FILES = ["roboto-latin-400-normal.woff2", "roboto-latin-700-normal.woff2", "roboto-latin-900-normal.woff2"]

CSS = """
/* ---- 0. FONT: Roboto, loaded from docs/fonts/ (400 = normal, 700 = bold, 900 = extra bold) ---- */
@font-face{font-family:Roboto;font-weight:400;font-style:normal;font-display:swap;src:url(fonts/roboto-latin-400-normal.woff2) format("woff2")}
@font-face{font-family:Roboto;font-weight:700;font-style:normal;font-display:swap;src:url(fonts/roboto-latin-700-normal.woff2) format("woff2")}
@font-face{font-family:Roboto;font-weight:900;font-style:normal;font-display:swap;src:url(fonts/roboto-latin-900-normal.woff2) format("woff2")}

/* ---- 1. COLOURS: change these and the whole site changes ---- */
:root{
  --ink:#0b132b;        /* main text */
  --paper:#fffaf2;      /* page background */
  --navy:#1c2541;       /* links and the site name */
  --slate:#3a506b;      /* headings, small print, selected button */
  --teal:#5bc0be;       /* lines and borders */
  --steel:#6b8eaa;      /* outline of the selected button */
  --sweet-bg:#fde2ec;   --sweet-fg:#9b1c4d;     /* "Sweet" badge */
  --savoury-bg:#e1efd8; --savoury-fg:#2f6b1f;   /* "Savoury" badge */
}

/* ---- 2. PAGE BASICS ---- */
body{font-family:Roboto,"Segoe UI",Arial,sans-serif;max-width:720px;margin:0 auto;padding:1rem;line-height:1.6;color:var(--ink);background:var(--paper)}
a{color:var(--navy)}
h1{margin-top:0;font-weight:900}
h2{color:var(--slate);border-bottom:1px solid var(--teal);padding-bottom:.2rem;font-weight:700}

/* ---- 3. HEADER AND FOOTER ---- */
header{padding:1rem 0;border-bottom:2px solid var(--slate);margin-bottom:1.5rem}
header a{font-size:1.6rem;font-weight:bold;color:var(--navy);text-decoration:none}
footer{margin-top:3rem;padding-top:1rem;border-top:1px solid var(--teal)}
footer,.meta,.src{color:var(--slate);font-size:.9rem}

/* ---- 4. RECIPE PAGE ---- */
.intro{font-style:italic}

/* ---- 5. HOMEPAGE: search box, filter buttons, recipe list ---- */
input{width:100%;padding:.6rem;font-size:1rem;border:1px solid var(--teal);border-radius:6px;box-sizing:border-box}
.tabs{margin:1rem 0}
.tabs button{font:inherit;padding:.45rem 1rem;margin:0 .4rem .4rem 0;border:1px solid var(--ink);background:var(--paper);border-radius:999px;cursor:pointer;color:var(--slate)}
.tabs button.on{background:var(--slate);color:#fff;border-color:var(--steel)}
ul.recipes{list-style:none;padding:0}
ul.recipes li{padding:.7rem 0;border-bottom:1px solid var(--teal)}
ul.recipes a{font-size:1.15rem;font-weight:bold}
.blurb{display:block;color:var(--slate);font-size:.9rem}

/* ---- 6. CATEGORY BADGES (add a .badge.<name> rule for each new category) ---- */
.badge{display:inline-block;font-size:.75rem;padding:.1rem .6rem;border-radius:999px;margin-left:.5rem;vertical-align:middle;font-weight:normal}
.badge.sweet{background:var(--sweet-bg);color:var(--sweet-fg)}
.badge.savoury{background:var(--savoury-bg);color:var(--savoury-fg)}
"""

# Homepage behaviour: the search box and the All/Sweet/Savoury buttons work together.
JS = """
var category = 'all';                                   // which button is selected

function applyFilters() {                               // show/hide recipes to match search + button
  var search = document.getElementById('q').value.toLowerCase();
  var shown = 0;
  document.querySelectorAll('#list li').forEach(function (li) {
    var show = (category === 'all' || li.dataset.c === category) && li.dataset.s.indexOf(search) > -1;
    li.style.display = show ? '' : 'none';
    if (show) { shown++; }
  });
  document.getElementById('empty').style.display = shown ? 'none' : '';   // "No recipes here yet."
}

document.getElementById('q').addEventListener('input', applyFilters);   // typing in the search box

document.querySelectorAll('.tabs button').forEach(function (button) {   // clicking a button
  button.addEventListener('click', function () {
    category = button.dataset.c;
    document.querySelectorAll('.tabs button').forEach(function (b) { b.classList.toggle('on', b === button); });
    applyFilters();
  });
});
"""


# =============================================================================
# SECTION 7 - BUILDING THE WEBSITE
# Turns data/recipes/*.json into the HTML files in docs/.
# =============================================================================
# The favicon is also embedded straight into every page (no separate file to fetch or cache)
FAVICON_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
               f'<text x="50" y="80" font-size="80" text-anchor="middle">{FAVICON_EMOJI}</text></svg>')
FAVICON_HREF = "data:image/svg+xml," + quote(FAVICON_SVG)
CSS_VERSION = hashlib.md5(CSS.encode()).hexdigest()[:8]   # changes only when the CSS changes (refreshes browser cache)


def badge_html(category):
    """The little coloured 'Sweet' / 'Savoury' tag ('' if the recipe has no category)."""
    return f'<span class="badge {category}">{category.title()}</span>' if category in CATEGORIES else ""


def page(title, body, script=""):
    """The frame shared by every page: head, header, footer."""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="{FAVICON_HREF}">
<link rel="stylesheet" href="style.css?v={CSS_VERSION}">
<title>{html.escape(title)}</title></head><body>
<header><a href="index.html">&#129360; {SITE_NAME}</a></header>
<main>{body}</main>
<footer>{SITE_NAME}: recipes we love, reworded and collected by us.</footer>
<script>{script}</script></body></html>"""


def recipe_body(r):
    """The inside of one recipe page."""
    e = html.escape
    meta = " · ".join(x for x in [
        f"Prep {r['prep']}" if r.get("prep") else "",
        f"Cook {r['cook']}" if r.get("cook") else "",
        f"Serves {r['yield']}" if r.get("yield") else ""] if x)
    ingredients = "".join(f"<li>{e(i)}</li>" for i in r["ingredients"])
    method = "".join(f"<li>{e(s)}</li>" for s in r["steps_rewritten"])
    source = ("Our own recipe." if r.get("own")
              else f"Adapted from <a href='{e(r['url'])}'>{e(r['source'])}</a>.")
    return (f"<h1>{e(r['title'])}{badge_html(r.get('category', ''))}</h1>"
            f"<p class='intro'>{e(r.get('intro', ''))}</p><p class='meta'>{e(meta)}</p>"
            f"<h2>Ingredients</h2><ul>{ingredients}</ul><h2>Method</h2><ol>{method}</ol>"
            f"<p class='src'>{source}</p>")


def index_body(recipes, counts):
    """The inside of the homepage: search box, filter buttons, recipe list."""
    e = html.escape
    items = []
    for r in recipes:
        category = r.get("category", "")
        search_text = e((r["title"] + " " + " ".join(r["ingredients"])).lower(), quote=True)
        items.append(
            f'<li data-c="{category if category in CATEGORIES else "other"}" data-s="{search_text}">'
            f'<a href="{r["slug"]}.html">{e(r["title"])}</a>{badge_html(category)}'
            f'<span class="blurb">{e(r.get("intro", ""))}</span></li>')
    buttons = [f'<button class="on" data-c="all">All ({len(recipes)})</button>']
    buttons += [f'<button data-c="{c}">{c.title()} ({counts[c]})</button>' for c in CATEGORIES]
    return ("<h1>Our recipes</h1><input id='q' placeholder='Search by recipe or ingredient...'>"
            f"<div class='tabs'>{''.join(buttons)}</div>"
            f"<ul class='recipes' id='list'>{''.join(items)}</ul>"
            "<p id='empty' style='display:none'>No recipes here yet.</p>")


def cmd_build():
    """Rebuild every page in docs/. Safe to run any time; it does not use the AI."""
    recipes = sorted(load_recipes(), key=lambda r: r["title"].lower())
    for old in SITE.glob("*.html"):                    # clear old pages (removed recipes disappear)
        old.unlink()
    counts = {c: 0 for c in CATEGORIES}
    uncategorised = []
    for r in recipes:
        if r.get("category") in CATEGORIES:
            counts[r["category"]] += 1
        else:
            uncategorised.append(r["title"])
        (SITE / f"{r['slug']}.html").write_text(page(r["title"], recipe_body(r)), encoding="utf-8")
    (SITE / "index.html").write_text(page(SITE_NAME, index_body(recipes, counts), JS), encoding="utf-8")
    (SITE / "style.css").write_text(CSS, encoding="utf-8")
    # Browser-tab icon: a tiny SVG that draws the emoji from FAVICON_EMOJI (Section 1)
    (SITE / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
        f'<text x="50" y="80" font-size="80" text-anchor="middle">{FAVICON_EMOJI}</text></svg>',
        encoding="utf-8")
    (SITE / ".nojekyll").touch()                       # tells GitHub Pages to serve files as they are
    missing_fonts = [f for f in FONT_FILES if not (SITE / "fonts" / f).exists()]
    if missing_fonts:
        print("  WARNING: font files missing in docs/fonts/ - the site will use a fallback font:", missing_fonts)
    summary = ", ".join(f"{n} {c}" for c, n in counts.items())
    print(f"Built {len(recipes)} recipes ({summary}) into {SITE}")
    for title in uncategorised:
        print(f"  No category yet: {title}")


# =============================================================================
# SECTION 8 - COMMAND LINE
# Reads the word you type after 'python3 croissant.py' and runs the matching step.
# =============================================================================
COMMANDS = {"fetch": cmd_fetch, "rewrite": cmd_rewrite, "categorise": cmd_categorise, "build": cmd_build}

if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "all"
    if command == "all":
        for step in COMMANDS.values():                 # runs in the order listed above
            step()
    elif command in COMMANDS:
        COMMANDS[command]()
    else:
        print(f"Unknown command '{command}'. Use one of: all, {', '.join(COMMANDS)}")
