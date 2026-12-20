#!/usr/bin/env python3
"""Serves report.html pages with their dialogs kept on the server, one data dir per report.

Usage: server.py [--sites DIR] serve [--port 8790] [--host 0.0.0.0]
       server.py [--sites DIR] add NAME --path URL_PATH --report REPORT.html --data DATA_DIR [--root DIR] [--mount NAME=DIR ...]
       server.py [--sites DIR] remove NAME
       server.py [--sites DIR] connect SITE [--via claude|herdr] [--pane ID] [--session ID] [--name NAME] [--pid PID]
       server.py [--sites DIR] disconnect SITE
       server.py [--sites DIR] watch SITE [--session ID]
A site is SITES/NAME.json {path, report, data, root, mounts}, picked up by a running server on its next request; / lists the
sites with their dialogs' states (GET /api/sites). A site's page is
at URL_PATH, files under root (default: the report's dir) at URL_PATH/f/..., a mount's at URL_PATH/f/NAME/..., the API
at URL_PATH/api/:
  GET  state -> {thread, replies, taken, read, prefs}, the contents of DATA/dialog.json
  POST sync {messages: {id: {text, ts} | null}, read: {id: ts | null}, prefs: {key: JSON | null}, send: bool} -> state
       upserts the items' pending messages (null drops one), read marks and the page's shared settings (e.g. the
       order of its panes); with send, marks every pending message
       sent and appends one line per message to DATA/events.jsonl. A message already sent is never changed again.
  POST import {thread, read} -> state: merges a page's localStorage, never overwriting entries the server has.
  GET  owner -> {session_id, name, pid, since, via, pane, alive, working, typing} | null: the agent session the site's
       messages go to; working: herdr shows its agent working.
SITE is a site's NAME or URL_PATH. connect makes the calling session (default: $CLAUDE_CODE_SESSION_ID, $CLAUDE_PID,
$HERDR_PANE_ID) the owner in DATA/owner.json and prints the backlog, sent messages not yet taken or answered, as
events.jsonl lines. Then new messages reach it:
  --via herdr:  (default in a herdr pane) the server types them into the owner's herdr pane with `herdr agent prompt`
                at once, even mid-turn;
  --via claude: watch blocks until the owner has messages not yet printed, prints them and exits, or exits 3 once
                another session owns SITE.
Messages printed or typed are marked delivered, and taken once the owner's Claude Code transcript shows its model got
them: printed ones, when the model reads that output.
"""
import argparse, json, os, posixpath, re, shutil, subprocess, sys, threading, time, urllib.parse
from datetime import datetime
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from replies import REPLIES, TAKEN, answered, as_lists, inline, own_text, pending, put, read_store, store, take

SITES = Path.home() / ".config/report-dialog/sites"
MAX_BODY, MAX_ID, MAX_TEXT, MAX_IDS, MAX_MSGS = 2 << 20, 300, 20000, 5000, 500
LINK = re.compile(r'\b(href|src)=("|&quot;)(.*?)\2')
TYPES = {".md": "text/plain", ".py": "text/plain", ".nut": "text/plain", ".txt": "text/plain", ".log": "text/plain",
         ".json": "application/json", ".html": "text/html", ".css": "text/css", ".js": "text/javascript",
         ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".webp": "image/webp"}


class Bad(Exception):
    pass


def check(ok, what):
    if not ok:
        raise Bad("bad " + what)


def check_id(k):
    check(isinstance(k, str) and 0 < len(k) <= MAX_ID, "id")
    return k


def check_ts(ts):
    check(isinstance(ts, int) and not isinstance(ts, bool) and ts > 0, "ts")
    return ts


def check_text(t):
    check(isinstance(t, str) and len(t) <= MAX_TEXT, "text")
    return t


def check_map(d):
    check(isinstance(d, dict) and len(d) <= MAX_IDS, "map")
    return d


