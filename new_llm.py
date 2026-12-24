def llm(prompt):
    last = ""
    for attempt in range(3):
        body = json.dumps({
            "model": MODEL, "temperature": 0.2, "max_tokens": 8000,
            "messages": [
                {"role": "system", "content": "You are a careful recipe editor. Reply with a single JSON object and nothing else. No explanations and no code fences."},
                {"role": "user", "content": prompt},
            ]}).encode()
        req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=900) as r:
            choice = json.load(r)["choices"][0]
        msg = choice["message"]
        last = (msg.get("content") or "").strip()
        text = re.sub(r"<think>.*?</think>", "", last, flags=re.S)
        a, b = text.find("{"), text.rfind("}")
        if a != -1 and b > a:
            try:
                return json.loads(text[a:b + 1])
            except Exception:
                pass
        print("  Reply was not valid JSON (attempt %d, finish reason: %s)." % (attempt + 1, choice.get("finish_reason")))
        print("  Start of reply: %r" % last[:200])
    raise ValueError("the model did not return JSON")
