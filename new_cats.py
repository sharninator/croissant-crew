CSS += """
.tabs{margin:1rem 0}
.tabs button{font:inherit;padding:.45rem 1rem;margin:0 .4rem .4rem 0;border:1px solid #c9b79c;background:#fff;border-radius:999px;cursor:pointer;color:#8a4b08}
.tabs button.on{background:#8a4b08;color:#fff;border-color:#8a4b08}
.badge{display:inline-block;font-size:.75rem;padding:.1rem .6rem;border-radius:999px;margin-left:.5rem;vertical-align:middle;font-weight:normal}
.badge.sweet{background:#fde2ec;color:#9b1c4d}
.badge.savoury{background:#e1efd8;color:#2f6b1f}
ul.recipes span.badge{display:inline-block;font-size:.75rem;margin-left:.5rem}
ul.recipes span.badge.sweet{color:#9b1c4d}
ul.recipes span.badge.savoury{color:#2f6b1f}
"""

SEARCH_JS = """
var cat='all';
function apply(){
  var v=document.getElementById('q').value.toLowerCase();
  var n=0;
  document.querySelectorAll('#list li').forEach(function(li){
    var show=(cat==='all'||li.dataset.c===cat)&&li.dataset.s.indexOf(v)>-1;
    li.style.display=show?'':'none';
    if(show){n++;}
  });
  document.getElementById('empty').style.display=n?'none':'';
}
document.getElementById('q').addEventListener('input',apply);
document.querySelectorAll('.tabs button').forEach(function(b){
  b.addEventListener('click',function(){
    cat=b.dataset.c;
    document.querySelectorAll('.tabs button').forEach(function(x){x.classList.toggle('on',x===b);});
    apply();
  });
});
"""

CATS = ("sweet", "savoury")

def classify(r):
    prompt = (
        "Is this recipe sweet (desserts, biscuits, cakes, sweet baking, sweet drinks, sweet breakfasts) "
        "or savoury (mains, sides, soups, salads, savoury baking, snacks)?\n"
        'Reply with JSON only: {"category": "sweet"} or {"category": "savoury"}\n\n'
        f"Recipe: {r['title']}\nIngredients:\n" + "\n".join(r["ingredients"][:25]))
    try:
        c = str(llm(prompt).get("category", "")).strip().lower()
    except Exception as ex:
        print("  Could not classify:", ex)
        return ""
    return c if c in CATS else ""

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
                    "category": classify(raw), "added": str(date.today())})
        (DONE / f"{slug}.json").write_text(json.dumps(raw, indent=2))
        if missing:
            warnings.append((raw["title"], missing))
    for title, missing in warnings:
        print(f"CHECK: '{title}' - these numbers from the original are missing in the rewrite: {missing}")

def cmd_categorise():
    for p in sorted(DONE.glob("*.json")):
        r = json.loads(p.read_text())
        if r.get("category") in CATS:
            continue
        cat = classify(r)
        if cat:
            r["category"] = cat
            p.write_text(json.dumps(r, indent=2))
        print(f"Category for '{r['title']}':", cat or "could not decide - edit the file by hand")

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
    cat = r.get("category", "")
    badge = f'<span class="badge {cat}">{cat.title()}</span>' if cat in CATS else ""
    meta = " · ".join(x for x in [
        f"Prep {r['prep']}" if r.get("prep") else "",
        f"Cook {r['cook']}" if r.get("cook") else "",
        f"Serves {r['yield']}" if r.get("yield") else ""] if x)
    ing = "".join(f"<li>{e(i)}</li>" for i in r["ingredients"])
    steps = "".join(f"<li>{e(s)}</li>" for s in r["steps_rewritten"])
    return (f"<h1>{e(r['title'])}{badge}</h1><p class='intro'>{e(r.get('intro', ''))}</p><p class='meta'>{e(meta)}</p>"
            f"<h2>Ingredients</h2><ul>{ing}</ul><h2>Method</h2><ol>{steps}</ol>"
            f"<p class='src'>Adapted from <a href='{e(r['url'])}'>{e(r['source'])}</a>.</p>")

def cmd_build():
    recipes = [json.loads(p.read_text()) for p in DONE.glob("*.json")]
    recipes.sort(key=lambda r: r["title"].lower())
    for old in SITE.glob("*.html"):
        old.unlink()
    items, counts, uncategorised = [], {"sweet": 0, "savoury": 0}, []
    for r in recipes:
        cat = r.get("category", "")
        if cat in counts:
            counts[cat] += 1
        else:
            uncategorised.append(r["title"])
        (SITE / f"{r['slug']}.html").write_text(page(r["title"], recipe_body(r)), encoding="utf-8")
        search = html.escape((r["title"] + " " + " ".join(r["ingredients"])).lower(), quote=True)
        badge = f'<span class="badge {cat}">{cat.title()}</span>' if cat in counts else ""
        data_c = cat if cat in counts else "other"
        items.append(f'<li data-c="{data_c}" data-s="{search}"><a href="{r["slug"]}.html">{html.escape(r["title"])}</a>'
                     f'{badge}<span>{html.escape(r.get("intro", ""))}</span></li>')
    tabs = (f'<div class="tabs"><button class="on" data-c="all">All ({len(recipes)})</button>'
            f'<button data-c="sweet">Sweet ({counts["sweet"]})</button>'
            f'<button data-c="savoury">Savoury ({counts["savoury"]})</button></div>')
    body = ("<h1>Our recipes</h1><input id='q' placeholder='Search by recipe or ingredient...'>" + tabs +
            f"<ul class='recipes' id='list'>{''.join(items)}</ul>"
            "<p id='empty' style='display:none'>No recipes here yet.</p>")
    (SITE / "index.html").write_text(page(SITE_NAME, body, SEARCH_JS), encoding="utf-8")
    (SITE / ".nojekyll").touch()
    print(f"Built {len(recipes)} recipes: {counts['sweet']} sweet, {counts['savoury']} savoury into {SITE}")
    for t in uncategorised:
        print(f"  No category yet: {t}")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "all"
    if cmd in ("fetch", "all"):
        cmd_fetch()
    if cmd in ("rewrite", "all"):
        cmd_rewrite()
    if cmd in ("categorise", "all"):
        cmd_categorise()
    if cmd in ("build", "all"):
        cmd_build()