class Site:
    def __init__(self, conf):
        self.report, self.root = Path(conf["report"]).resolve(), Path(conf.get("root") or Path(conf["report"]).parent).resolve()
        self.path, self.data = "/" + conf["path"].strip("/"), Path(conf["data"])
        self.db, self.events, self.owner_file = self.data / "dialog.json", self.data / "events.jsonl", self.data / "owner.json"
        self.base = self.report.parent.relative_to(self.root).as_posix()
        self.mounts = {k: Path(v).resolve() for k, v in conf.get("mounts", {}).items()}
        self.data.mkdir(parents=True, exist_ok=True)
        if not self.db.exists():
            h = self.report.read_text()
            with store(self.db) as st:
                st["replies"], st["taken"] = as_lists(inline(h, REPLIES)), inline(h, TAKEN)

    def page(self):
        st = read_store(self.db)
        h = put(put(self.report.read_text(), REPLIES, st["replies"]), TAKEN, st["taken"])
        h = LINK.sub(self.link, h)
        # status chips and the cards' lines and bars come from one place for every report
        cards = (Path(__file__).parent / "cards.html").read_text()
        return h.replace("<head>", f'<head>\n<meta name="dialog-api" content="{self.path}/api">\n{cards}', 1)

    def link(self, m):
        """Points a link relative to the report at its file under root."""
        url = m[3]
        if not url or url.startswith(("#", "/")) or re.match(r"[a-zA-Z][\w+.-]*:", url):
            return m[0]
        path, rest = re.match(r"([^?#]*)(.*)", url).groups()
        target = posixpath.normpath(posixpath.join(self.base, path))
        if target.startswith("..") or target == ".":
            return m[0]
        return f"{m[1]}={m[2]}{self.path}/f/{urllib.parse.quote(target)}{rest}{m[2]}"

    def summary(self):
        """The index's line: title, items per thread state as the page counts them, last activity."""
        st = read_store(self.db)
        m = re.search(r"<title([^>]*)>(.*?)</title>", self.report.read_text(), re.S)
        counts = dict.fromkeys(["new", "sent", "taken", "unread", "read"], 0)
        last = 0
        for k in set(st["thread"]) | set(st["replies"]) | set(st["taken"]):
            msgs, replies = st["thread"].get(k, []), st["replies"].get(k, [])
            done = answered(replies)
            r = max((x["ts"] for x in replies if not x.get("interim")), default=0)
            t = max((x["ts"] for x in st["taken"].get(k, []) if x["ts"] not in done), default=0)
            sent = max((x["ts"] for x in msgs if x.get("sent") and x["ts"] not in done), default=0)
            last = max([last, r, t] + [x["ts"] for x in msgs])
            if pending(st, k):
                counts["new"] += 1
            elif sent > max(r, t):
                counts["sent"] += 1
            elif t > r:
                counts["taken"] += 1
            elif r:
                counts["read" if st["read"].get(k) == r else "unread"] += 1
            elif msgs:
                counts["new"] += 1
        return {"path": self.path, "title": m and unescape(m[2].strip()) or self.path,
                "titleEn": m and (en := re.search(r'data-en="([^"]*)"', m[1])) and unescape(en[1]) or None, "counts": counts, "last": last,
                "owner": self.owner()}

    def owner(self):
        try:
            o = json.loads(self.owner_file.read_text())
        except FileNotFoundError:
            return None
        if o.get("via") == "herdr":
            agent = herdr_agent(o)
            o["alive"], o["working"] = bool(agent), bool(agent) and agent.get("agent_status") == "working"
            o["typing"] = getattr(self, "typing", False)
            return o
        try:  # a reused pid runs something else
            o["alive"] = b"claude" in Path(f"/proc/{int(o['pid'])}/cmdline").read_bytes()
        except (OSError, TypeError, ValueError, KeyError):
            o["alive"] = False
        return o

    def deliver(self):
        """Types the herdr owner's undelivered messages into its pane, even mid-turn: Claude Code queues it."""
        o = self.owner()
        if not o:
            return
        self.see(o["session_id"])
        if o.get("working"):
            self.mark_working()
        if o.get("via") != "herdr":
            return
        if not (events := self.backlog(read_store(self.db), fresh=True)):
            return
        agent = herdr_agent(o)
        self.typing = bool(agent) and not input_empty(o, agent)
        if not agent or self.typing:
            return
        text = "\n".join([heading(self.path, self.db)] + [json.dumps(e, ensure_ascii=False) for e in events])
        if herdr(o, "agent", "prompt", agent["pane_id"], text) is not None:
            sent = {(e["id"], e["ts"]) for e in events}
            with store(self.db) as st:
                for k, msgs in st["thread"].items():
                    for m in msgs:
                        if (k, m["ts"]) in sent:
                            m["delivered"] = True

    def mark_working(self):
        """Taken messages still unanswered stay «в работе» from the owner's first working moment until the reply."""
        st = read_store(self.db)
        if not any(not t.get("working") and t["ts"] not in answered(st["replies"].get(k, []))
                   for k, ts in st["taken"].items() for t in ts):
            return
        with store(self.db) as st:
            for k, ts in st["taken"].items():
                done = answered(st["replies"].get(k, []))
                for t in ts:
                    if t["ts"] not in done:
                        t["working"] = True

    def see(self, sid):
        """Takes the messages the session's transcript shows its model got, reading on from the last look."""
        path, pos = getattr(self, "log", (None, 0))
        if not path or path.stem != sid:
            path, pos = next(Path.home().glob(f".claude*/projects/*/{sid}.jsonl"), None), 0
            if not path:
                return
        with open(path, "rb") as f:
            f.seek(pos)
            chunk = f.read()
        chunk = chunk[:chunk.rfind(b"\n") + 1]  # строка, которую ещё дописывают, — в следующий раз
        self.log = (path, pos + len(chunk))
        if got := seen(chunk.decode().splitlines(), self.path):
            with store(self.db) as st:
                take(st["replies"], st["taken"], {k: [m for m in msgs if m.get("sent") and (k, m["ts"]) in got]
                                                  for k, msgs in st["thread"].items()})

    @staticmethod
    def backlog(st, fresh=False):
        """Marks delivered and returns as events the sent messages not yet taken or answered; fresh: only undelivered."""
        out = []
        for k, msgs in st["thread"].items():
            done = answered(st["replies"].get(k, [])) | {t["ts"] for t in st["taken"].get(k, [])}
            for m in msgs:
                if m.get("sent") and m["ts"] not in done and not (fresh and m.get("delivered")):
                    m["delivered"] = True
                    out.append({"type": "sent", "id": k, "ts": m["ts"], "text": own_text(st, k, m)})
        return sorted(out, key=lambda e: e["ts"])

    def file(self, rel):
        if any(not p or p.startswith(".") for p in rel.split("/")):
            return None
        head, _, tail = rel.partition("/")
        base, rel = (self.mounts[head], tail) if head in self.mounts else (self.root, rel)
        f = (base / rel).resolve()
        return f if f.is_relative_to(base) and f.is_file() else None

    @staticmethod
    def upsert(st, k, msg):
        msgs, p = st["thread"].setdefault(k, []), pending(st, k)
        if msg is None:
            if p:
                msgs.remove(p)
        else:
            check(isinstance(msg, dict), "message")
            text, ts = check_text(msg.get("text")), check_ts(msg.get("ts"))
            if any(m["ts"] == ts and m is not p for m in msgs):
                pass  # fixed already: sent, taken or answered
            elif not text.strip():
                if p:
                    msgs.remove(p)
            elif p:
                p.update(text=text, ts=ts)
            else:
                msgs.append({"text": text, "ts": ts})
        if not msgs:
            del st["thread"][k]

    def sync(self, st, body):
        for k, msg in check_map(body.get("messages", {})).items():
            self.upsert(st, check_id(k), msg)
        for k, ts in check_map(body.get("read", {})).items():
            if ts is None:
                st["read"].pop(check_id(k), None)
            else:
                st["read"][check_id(k)] = check_ts(ts)
        for k, v in check_map(body.get("prefs", {})).items():
            check(len(json.dumps(v)) <= MAX_TEXT, "pref")
            if v is None:
                st["prefs"].pop(check_id(k), None)
            else:
                st["prefs"][check_id(k)] = v
        if body.get("send"):
            at = datetime.now().astimezone().isoformat(timespec="seconds")
            lines = []
            for k in st["thread"]:
                if p := pending(st, k):
                    p["sent"] = True
                    lines.append(json.dumps({"type": "sent", "id": k, "ts": p["ts"], "text": own_text(st, k, p), "at": at},
                                            ensure_ascii=False) + "\n")
            with open(self.events, "a") as f:
                f.write("".join(lines))

    def import_(self, st, body):
        for k, msgs in check_map(body.get("thread", {})).items():
            check(isinstance(msgs, list) and len(msgs) <= MAX_MSGS, "thread")
            clean = [{"text": check_text(m.get("text")), "ts": check_ts(m.get("ts"))} for m in msgs if isinstance(m, dict)]
            if clean and check_id(k) not in st["thread"]:
                st["thread"][k] = clean
        for k, ts in check_map(body.get("read", {})).items():
            if check_id(k) not in st["read"]:
                st["read"][k] = check_ts(ts)


