import html, json, re, sys, urllib.error, urllib.request
from pathlib import Path

URL = "http://127.0.0.1:8765"
DECK = "Kirjallinen suomen kieli (B1.2-taso) English translation"
MODEL = "Finnish Vocab"
FIELDS = ["Word", "POS", "WordType", "Meaning", "Examples", "Forms", "Notes"]
PENDING = Path("pending.txt")


def invoke(action, **params):
    data = json.dumps({"action": action, "version": 6, "params": params}).encode("utf-8")
    req = urllib.request.Request(URL, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        res = json.loads(resp.read().decode("utf-8"))
    if res.get("error"):
        raise RuntimeError(res["error"])
    return res["result"]


def parse_card(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    sections = re.split(r"(?m)^##\s+(.+?)\s*$", text)
    data = {k: "" for k in FIELDS}
    for i in range(1, len(sections), 2):
        key = sections[i].strip()
        if key in data:
            data[key] = sections[i + 1].strip()
    return data


def to_html(val: str) -> str:
    return html.escape(val, quote=False).replace("\n", "<br>")


def queue(path_str: str):
    existing = PENDING.read_text(encoding="utf-8").splitlines() if PENDING.exists() else []
    if path_str not in existing:
        existing.append(path_str)
        PENDING.write_text("\n".join(existing) + "\n", encoding="utf-8")


def upsert(path_str: str, do_sync: bool = True) -> bool:
    fields = parse_card(Path(path_str))
    word = fields["Word"]
    if not word:
        raise ValueError(f"Missing ## Word in {path_str}")
    try:
        safe_word = word.replace('"', r'\"')
        ids = invoke("findNotes", query=f'deck:"{DECK}" Word:"{safe_word}"')
        if ids:
            info = invoke("notesInfo", notes=[ids[0]])[0]
            old_ex = [x.strip() for x in re.split(r"<br\s*/?>", info["fields"]["Examples"]["value"]) if x.strip()]
            new_ex = [to_html(x.strip()) for x in fields["Examples"].splitlines() if x.strip()]
            merged = old_ex + [x for x in new_ex if x not in old_ex]
            if merged != old_ex:
                invoke("updateNoteFields", note={"id": ids[0], "fields": {"Examples": "<br>".join(merged)}})
                print(f"UPDATED: {word}")
            else:
                print(f"EXISTS: {word} (no new examples)")
        else:
            invoke("addNote", note={
                "deckName": DECK,
                "modelName": MODEL,
                "fields": {k: to_html(v) for k, v in fields.items()},
                "options": {"allowDuplicate": False, "duplicateScope": "deck"},
            })
            print(f"ADDED: {word}")
        if do_sync:
            invoke("sync")
        return True
    except urllib.error.URLError:
        queue(path_str)
        print(f"QUEUED (Anki Desktop offline): {word}")
        return False


def flush():
    if not PENDING.exists():
        print("Nothing pending.")
        return
    lines = [l.strip() for l in PENDING.read_text(encoding="utf-8").splitlines() if l.strip()]
    remaining, synced_any = [], False
    for p in lines:
        if upsert(p, do_sync=False):
            synced_any = True
        else:
            remaining.append(p)
    if synced_any:
        invoke("sync")
    PENDING.write_text(("\n".join(remaining) + "\n") if remaining else "", encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "upsert" and len(sys.argv) == 3:
        upsert(sys.argv[2])
    elif cmd == "flush":
        flush()
    else:
        print("Usage: python anki_sync.py upsert <card.md> | flush")