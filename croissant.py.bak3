#!/usr/bin/env python3
import json, re, sys, html, hashlib, urllib.request
from urllib.parse import urlparse
from pathlib import Path
from datetime import date

ROOT = Path(__file__).parent
URLS = ROOT / "urls.txt"
RAW = ROOT / "data" / "raw"
DONE = ROOT / "data" / "recipes"
SITE = ROOT / "docs"
API = "http://10.0.2.2:1235/v1/chat/completions"   # use the same port as your opencode.json
MODEL = "google/gemma-4-12b"                        # must match the model ID in LM Studio
SITE_NAME = "Croissant Crew"
for d in (RAW, DONE, SITE):
    d.mkdir(parents=True, exist_ok=True)

CSS = """
body{font-family:Georgia,serif;max-width:720px;margin:0 auto;padding:1rem;line-height:1.6;color:#2b2118;background:#fffaf2}
header{padding:1rem 0;border-bottom:2px solid #e0a458;margin-bottom:1.5rem}
header a{font-size:1.6rem;font-weight:bold;color:#8a4b08;text-decoration:none}
h1{margin-top:0}h2{color:#8a4b08;border-bottom:1px solid #eadcc7;padding-bottom:.2rem}
a{color:#a14a00}.meta,.src,footer{color:#6b5a48;font-size:.9rem}.intro{font-style:italic}
ul.recipes{list-style:none;padding:0}ul.recipes li{padding:.7rem 0;border-bottom:1px solid #eadcc7}
ul.recipes a{font-size:1.15rem;font-weight:bold}ul.recipes span{display:block;color:#6b5a48;font-size:.9rem}
input{width:100%;padding:.6rem;font-size:1rem;border:1px solid #c9b79c;border-radius:6px;box-sizing:border-box}
footer{margin-top:3rem;padding-top:1rem;border-top:1px solid #eadcc7}
"""
SEARCH_JS = ("document.getElementById('q').addEventListener('input',function(){var v=this.value.toLowerCase();"
             "document.querySelectorAll('#list li').forEach(function(li){li.style.display="
             "li.dataset.s.indexOf(v)>-1?'':'none';});});")

def clean(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(t)))).strip()

def slugify(t):
    return re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")[:60] or "recipe"

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal recipe collector)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")

def find_recipe(node):
    if isinstance(node, list):
        for n in node:
            r = find_recipe(n)
            if r:
                return r
    elif isinstance(node, dict):
        t = node.get("@type")
        if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
            return node
        return find_recipe(node.get("@graph"))
    return None

def flatten_steps(x):
    out = []
    if isinstance(x, str):
        out.append(clean(x))
    elif isinstance(x, list):
        for i in x:
            out += flatten_steps(i)
    elif isinstance(x, dict):
        if "itemListElement" in x:
            out += flatten_steps(x["itemListElement"])
        elif "text" in x:
            out.append(clean(x["text"]))
    return [s for s in out if s]

def nice_time(s):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?", s or "")
    if not m:
        return ""
    h, mi = m.groups()
    return " ".join(p for p in [f"{h} hr" if h else "", f"{mi} min" if mi else ""] if p)

PASTE = ROOT / "paste"

def page_to_text(page_html):
    t = re.sub(r"(?is)<(script|style|noscript|svg|nav|footer|form)\b.*?</\1>", " ", page_html)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|ul|ol)>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in html.unescape(t).splitlines()]
    return "\n".join(l for l in lines if l)

def store(rid, url, title, ings, steps, prep="", cook="", yld=""):
    data = {
        "id": rid, "url": url,
        "source": urlparse(url).netloc.replace("www.", ""),
        "title": title, "ingredients": ings, "steps": steps,
        "prep": prep, "cook": cook, "yield": yld,
    }
    (RAW / f"{rid}.json").write_text(json.dumps(data, indent=2))
    print("  Saved:", title)