class Sites:
    """The sites of a dir, reloaded when its files change."""

    def __init__(self, dir):
        self.dir, self.sig, self.by_path = Path(dir), None, {}

    def get(self):
        files = sorted(self.dir.glob("*.json"))
        sig = [(f, f.stat().st_mtime_ns) for f in files]
        if sig != self.sig:
            by_path = {}
            for f in files:
                try:
                    site = Site(json.loads(f.read_text()))
                    by_path[site.path] = site
                except Exception as e:
                    print(f"{f}: {e!r}", file=sys.stderr)
            self.sig, self.by_path = sig, by_path
        return self.by_path


def handler(sites):
    class H(BaseHTTPRequestHandler):
        def reply(self, code, body=b"", ctype="text/plain", headers=()):
            self.send_response(code)
            text = ctype.startswith("text") or ctype == "application/json"
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if text else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for h in headers:
                self.send_header(*h)
            self.end_headers()
            self.wfile.write(body)

        def route(self):
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            for p, site in sorted(sites.get().items(), key=lambda s: -len(s[0])):  # /a/b внутри /a — свой сайт
                if path == p or path.startswith(p + "/"):
                    return site, path[len(p):]
            return None, path

        def state(self, site):
            self.reply(200, json.dumps(read_store(site.db), ensure_ascii=False).encode(), "application/json")

        def do_GET(self):
            site, rest = self.route()
            if not site:
                if rest == "/":
                    return self.reply(200, (Path(__file__).parent / "index.html").read_bytes(), "text/html")
                if rest == "/api/sites":
                    found = [s.summary() for _, s in sorted(sites.get().items())]
                    return self.reply(200, json.dumps(found, ensure_ascii=False).encode(), "application/json")
                return self.reply(404, b"not found")
            if rest == "/":
                return self.reply(302, headers=[("Location", site.path)])
            if rest == "":
                return self.reply(200, site.page().encode(), "text/html")
            if rest == "/api/state":
                return self.state(site)
            if rest == "/api/owner":
                return self.reply(200, json.dumps(site.owner(), ensure_ascii=False).encode(), "application/json")
            if rest.startswith("/f/") and (f := site.file(rest[3:])):
                return self.reply(200, f.read_bytes(), TYPES.get(f.suffix.lower(), "application/octet-stream"))
            self.reply(404, b"not found")

        def do_POST(self):
            site, rest = self.route()
            action = site and {"/api/sync": site.sync, "/api/import": site.import_}.get(rest)
            if not action:
                return self.reply(404, b"not found")
            size = int(self.headers.get("Content-Length") or 0)
            if size > MAX_BODY:
                return self.reply(413, b"too large")
            try:
                body = json.loads(self.rfile.read(size) or b"{}")
                check(isinstance(body, dict), "body")
                with store(site.db) as st:
                    action(st, body)
            except (Bad, ValueError) as e:
                return self.reply(400, str(e).encode())
            self.state(site)

        def log_message(self, fmt, *args):
            if not self.path.endswith(("/api/state", "/api/sites")):
                super().log_message(fmt, *args)

    return H


