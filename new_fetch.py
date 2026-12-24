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