def from_text(rid, url, text):
    prompt = (
        "Below is the text of a web page that contains a recipe. Extract the recipe exactly as written. "
        "Do not add, remove or change any quantity, temperature or time. "
        "Ignore comments, adverts, life stories and navigation.\n"
        'Reply with JSON only: {"title": "", "ingredients": [""], "steps": [""], "prep": "", "cook": "", "yield": ""}\n'
        'If there is no recipe in the text, reply with {"title": "", "ingredients": [], "steps": []}.\n\n'
        "PAGE TEXT:\n" + text[:14000]
    )
    try:
        r = llm(prompt)
    except Exception as ex:
        print("  The model could not read it:", ex)
        return False
    ings = [clean(i) for i in r.get("ingredients", []) if str(i).strip()]
    steps = [clean(s) for s in r.get("steps", []) if str(s).strip()]
    if not r.get("title") or not ings or not steps:
        print("  The model could not find a recipe in that text - skipped")
        return False
    odd = sorted(set(re.findall(r"\d+", " ".join(ings + steps))) - set(re.findall(r"\d+", text)))
    if odd:
        print(f"  CHECK: these numbers are not in the page text: {odd}")
    store(rid, url, clean(r["title"]), ings, steps,
          clean(r.get("prep", "")), clean(r.get("cook", "")), clean(r.get("yield", "")))
    return True

def cmd_fetch():
    PASTE.mkdir(exist_ok=True)
    lines = URLS.read_text().splitlines() if URLS.exists() else []
    urls = [u.strip() for u in lines if u.strip() and not u.startswith("#")]
    for url in urls:
        rid = hashlib.md5(url.encode()).hexdigest()[:10]
        if (RAW / f"{rid}.json").exists():
            continue
        print("Fetching:", url)
        try:
            page_html = get(url)
        except Exception as ex:
            print("  Could not download:", ex)
            print("  Tip: put the recipe text in the paste folder instead")
            continue
        rec = None
        for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page_html, re.S | re.I):
            try:
                rec = find_recipe(json.loads(block))
            except Exception:
                continue
            if rec:
                break
        steps = flatten_steps(rec.get("recipeInstructions")) if rec else []
        if rec and steps:
            y = rec.get("recipeYield", "")
            if isinstance(y, list):
                y = y[0] if y else ""
            store(rid, url, clean(rec.get("name", "Untitled recipe")),
                  [clean(i) for i in rec.get("recipeIngredient", [])], steps,
                  nice_time(rec.get("prepTime")), nice_time(rec.get("cookTime")), clean(y))
            continue
        print("  No standard recipe data - asking the model to read the page text")
        from_text(rid, url, page_to_text(page_html))
    for f in sorted(PASTE.glob("*.txt")):
        first, _, body = f.read_text(errors="replace").partition("\n")
        url = first.strip()
        if not url.startswith("http"):
            print(f"Skipping {f.name}: the first line must be the recipe link")
            continue
        rid = hashlib.md5(url.encode()).hexdigest()[:10]
        if (RAW / f"{rid}.json").exists():
            continue
        print("Reading pasted text:", f.name)
        from_text(rid, url, body)


def llm(prompt):
    body = json.dumps({
        "model": MODEL, "temperature": 0.3, "max_tokens": 3000,
        "messages": [
            {"role": "system", "content": "You are a careful recipe editor. You reply with JSON only."},
            {"role": "user", "content": prompt},
        ]}).encode()
    req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=900) as r:
        text = json.load(r)["choices"][0]["message"]["content"]
    return json.loads(text[text.find("{"): text.rfind("}") + 1])