def herdr(o, *args):
    """A herdr CLI call's result, None on failure."""
    h = o.get("herdr") or {}
    env = {**os.environ, **({"HERDR_SOCKET_PATH": h["socket"]} if h.get("socket") else {})}
    try:
        r = subprocess.run([h.get("bin") or "herdr", *args], capture_output=True, text=True, timeout=30, env=env)
        return json.loads(r.stdout)["result"] if r.returncode == 0 else None
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return None


ANSI, DIM = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]"), re.compile(r"\x1b\[2m.*?(?=\x1b\[(?:0|22)?m|$)")


def input_empty(o, agent):
    """Whether nobody is typing in the agent's input, so a prompt is not glued to their half-written line: Claude
    Code's box is the lines from the last `❯` to the next rule, its placeholder suggestion dim. Other agents: True."""
    if agent.get("agent") != "claude":
        return True
    h = o.get("herdr") or {}
    env = {**os.environ, **({"HERDR_SOCKET_PATH": h["socket"]} if h.get("socket") else {})}
    try:
        screen = subprocess.run([h.get("bin") or "herdr", "pane", "read", agent["pane_id"], "--source", "visible", "--ansi"],
                                capture_output=True, text=True, timeout=30, env=env).stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return False
    return typed_text(screen) == ""


def typed_text(screen):
    """What is typed in Claude Code's input box on the screen, its dim placeholder aside; None without the box."""
    plain = [ANSI.sub("", DIM.sub("", l)) for l in screen]
    starts = [i for i, l in enumerate(plain) if l.lstrip().startswith("❯")]
    # список субагентов под полем тоже начинается с ❯; поле — та, что сразу под чертой рамки
    boxed = [i for i in starts if i and plain[i - 1].strip().startswith("─")]
    at = max(boxed or starts, default=None)
    if at is None:
        return None
    box = []
    for line in plain[at:]:
        if line.strip().startswith("─"):
            break
        box.append(line.strip())
    return " ".join(box).removeprefix("❯").strip()


def heading(path, db):
    return f"New messages on {path} (report-dialog, reply with replies.py --store {db}):"


def seen(lines, path):
    """(id, ts) of the messages for the site at path that Claude Code transcript lines show its model got: typed in as
    a user turn or, mid-turn, a queued_command attachment (a queue-operation only queues it), or printed by connect or
    watch into a tool result the model read."""
    head, out = f"New messages on {path} (", set()
    for line in lines:
        if head not in line:
            continue
        r = json.loads(line)
        if r.get("type") == "user":
            c = r["message"]["content"]
            text = c if isinstance(c, str) else "".join(
                b.get("text", "") if b.get("type") == "text" else tool_text(b) if b.get("type") == "tool_result" else ""
                for b in c)
        elif r.get("type") == "attachment" and r["attachment"].get("type") == "queued_command":
            text = r["attachment"]["prompt"]
        else:
            continue
        if head in text:
            for event in text[text.index(head):].splitlines()[1:]:
                try:
                    e = json.loads(event)
                except ValueError:
                    continue
                if isinstance(e, dict) and e.get("type") == "sent":
                    out.add((e["id"], e["ts"]))
    return out


def herdr_agent(o):
    """The owner's agent: found by its session wherever its pane moved, else the agent in its pane."""
    agents = (herdr(o, "agent", "list") or {}).get("agents", [])
    return (next((a for a in agents if (a.get("agent_session") or {}).get("value") == o["session_id"]), None)
            or next((a for a in agents if a["pane_id"] == o.get("pane")), None))


def deliver_loop(sites):
    while True:
        for site in list(sites.get().values()):
            try:
                site.deliver()
            except Exception as e:
                print(f"{site.path}: delivery failed: {e!r}", file=sys.stderr)
        time.sleep(2)


def find_site(sites, slug):
    for f in sorted(sites.glob("*.json")):
        conf = json.loads(f.read_text())
        if slug.strip("/") in (f.stem, conf["path"].strip("/")):
            return Site(conf)
    sys.exit(f"no site {slug} in {sites}")


def session_name(sid):
    try:
        out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=30).stdout
        return next((s.get("name") for s in json.loads(out) if s.get("sessionId") == sid), None)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def tool_text(block):
    c = block.get("content")
    return c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c or [] if b.get("type") == "text")


