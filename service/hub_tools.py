#!/usr/bin/python3 -I
"""The small tool server every agent gets (MCP over stdin/stdout). It only passes calls on to the Agent Hub, which decides what is allowed."""
import http.client, json, os, sys
TOKEN, PORT = os.environ.get("AI_HUB_TOKEN", ""), int(os.environ.get("AI_HUB_PORT", 8010))
def hub(tool, args):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=1800)
    c.request("POST", "/tool", json.dumps({"token": TOKEN, "tool": tool, "args": args})); return json.loads(c.getresponse().read())
def out(i, **k): sys.stdout.write(json.dumps(dict(jsonrpc="2.0", id=i, **k)) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    try: m = json.loads(line)
    except ValueError: continue
    k, i, p = m.get("method"), m.get("id"), m.get("params") or {}
    if i is None: continue
    try:
        if k == "initialize": out(i, result={"protocolVersion": p.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "ai_hub", "version": "2.0"}})
        elif k == "tools/list": out(i, result={"tools": hub("list", {}).get("tools", [])})
        elif k == "tools/call":
            r = hub(p.get("name"), p.get("arguments") or {}); out(i, result={"content": [{"type": "text", "text": str(r.get("text") or r.get("error") or "")}], "isError": not r.get("ok")})
        elif k == "ping": out(i, result={})
        else: out(i, error={"code": -32601, "message": "not supported"})
    except Exception as e: out(i, result={"content": [{"type": "text", "text": f"The Agent Hub did not answer: {e}"}], "isError": True}) if k == "tools/call" else out(i, error={"code": -32000, "message": str(e)})
