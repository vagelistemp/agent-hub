"""Hermes picture provider, through Agent Hub: made by whoever is chosen in its menu, under Media."""
import http.client, json, os
from agent.image_gen_provider import DEFAULT_ASPECT_RATIO, ImageGenProvider, error_response, resolve_aspect_ratio, success_response

HOME = os.path.expanduser("~")
MODEL = "agent-hub-choice"
def hub():
    """(port, key) from the hub's settings file."""
    try: c = json.load(open(HOME + "/.config/agent-hub/config.json"))
    except (OSError, ValueError): c = {}
    return c.get("port", 8010), os.path.expanduser(c.get("root", "~/.agent-hub")) + "/state/client.key"

class Pictures(ImageGenProvider):
    @property
    def name(self): return "agent-hub-pictures"
    @property
    def display_name(self): return "Agent Hub pictures"
    def is_available(self): return os.path.exists(hub()[1])
    def list_models(self): return [{"id": MODEL, "display": "Your choice in Agent Hub, under Media", "speed": "half a minute or more", "strengths": "uses your own sign-ins", "price": "no extra bill"}]
    def default_model(self): return MODEL
    def capabilities(self): return {"modalities": ["text", "image"], "max_reference_images": 1}
    def get_setup_schema(self): return {"name": "Agent Hub pictures", "badge": "hub", "tag": "Nano Banana, ChatGPT or your own picture program", "env_vars": []}
    def generate(self, prompt, aspect_ratio=DEFAULT_ASPECT_RATIO, *, image_url=None, reference_image_urls=None, **kwargs):
        aspect = resolve_aspect_ratio(aspect_ratio); info = dict(provider=self.name, model=MODEL, prompt=prompt, aspect_ratio=aspect)
        source = image_url or (reference_image_urls or [None])[0]
        if source:
            source = os.path.expanduser(str(source).replace("file://", "", 1))
            if not os.path.isfile(source): return error_response(error="Only pictures saved on this Mac can be edited. Give the full file path.", error_type="invalid_input", **info)
        try:
            port, key = hub(); c = http.client.HTTPConnection("127.0.0.1", port, timeout=1200)
            c.request("POST", "/hub/image", json.dumps({"prompt": prompt, "aspect": aspect, "image": source}), {"Authorization": "Bearer " + open(key).read().strip()})
            r = json.loads(c.getresponse().read())
        except (OSError, ValueError, http.client.HTTPException) as e: return error_response(error=f"Agent Hub is not answering: {e}", **info)
        if not r.get("ok"): return error_response(error=str(r.get("error")), **info)
        info["model"] = {"gemini": "nano-banana", "codex": "chatgpt-images", "local": "local-pictures"}.get(r.get("maker"), MODEL)
        return success_response(image=r["path"], modality="image" if source else "text", **info)

def register(ctx): ctx.register_image_gen_provider(Pictures())