def print_events(site, events):
    # заголовок — как у набранных в панель: по нему see() находит в транскрипте, что модель их прочла
    if events:
        print("\n".join([heading(site.path, site.db)] + [json.dumps(e, ensure_ascii=False) for e in events]), flush=True)


def ensure_serving(sites, port=8790):
    """A listening session needs the server: started unless it runs, detached from the caller."""
    import socket
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", port)) == 0:
            return
    log = Path("~/.cache/report-dialog/server.log").expanduser()
    log.parent.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([sys.executable, __file__, "--sites", str(sites), "serve", "--port", str(port)],
                     stdout=log.open("a"), stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)


def connect(site, sid, name, pid, via, pane):
    if (o := site.owner()) and o["alive"] and o["session_id"] != sid and not (pane and o.get("pane") == pane):
        sys.exit(f"{site.path} is connected to {o['name'] or o['session_id']} (pane {o.get('pane')}), "
                 "a page has one session")
    since = datetime.now().astimezone().isoformat(timespec="seconds")
    owner = {"session_id": sid, "name": name, "pid": pid, "since": since, "via": via}
    if via == "herdr":
        owner.update(pane=pane, herdr={"bin": os.environ.get("HERDR_BIN_PATH") or shutil.which("herdr"),
                                       "socket": os.environ.get("HERDR_SOCKET_PATH")})
        if not (agent := herdr_agent(owner)):
            sys.exit(f"no herdr agent in pane {pane}")
        owner["name"] = name or agent.get("name")
    owner["name"] = owner["name"] or session_name(sid)
    tmp = site.owner_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(owner, ensure_ascii=False, indent=1) + "\n")
    os.replace(tmp, site.owner_file)
    with store(site.db) as st:
        events = site.backlog(st)
    print(f"{site.path} connected to {owner['name'] or sid}, {len(events)} queued", file=sys.stderr)
    print_events(site, events)


