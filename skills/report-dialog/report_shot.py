#!/usr/bin/env python3
"""report_shot.py FILE WIDTH LANG OUT.png [JS-to-scroll] [EVAL]: a screenshot of report.html over CDP; prints EVAL's value."""
import asyncio, base64, json, sys, urllib.request
import websockets

f, width, lang, out = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
scroll = sys.argv[5] if len(sys.argv) > 5 else ""
expr = sys.argv[6] if len(sys.argv) > 6 else ""


async def new_tab():
    """A background tab (Target.createTarget), so the user's browser keeps its focus."""
    ver = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json/version"))
    async with websockets.connect(ver["webSocketDebuggerUrl"]) as b:
        await b.send(json.dumps({"id": 1, "method": "Target.createTarget", "params": {"url": "about:blank", "background": True}}))
        while (r := json.loads(await b.recv())).get("id") != 1:
            pass
    tid = r["result"]["targetId"]
    return {"id": tid, "webSocketDebuggerUrl": f"ws://127.0.0.1:9222/devtools/page/{tid}"}


async def main():
    tab = await new_tab()
    try:
        async with websockets.connect(tab["webSocketDebuggerUrl"], max_size=None) as ws:
            i = 0

            async def call(m, **p):
                nonlocal i
                i += 1
                my = i
                await ws.send(json.dumps({"id": my, "method": m, "params": p}))
                while True:
                    r = json.loads(await ws.recv())
                    if r.get("id") == my:
                        return r
            await call("Page.enable")
            await call("Emulation.setDeviceMetricsOverride", width=width, height=1400, deviceScaleFactor=1, mobile=width < 500)
            await call("Page.navigate", url="file://" + f + ("?lang=en" if lang == "en" else ""))
            await asyncio.sleep(1.5)
            if scroll:
                await call("Runtime.evaluate", expression=scroll)
                await asyncio.sleep(0.3)
            if expr:
                r = await call("Runtime.evaluate", expression=expr, returnByValue=True)
                print(json.dumps(r["result"]["result"].get("value"), ensure_ascii=False))
            shot = await call("Page.captureScreenshot")
            open(out, "wb").write(base64.b64decode(shot["result"]["data"]))
    finally:
        urllib.request.urlopen(f"http://127.0.0.1:9222/json/close/{tab['id']}")


asyncio.run(main())
