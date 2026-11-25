"""FastAPI server for the Larry monitoring dashboard.

GET  /                dashboard
GET  /video.mjpg      camera / simulated camera (MJPEG)
GET  /api/state       telemetry snapshot
GET  /api/static      configuration-derived info (payload table, calibration...)
GET  /api/model       evaluation report (reports/eval.json), if training has run
GET  /api/dataset     dataset inspection report
GET  /api/trials      logged trials + summary
WS   /ws              telemetry push (10 Hz) + operator commands + heartbeat
"""
from __future__ import annotations

import asyncio
import json
import time

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from ..config import ROOT
from ..runtime import LarryRuntime

DASH = ROOT / "dashboard"
REPORTS = ROOT / "reports"


def _json_file(path):
    if path.exists():
        return JSONResponse(json.loads(path.read_text()))
    return JSONResponse({"available": False, "path": str(path.relative_to(ROOT))}, status_code=404)


def create_app(runtime: LarryRuntime) -> FastAPI:
    app = FastAPI(title="Larry 2.0 Control Station")
    app.state.runtime = runtime
    app.mount("/static", StaticFiles(directory=DASH), name="static")
    app.mount("/reports", StaticFiles(directory=REPORTS, check_dir=False), name="reports")
    app.mount("/docs-files", StaticFiles(directory=ROOT / "docs", check_dir=False), name="docs")

    @app.get("/")
    def index():
        return FileResponse(DASH / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/state")
    def state():
        return runtime.telemetry()

    @app.get("/api/static")
    def static_info():
        return runtime.static_info()

    @app.get("/api/model")
    def model():
        return _json_file(REPORTS / "eval.json")

    @app.get("/api/dataset")
    def dataset():
        return _json_file(REPORTS / "dataset_report.json")

    @app.get("/api/trials")
    def trials():
        return {"rows": runtime.trials.rows[-200:], "summary": runtime.trials.summary()}

    @app.get("/api/events")
    def events():
        return runtime.events.recent(200)

    @app.get("/video.mjpg")
    async def video():
        async def gen():
            last = -1
            while True:
                if runtime.frame_seq != last and runtime.frame_jpeg:
                    last = runtime.frame_seq
                    jpg = runtime.frame_jpeg
                    yield b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n"
                await asyncio.sleep(0.03)
        return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=frame")

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        seq = 0
        backlog = runtime.events.recent(80)
        if backlog:
            seq = backlog[-1]["seq"]
        await sock.send_json({"type": "events", "events": backlog})

        async def pump():
            nonlocal seq
            while True:
                tel = runtime.telemetry()
                await sock.send_json({"type": "telemetry", "data": tel})
                evs = runtime.events.since(seq)
                if evs:
                    seq = evs[-1]["seq"]
                    await sock.send_json({"type": "events", "events": evs})
                await asyncio.sleep(0.1)

        task = asyncio.create_task(pump())
        try:
            while True:
                msg = await sock.receive_json()
                if msg.get("cmd") == "ping":
                    runtime.sup.heartbeat()
                    await sock.send_json({"type": "pong", "t": msg.get("t"), "server_t": time.time()})
                    continue
                res = runtime.command(msg)
                if msg.get("cmd") != "heartbeat":
                    await sock.send_json({"type": "ack", "cmd": msg.get("cmd"), **res})
        except WebSocketDisconnect:
            pass
        finally:
            task.cancel()

    return app