def watch(site, sid):
    while True:
        o = site.owner()
        if not o or o["session_id"] != sid:
            print(f"{site.path} is connected to {o and (o['name'] or o['session_id']) or 'no session'} now, stopped watching")
            sys.exit(3)
        if Site.backlog(read_store(site.db), fresh=True):
            with store(site.db) as st:
                events = site.backlog(st, fresh=True)
            if events:
                return print_events(site, events)
        time.sleep(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sites", type=Path, default=SITES)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--port", type=int, default=8790)
    s.add_argument("--host", default="0.0.0.0")
    s = sub.add_parser("add")
    s.add_argument("name")
    s.add_argument("--path", required=True)
    s.add_argument("--report", required=True, type=Path)
    s.add_argument("--data", required=True, type=Path)
    s.add_argument("--root", type=Path, help="dir whose files the report's relative links may open")
    s.add_argument("--mount", action="append", default=[], metavar="NAME=DIR", help="DIR's files at URL_PATH/f/NAME/...")
    s = sub.add_parser("remove")
    s.add_argument("name")
    s = sub.add_parser("connect")
    s.add_argument("site")
    s.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    s.add_argument("--name")
    s.add_argument("--pid", type=int, default=os.environ.get("CLAUDE_PID"))
    s.add_argument("--via", choices=["claude", "herdr"], default="herdr" if os.environ.get("HERDR_PANE_ID") else "claude")
    s.add_argument("--pane", default=os.environ.get("HERDR_PANE_ID"))
    s = sub.add_parser("disconnect")
    s.add_argument("site")
    s = sub.add_parser("watch")
    s.add_argument("site")
    s.add_argument("--session", default=os.environ.get("CLAUDE_CODE_SESSION_ID"))
    a = ap.parse_args()
    if a.cmd == "connect" and a.via == "herdr":
        if not a.pane:
            sys.exit("no --pane and no $HERDR_PANE_ID")
        if a.pane != os.environ.get("HERDR_PANE_ID"):  # чужая панель: сессия — её агента, а не вызывающего
            agent = herdr_agent({"session_id": a.pane, "pane": a.pane}) or {}
            a.session, a.pid = (agent.get("agent_session") or {}).get("value") or a.pane, None
        a.session = a.session or a.pane
    if a.cmd in ("connect", "watch") and not a.session:
        sys.exit("no --session and no $CLAUDE_CODE_SESSION_ID")

    if a.cmd == "serve":
        a.sites.mkdir(parents=True, exist_ok=True)
        sites = Sites(a.sites)
        threading.Thread(target=deliver_loop, args=(sites,), daemon=True).start()
        srv = ThreadingHTTPServer((a.host, a.port), handler(sites))
        print(f"serving {a.sites} at http://{a.host}:{a.port}/", flush=True)
        srv.serve_forever()
    elif a.cmd == "add":
        conf = {"path": "/" + a.path.strip("/"), "report": str(a.report.resolve()), "data": str(a.data.resolve()),
                "root": str((a.root or a.report.parent).resolve()),
                "mounts": {n: str(Path(d).expanduser().resolve()) for n, d in (m.split("=", 1) for m in a.mount)}}
        Site(conf)  # fails here rather than in the server
        a.sites.mkdir(parents=True, exist_ok=True)
        (a.sites / f"{a.name}.json").write_text(json.dumps(conf, indent=1) + "\n")
    elif a.cmd == "remove":
        (a.sites / f"{a.name}.json").unlink(missing_ok=True)
    elif a.cmd == "connect":
        connect(find_site(a.sites, a.site), a.session, a.name, a.pid, a.via, a.pane)
        ensure_serving(a.sites)
    elif a.cmd == "disconnect":
        find_site(a.sites, a.site).owner_file.unlink(missing_ok=True)
    else:
        watch(find_site(a.sites, a.site), a.session)


if __name__ == "__main__":
    main()
