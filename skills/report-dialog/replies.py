#!/usr/bin/env python3
"""Adds Claude's replies to a report.html's #note-replies {id: [{re, q, text, textEn, ts}]}; re = the ts of the user
message answered, q = its text.

Usage: replies.py REPORT.html REPLIES THREAD.json
       replies.py REPORT.html --take THREAD.json
       replies.py --store DIALOG.json REPLIES [--interim]
       replies.py --store DIALOG.json --take
REPLIES: a .json or a .py defining R, {key: [ru, en]}. A key "id" answers the item's newest unanswered message;
"id@ts" rewords the reply to that exact message in place, keeping its ts and so its read mark.
THREAD.json: the user's messages as read from the page, {id: [{text, ts}]}.
--interim: the replies don't close their messages, which stay in work until a plain reply to them.
--take marks THREAD's unanswered messages taken in #note-taken instead; not with --store, where the server does it.
--store works on server.py's DIALOG.json {thread, replies, taken, read, prefs} instead of the page; THREAD is its thread
minus the messages still being typed.
"""
import fcntl, json, os, re, runpy, sys, time
from contextlib import contextmanager
from pathlib import Path

REPLIES = r'(<script type="application/json" id="note-replies">)(.*?)(</script>)'
TAKEN = r'(<script type="application/json" id="note-taken">)(.*?)(</script>)'


def load_replies(path: Path):
    return json.loads(path.read_text()) if path.suffix == ".json" else runpy.run_path(str(path))["R"]


def as_lists(d):
    return {k: v if isinstance(v, list) else [v] for k, v in d.items()}


def inline(h, pattern):
    return json.loads(re.search(pattern, h, re.S)[2])


def put(h, pattern, data):
    text = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    h, n = re.subn(pattern, lambda m: m[1] + text + m[3], h, flags=re.S)
    assert n == 1, f"no single {pattern[:60]} in the page"
    return h


def answered(rs):
    return {r["re"] for r in rs if not r.get("interim")}


def take(replies, taken, notes):
    for k, msgs in notes.items():
        answered_ = answered(replies.get(k, []))
        have = {t["ts"] for t in taken.get(k, [])}
        taken.setdefault(k, []).extend({"ts": m["ts"], "q": m["text"]} for m in msgs if m["ts"] not in answered_ | have)
        if not taken[k]:
            del taken[k]
    return taken


def reply(replies, notes, R, now, interim=False):
    if unknown := {k.partition("@")[0] for k in R} - set(notes) - set(replies):
        sys.exit(f"replies.py: no messages of {sorted(unknown)} in the thread")
    for key, (ru, en) in R.items():
        k, _, ts = key.partition("@")
        old = [r for r in replies.get(k, []) if ts and r["re"] == int(ts)]
        if old:
            old[-1].update(text=ru, textEn=en)
            continue
        done = answered(replies.get(k, []))
        pending = [m for m in notes.get(k, []) if m["ts"] not in done]
        if not pending or ts:
            # a reply with nowhere to go would be lost unseen
            sys.exit(f"replies.py: {key}: " + (f"no reply to the message {ts} to reword" if ts else
                     "no unanswered message; reword an earlier reply with id@<its message ts>"))
        replies.setdefault(k, []).append({"re": pending[-1]["ts"], "text": ru, "textEn": en, "ts": now} | ({"interim": True} if interim else {}))
    for k, rs in replies.items():
        texts = {n["ts"]: n["text"] for n in notes.get(k, [])}
        for r in rs:
            if r["re"] in texts:
                r["q"] = texts[r["re"]]
    return replies


def own_text(st, k, m):
    """A message's text without an answered or taken q it starts with."""
    qs = [r.get("q") for r in st["replies"].get(k, []) + st["taken"].get(k, [])]
    q = max((q for q in qs if q and m["text"].startswith(q)), key=len, default="")
    return m["text"][len(q):].strip() if q else m["text"]


def pending(st, k):
    """The item's last message while the user may still edit it: unsent and newer than any reply or take."""
    msgs = st["thread"].get(k)
    if not msgs:
        return None
    last, fixed = msgs[-1], max([r["ts"] for r in st["replies"].get(k, []) + st["taken"].get(k, [])], default=0)
    return last if not last.get("sent") and last["ts"] > fixed and own_text(st, k, last).strip() else None


def read_store(path):
    try:
        st = json.loads(Path(path).read_text())
    except FileNotFoundError:
        st = {}
    for key in ("thread", "replies", "taken", "read", "prefs"):
        st.setdefault(key, {})
    return st


@contextmanager
def store(path):
    """Read-modify-write of server.py's store under a lock shared with it."""
    path = Path(path)
    with open(path.with_name(path.name + ".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        st = read_store(path)
        yield st
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1))
        os.replace(tmp, path)


def main():
    args = [a for a in sys.argv[1:] if a not in ("--take", "--store", "--interim")]
    is_take, is_store = "--take" in sys.argv, "--store" in sys.argv
    if len(args) != 1 + (not is_take) + (not is_store):
        sys.exit(__doc__)
    now = int(time.time() * 1000)
    if is_store:
        with store(args[0]) as st:
            notes = {k: [m for m in msgs if m is not pending(st, k)] for k, msgs in st["thread"].items()}
            if is_take:
                sys.exit("replies.py: the server takes a message once the owner's transcript shows it, no --take with --store")
            else:
                reply(st["replies"], notes, load_replies(Path(args[1])), now, "--interim" in sys.argv)
        return
    page = Path(args[0])
    notes = as_lists(json.loads(Path(args[-1]).read_text()))
    h = page.read_text()
    replies, taken = as_lists(inline(h, REPLIES)), inline(h, TAKEN)
    if is_take:
        h = put(h, TAKEN, take(replies, taken, notes))
    else:
        h = put(h, REPLIES, reply(replies, notes, load_replies(Path(args[1])), now, "--interim" in sys.argv))
    page.write_text(h)


if __name__ == "__main__":
    main()
