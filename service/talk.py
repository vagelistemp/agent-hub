"""Approvals answered in the chat. When nobody is at the Mac, the hub ends the reply with the question and the job waits;
the next message in that same chat answers it, and the job's output goes on in the new reply. The menu bar works all the time."""
import unicodedata
from core import *
import core

AWAY, GRACE, ANYWAY = (float(x) for x in os.environ.get("HUB_AWAY", "90,15,180").split(","))   # idle seconds that count as away; how long the menu bar goes first; ask in the chat after this long even so
ROOM = 2500   # a longer command is not shown whole in the chat, so it cannot be approved there
YES = r"yes|y|yeah|yep|yes please|ok|okay|allow|allow it|approve|approved|go ahead|ναι|nai|οκ"
SESSION = r"yes for (?:this|the) session|yes for this chat|allow for (?:this|the) session|always|yes always"
NO = r"no|n|nope|no thanks|deny|denied|don'?t|do not|not allowed|όχι|οχι|oxi"
STOP = r"stop|cancel|stop it|cancel it"
GO_ON = r"continue|go on|\?|status|and\?|hello|hi"

def heard(text):
    """What a reply means: (yes|session|no|stop|go_on|other, code). Only a whole, clear answer counts."""
    t = " ".join(str(text).strip().lower().replace("’", "'").replace(",", " ").replace("*", "").split()).rstrip(".! ")
    m = re.fullmatch(r"(.*?)\s*(\d{3})", t); code = m.group(2) if m else ""; t = m.group(1) if m else t
    for name, words in (("yes", YES), ("session", SESSION), ("no", NO), ("stop", STOP), ("go_on", GO_ON)):
        if re.fullmatch(words, t): return name, code
    return "other", code

def idle():
    """Seconds since somebody touched this Mac's keyboard or mouse."""
    if "HUB_IDLE" in os.environ: return float(os.environ["HUB_IDLE"])
    try: return int(re.search(r'"HIDIdleTime" = (\d+)', subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-r", "-d", "1"], capture_output=True, text=True, timeout=5).stdout).group(1)) / 1e9
    except (OSError, subprocess.SubprocessError, AttributeError): return 0

def shown(text):
    """Text from a program, made safe to show: nothing invisible, nothing that reverses the reading direction."""
    return "".join(c if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Co", "Cn", "Cs", "Zl", "Zp") else f"\\u{ord(c):04x}" for c in text)

class Talk:
    """Where one running job's output goes: the reply Hermes is showing now, or a buffer while the chat waits for an answer."""
    all, lock = {}, threading.RLock()
    def __init__(s, key, turn, ms, last):
        s.key, s.turn, s.ms, s.last, s.job, s.parked, s.buf, s.over, s.mute, s.ask, s.code, s.away, s.whole = key, turn, ms, last, None, False, [], False, False, None, "", False, True
        with s.lock: s.all[key] = s
    def emit(s, kind, text):
        with s.lock:
            if s.mute: return
            if s.parked: s.buf.append((kind, text)); return
            s.turn.emit(kind, text)
    def finish(s, error=None):
        with s.lock:
            s.over = True
            if not s.parked: s.turn.finish(error)
    def drop(s):
        """A new message takes over: this job may not write into the chat any more."""
        with s.lock:
            s.mute = True
            if not s.turn.done: s.turn.finish()
    def move(s, turn, ms, last):
        """The chat goes on in a new reply. The old one ends first, so its closing connection does not stop the job."""
        with s.lock:
            old, s.turn, s.ms, s.last = s.turn, turn, ms, last; turn.job = s.job
            if not old.done: old.finish()
            s.parked, buf, s.buf = False, s.buf, []
            for k, t in buf: turn.emit(k, t)
            if s.over: turn.finish()
    def waiting(s): return [a for a in approvals.list() if a.get("chat") == s.key and not a["answer"]]
    def question(s, a, before=""):
        """Ask in the chat and end the reply; the job keeps waiting."""
        with s.lock:
            if s.parked or s.over or s.mute: return
            kind, title, d = a["kind"], " ".join(shown(a["title"]).replace("`", "'").replace("*", "").split())[:300], a["detail"]
            if title.startswith("use the app "): d = d.split("\n\n{")[0]
            s.whole = len(d) <= ROOM; d = shown(d[:ROOM]); fence = "`" * max(3, max([len(x) for x in re.findall("`+", d)] or [0]) + 1)
            s.code = f"{secrets.randbelow(900) + 100}" if a["danger"] else ""
            q = f"\n\n{before}**{a['name']} asks: {title}**\nFolder: `{shown(a['cwd']).replace('`', chr(39))}`\n\n{fence}\n{d}\n{fence}\n\n"
            if a["danger"]: q += "**Careful:** this can delete or publish something, or change this Mac.\n\n"
            if not s.whole: q += "This is too long to show here in full, so it can only be allowed in the Mac's menu bar. Reply **no** to refuse it."
            elif s.code: q += f"Reply **yes {s.code}** to allow it, or **no**."
            else: q += "Reply **yes**, **yes for this session**, or **no**."
            q += " Any other message stops this job and allows nothing."
            s.turn.emit("text", q); s.ask, s.parked = a["id"], True; core.approvals.keep(a["id"]); s.turn.finish()
    def reply(s, turn, ms, text, before):
        """A message arrived while this job lives. True when it was an answer and `turn` now carries the job."""
        what, code = heard(text); left = s.waiting(); a = next((x for x in left if x["id"] == s.ask), None)
        if before.strip()[:1500] != s.last.strip()[:1500] or what == "other": return False   # not a reply to what this chat shows
        if s.parked and not a and (s.over or what != "stop"):   # answered in the menu bar meanwhile, or it waited too long
            s.move(turn, ms, text); s.away = True
            if left: s.question(left[0], "That question was already settled. The next one:\n\n")
            return True
        if what == "stop" and s.job and not s.over: s.move(turn, ms, text); s.job.stop(); return True
        if not s.parked:   # said while the reply was still open: the question was not shown whole yet
            if not left or what == "go_on": return False
            s.move(turn, ms, text); s.away = True; s.question(left[0]); return True
        if what == "go_on" or (what in ("yes", "session") and (not s.whole or s.code != code)):
            s.move(turn, ms, text); s.question(a, "" if what == "go_on" or not s.whole else "That needs the number shown with the question.\n\n" if s.code else "No number is needed for this one.\n\n"); return True
        s.move(turn, ms, text); s.away = True
        approvals.answer(a["id"], {"yes": "once", "session": "once" if s.code else "session", "no": "deny"}[what])
        return True

def tick(a):
    """Called every moment while an approval waits. Moves the oldest one of a chat into the chat when nobody is at the Mac."""
    t = Talk.all.get(a.get("chat"))
    if not t or t.parked or t.over or t.mute or not settings["chat_ok"]: return
    age = time.time() - a["at"]
    if not (t.away or age > ANYWAY or (age > GRACE and idle() > AWAY)): return
    left = t.waiting()
    if left and left[0]["id"] == a["id"]: t.question(a)
approvals.tick = tick
