"""Pictures made with the user's own sign-ins: Nano Banana through Gemini, ChatGPT pictures through Codex. The picture program on this Mac stays in models.py."""
import base64, config, glob, mimetypes, tempfile
from core import *
import agents, catalog
from models import Busy, make_picture

OUT = config.at("HUB_MEDIA", config.C["pictures"]["folder"])
BRAIN = os.environ.get("HUB_GEMINI_PICTURES", HOME + "/.gemini/antigravity-cli/brain")   # where the Gemini program leaves its pictures
MAKERS = {"local": config.C["pictures"]["name"], "gemini": "Nano Banana", "codex": "ChatGPT"}
SHAPE = {"square": "square, 1:1", "landscape": "landscape, 4:3", "portrait": "portrait, 3:4", "wide": "wide, 16:9", "tall": "tall, 9:16"}
LONGEST = int(os.environ.get("HUB_PICTURE_WAIT", "300"))

def is_picture(b): return b[:8] == b"\x89PNG\r\n\x1a\n" and ".png" or b[:3] == b"\xff\xd8\xff" and ".jpg" or b[:4] == b"RIFF" and b[8:12] == b"WEBP" and ".webp" or None
def attach(path):
    """A picture of the user as the programs want it: PNG, JPEG or WebP, not larger than needed."""
    b = open(path, "rb").read(50_000_000); kind = is_picture(b)
    if not kind or len(b) > 5_000_000:
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run(["/usr/bin/sips", "-s", "format", "jpeg", "-Z", "2048", path, "--out", d + "/p.jpg"], capture_output=True, timeout=60)
            if r.returncode or not os.path.exists(d + "/p.jpg"): raise Busy("That file is not a picture this Mac can read.")
            b = open(d + "/p.jpg", "rb").read(); kind = ".jpg"
    return mimetypes.types_map.get(kind, "image/webp"), base64.b64encode(b).decode()

def kept(): return {p for p in map(os.path.realpath, glob.glob(os.path.realpath(BRAIN) + "/*/*.*"))}
def found(who, a, text, before):
    """The bytes of the new picture, only from the program's own picture folder."""
    if who == "codex":
        for i in reversed(a.pictures):
            p = i.get("savedPath")
            if p and os.path.isfile(p): return open(p, "rb").read()
            if i.get("result"): return base64.b64decode(i["result"])
        return None
    fresh = kept() - before; new = lambda p: p in fresh and os.path.isfile(p) and is_picture(open(p, "rb").read(16))
    named = [p for p in (os.path.realpath(x) for x in re.findall(r"/[^\s()\[\]`'\"<>]+\.(?:png|jpe?g|webp)", text)) if new(p)]
    if named: return open(named[-1], "rb").read()
    rest = [p for p in fresh if new(p)]; return open(rest[0], "rb").read() if len(rest) == 1 else None

def picture(prompt, aspect="square", image=None, out_dir=None, holder=None, by="local", auto=False):
    """Returns the path of the new picture. `auto`: asked by an agent, so the switches and the limit cutoff count."""
    if by not in MAKERS: raise Busy("Unknown picture maker.")
    if by == "local" and not config.IMG: raise Busy("No picture maker is chosen yet. Choose one in the Agent Hub menu, under Media.")
    if by == "local": return make_picture(prompt, aspect, image, out_dir, holder)
    prompt = str(prompt or "").strip()[:4000]
    if not prompt: raise Busy("The picture needs a description.")
    if image and not os.path.isfile(image): raise Busy(f"The picture to edit was not found: {image}")
    if auto and by == "codex": agents.refresh_codex(120)   # the cutoff needs today's numbers
    catalog.recheck(by); why = limits.blocked(by) if auto else catalog.why_not(by)
    if why: raise Busy(f"{MAKERS[by]} is not available: {why}. Another maker can be chosen in the Agent Hub menu, under Media.")
    job = Job("image", by, prompt); since = time.time(); before = kept() if by == "gemini" else set(); out = []
    if holder is not None: holder.append(job)
    d = STATE + "/empty"; os.makedirs(d, exist_ok=True); model = catalog._best("codex", "luna") if by == "codex" else None
    a = agents.KINDS[by](d, None, "plan", model or None, catalog.fit(by, model, "low") if model else None); a.patience = 200; a.permit = lambda *x, **k: False   # it may only make the picture
    late = threading.Timer(LONGEST, job.stop); late.daemon = True; late.start()
    try:
        job.say("making the picture")
        text = ("Use your image generation tool exactly once, right away, without a plan and without questions. Use no code, no commands and no other tools. "
                + ("Edit the attached picture as described below and keep everything else as it is, also its shape. " if image else f"Make one new picture. Shape: {SHAPE.get(aspect, SHAPE['square'])}. ")
                + "Then answer only with the full path of the picture. If you cannot or may not make it, say why in one sentence.\n\nThe description:\n" + prompt)
        try: a.run(job, text, [attach(image)] if image else [], lambda k, t: out.append(t) if k == "text" else None)
        except Cancelled:
            if time.time() - since >= LONGEST - 1: raise Busy(f"{MAKERS[by]} took longer than {LONGEST // 60} minutes, so it was stopped.")
            raise
        if image and by == "gemini" and not (a.can.get("promptCapabilities") or {}).get("image"): raise Busy("this version of its program takes no pictures. Update it, or use another maker.")
        said = "".join(out).strip(); b = found(by, a, said, before); kind = is_picture(b or b"")
        if not kind: raise Busy(f"{MAKERS[by]} made no picture: " + (said[-400:] or "it gave no reason."))
        o = out_dir or OUT; os.makedirs(o, exist_ok=True); p = f"{o}/{time.strftime('%Y%m%d-%H%M%S')}-{MAKERS[by].lower().replace(' ', '-')}-{job.id[:4]}{kind}"
        with open(p, "wb") as f: f.write(b)
        job.files = [p]; job.end("done", p); return p
    except Cancelled: job.end("stopped"); raise Busy("The picture was stopped.")
    except Exception as e: job.end("failed", e); raise e if isinstance(e, Busy) else Busy(f"{MAKERS[by]}: {str(e)[:400]}")
    finally: late.cancel(); a.close()
