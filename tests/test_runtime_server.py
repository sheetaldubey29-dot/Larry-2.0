import time

from fastapi.testclient import TestClient

from larry.runtime import LarryRuntime
from larry.server.app import create_app


def _wait(pred, timeout=8.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.05)
    return False


def test_end_to_end_assisted_trial_in_sim(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "trials.csv")
    try:
        assert rt.platform == "sim"
        rt.command({"cmd": "heartbeat"})
        assert rt.command({"cmd": "start_trial", "seed": 918813})["ok"]
        answer = rt.world.answer
        tx, ty = rt.world.tab_table_xy(answer)

        def try_select():
            # HSV baseline may also lock onto a same-coloured decoy: pick the track nearest the real tab
            cands = [t for t in rt.tracks if t.cls == f"tab_{answer}" and t.confirmed]
            if not cands:
                return False
            tr = min(cands, key=lambda t: (rt._track_xy(t)[0] - tx) ** 2 + (rt._track_xy(t)[1] - ty) ** 2)
            return rt.command({"cmd": "select", "track_id": tr.track_id})["ok"]

        assert _wait(try_select)
        assert rt.command({"cmd": "approve"})["ok"]
        ok = _wait(lambda: (rt.command({"cmd": "heartbeat"}) and rt.trials.current is None), timeout=25)
        assert ok, rt.events.recent(20)
        row = rt.trials.rows[-1]
        assert row["mode"] == "assisted" and row["platform"] == "sim"
        assert row["outcome"] == "made_safe" and int(row["operator_inputs"]) == 2
    finally:
        rt.stop()


def test_server_endpoints_and_ws(cfg, tmp_path):
    rt = LarryRuntime(cfg, trials_path=tmp_path / "trials.csv")
    try:
        client = TestClient(create_app(rt))
        assert client.get("/").status_code == 200
        s = client.get("/api/state").json()
        assert s["platform"] == "sim" and s["safety"]["state"] == "NOMINAL"
        assert client.get("/api/static").json()["payload"]
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "events"
            ws.send_json({"cmd": "estop"})
            got = None
            for _ in range(20):
                m = ws.receive_json()
                if m["type"] == "ack":
                    got = m
                    break
            assert got and got["ok"]
        assert rt.sup.state == "ESTOP"
    finally:
        rt.stop()