def cmd_rewrite():
    done_ids = {json.loads(p.read_text())["id"] for p in DONE.glob("*.json")}
    warnings = []
    for p in sorted(RAW.glob("*.json")):
        raw = json.loads(p.read_text())
        if raw["id"] in done_ids:
            continue
        print("Rewriting:", raw["title"])
        orig = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(raw["steps"]))
        prompt = (
            "Rewrite the cooking method below in your own words, in a friendly, clear style for a family recipe site.\n"
            "Rules:\n"
            "- Keep every quantity, temperature, time and ingredient exactly as in the original.\n"
            "- Do not invent steps, ingredients or tips. Keep the same order.\n"
            "- Use clear short steps.\n"
            'Reply with JSON only: {"intro": "one short sentence describing the dish", "steps": ["step 1", "step 2"]}\n\n'
            f"Recipe: {raw['title']}\nIngredients:\n" + "\n".join(raw["ingredients"]) +
            f"\n\nOriginal method:\n{orig}\n")
        result = None
        for attempt in range(3):
            try:
                result = llm(prompt)
                if result.get("steps"):
                    break
            except Exception as ex:
                print("  retrying:", ex)
        if not result or not result.get("steps"):
            print("  FAILED - will try again next run")
            continue
        new_steps = [str(s) for s in result["steps"]]
        missing = sorted(set(re.findall(r"\d+", orig)) - set(re.findall(r"\d+", " ".join(new_steps))))
        slug = slugify(raw["title"])
        if (DONE / f"{slug}.json").exists():
            slug += "-" + raw["id"][:4]
        raw.update({"slug": slug, "intro": str(result.get("intro", "")),
                    "steps_rewritten": new_steps, "numbers_missing": missing,
                    "added": str(date.today())})
        (DONE / f"{slug}.json").write_text(json.dumps(raw, indent=2))
        if missing:
            warnings.append((raw["title"], missing))
    for title, missing in warnings:
        print(f"CHECK: '{title}' - these numbers from the original are missing in the rewrite: {missing}")

def page(title, body, script=""):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title><style>{CSS}</style></head><body>
<header><a href="index.html">&#129360; {SITE_NAME}</a></header>
<main>{body}</main>
<footer>{SITE_NAME}: recipes we love, reworded and collected by us.</footer>
<script>{script}</script></body></html>"""

def recipe_body(r):
    e = html.escape
    meta = " · ".join(x for x in [
        f"Prep {r['prep']}" if r.get("prep") else "",
        f"Cook {r['cook']}" if r.get("cook") else "",
        f"Serves {r['yield']}" if r.get("yield") else ""] if x)
    ing = "".join(f"<li>{e(i)}</li>" for i in r["ingredients"])
    steps = "".join(f"<li>{e(s)}</li>" for s in r["steps_rewritten"])
    return (f"<h1>{e(r['title'])}</h1><p class='intro'>{e(r.get('intro', ''))}</p><p class='meta'>{e(meta)}</p>"
            f"<h2>Ingredients</h2><ul>{ing}</ul><h2>Method</h2><ol>{steps}</ol>"
            f"<p class='src'>Adapted from <a href='{e(r['url'])}'>{e(r['source'])}</a>.</p>")

def cmd_build():
    recipes = [json.loads(p.read_text()) for p in DONE.glob("*.json")]
    recipes.sort(key=lambda r: r["title"].lower())
    for old in SITE.glob("*.html"):
        old.unlink()
    items = []
    for r in recipes:
        (SITE / f"{r['slug']}.html").write_text(page(r["title"], recipe_body(r)), encoding="utf-8")
        search = html.escape((r["title"] + " " + " ".join(r["ingredients"])).lower(), quote=True)
        items.append(f"<li data-s=\"{search}\"><a href=\"{r['slug']}.html\">{html.escape(r['title'])}</a>"
                     f"<span>{html.escape(r.get('intro', ''))}</span></li>")
    body = ("<h1>Our recipes</h1><input id='q' placeholder='Search by recipe or ingredient...'>"
            f"<ul class='recipes' id='list'>{''.join(items) or '<li>No recipes yet.</li>'}</ul>")
    (SITE / "index.html").write_text(page(SITE_NAME, body, SEARCH_JS), encoding="utf-8")
    (SITE / ".nojekyll").touch()
    print(f"Built {len(recipes)} recipes into {SITE}")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("fetch", "all"):
        cmd_fetch()
    if cmd in ("rewrite", "all"):
        cmd_rewrite()
    if cmd in ("build", "all"):
        cmd_build()
