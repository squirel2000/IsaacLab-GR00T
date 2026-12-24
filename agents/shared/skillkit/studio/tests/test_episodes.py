import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from studio.adapter import InvalidDocument, NotSupported
from studio.http_app import create_app
from studio.adapters.packing_segment import segment
from support import service


def stub_media(s, codec="h264", delay=0):
    directory = s.media_cache.directory.parent
    directory.mkdir(parents=True, exist_ok=True)
    probe = directory / "probe"
    probe.write_text("#!/bin/sh\nprintf '%s\\n' " + codec + "\n")
    probe.chmod(0o755)
    encoder = directory / "encoder"
    encoder.write_text(f"""#!/bin/sh
sleep {delay}
for arg in "$@"; do output="$arg"; done
printf 'converted' > "$output"
printf 'x' >> "$(dirname "$0")/calls"
""")
    encoder.chmod(0o755)
    s.media_cache.ffprobe = str(probe)
    s.media_cache.ffmpeg = str(encoder)
    return directory / "calls"


def packing_fixture(a):
    a.dataset.mkdir(parents=True)
    (a.dataset/"meta").mkdir()
    a.episode_runs.mkdir(parents=True)
    names = ["R_thumb_cmc_pitch"]
    info = dict(fps=30, chunks_size=1000, data_path="ep{episode_index}.parquet",
                video_path="{video_key}{episode_index}.mp4",
                features={"observation.state":{"names":[names]}, "action":{"names":[names]},
                          "camera":{"dtype":"video"}})
    (a.dataset/"meta/info.json").write_text(json.dumps(info))
    (a.dataset/"meta/episodes.jsonl").write_text(json.dumps(dict(episode_index=0,tasks=["Pick"],length=1000)))
    pd.DataFrame({"observation.state":[[0.]]*1000,"action":[[1.]]*1000}).to_parquet(a.dataset/"ep0.parquet")
    run = dict(dataset={"episode_index":0}, seed=42, success=True,
               graph_run={"events":[{"step":0,"node":"plan","outcome":"ok"}]})
    (a.episode_runs/"0_42.json").write_text(json.dumps(run))
    np.savez(a.episode_runs/"0_42.npz",right_eef_pos=np.zeros((1000,3)))
    (a.dataset/"camera0.mp4").write_bytes(b"fixture")


class Episodes(unittest.TestCase):
    def setUp(self):
        self.s = service(self, "toybench", True)
        stub_media(self.s)
        self.client = TestClient(create_app(self.s, "token", Path("web")),
                                 base_url="http://127.0.0.1")
        self.route = "/api/tasks/reach_target/episodes"

    def test_list(self):
        rows = self.client.get(self.route).json()
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["fps"], 10)

    def test_filter(self):
        self.assertEqual(len(self.client.get(self.route+"?outcome=failure").json()), 1)

    def test_paging(self):
        self.assertEqual(self.client.get(self.route+"?offset=1&limit=1").json()[0]["index"], 1)

    def test_detail(self):
        ep = self.client.get(self.route+"/0").json()
        self.assertEqual(len(ep["cameras"]), 2)
        self.assertEqual(len(ep["signals"]["names"]), 4)
        self.assertEqual(ep["tiers"][0]["source"], "annotated")

    def test_media(self):
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.content), 2048)

    def test_range(self):
        response = self.client.get(self.route+"/0/media/front", headers={"Range":"bytes=2-9"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers["Content-Range"], "bytes 2-9/2048")
        self.assertEqual(response.content, bytes(range(2,10)))

    def test_suffix(self):
        response = self.client.get(self.route+"/0/media/front", headers={"Range":"bytes=-4"})
        self.assertEqual(response.content, bytes(range(252,256)))

    def test_bad_range(self):
        response = self.client.get(self.route+"/0/media/front", headers={"Range":"bytes=3000-"})
        self.assertEqual(response.status_code, 416)
        self.assertEqual(set(response.json()), {"error","file","path","status"})

    def test_escape(self):
        self.s.adapter.media_path = lambda *args: self.s.root / "workspace.yaml"
        self.assertEqual(self.client.get(self.route+"/0/media/front").status_code, 400)

    def test_unknown(self):
        self.assertEqual(self.client.get(self.route+"/missing").status_code, 404)

    def test_unsupported(self):
        s = service(self, "packing", True)
        self.assertFalse(s.adapter.capabilities().episodes)
        with self.assertRaises(NotSupported):
            s.list_episodes(s.list_tasks()[0]["id"])

    def test_packing_fixture(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        tid = a.episode_task
        self.assertTrue(a.capabilities().episodes)
        row = a.list_episodes(tid,{})[0]
        self.assertEqual(row.seed,42)
        self.assertEqual(row.task,"Pick")
        self.assertEqual(a.list_episodes(tid,{"text":"pick", "task":"Pick"}), [row])
        ep = a.get_episode(tid,"0")
        self.assertEqual(ep.tiers[1]["source"],"heuristic")
        self.assertEqual(ep.tiers[0]["source"],"heuristic")
        self.assertEqual(ep.tiers[0]["id"],"phases")
        self.assertEqual(ep.tiers[0]["segments"][0]["label"],"reach")
        self.assertLessEqual(len(ep.signals["state"]),400)
        self.assertEqual(ep.signals["action"][0],[1.])

    def test_packing_missing_trace(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        (a.episode_runs/"0_42.npz").unlink()
        ep = a.get_episode(a.episode_task, "0")
        self.assertEqual([tier["segments"] for tier in ep.tiers], [[], []])
        self.assertEqual(len(ep.events), 1)

    def test_task_episode_flag_errors(self):
        adapter = self.s.adapter
        rows = adapter.list_tasks()
        original = adapter.list_episodes
        for error, expected in ((NotSupported(), False),
                                (InvalidDocument("catalog", "episodes", "invalid"), True),
                                (KeyError("broken catalog"), True)):
            with self.subTest(error=type(error).__name__):
                def episodes(task_id, query):
                    if task_id == rows[0].id:
                        raise error
                    return original(task_id, query)
                with patch.object(adapter, "list_episodes", side_effect=episodes):
                    response = self.client.get("/api/tasks")
                    self.assertEqual(response.status_code, 200)
                    flags = {row["id"]: row["has_episodes"] for row in response.json()}
                    self.assertEqual(flags[rows[0].id], expected)
                    for row in rows[1:]:
                        self.assertEqual(flags[row.id], bool(original(row.id, {"limit": 1})))

    def test_embodiment_error(self):
        import yaml
        s = service(self, "packing", True)
        tid = s.list_tasks()[0]["id"]
        ref = next(d for d in s.adapter.documents(tid) if d.id=="embodiment")
        path = s.root/ref.path
        data = yaml.safe_load(path.read_text())
        data["arms"][0] = "text"
        path.write_text(yaml.safe_dump(data))
        c = TestClient(create_app(s,"token",Path("web")),base_url="http://127.0.0.1")
        response = c.get(f"/api/tasks/{tid}/readiness")
        self.assertEqual(response.status_code,422)
        self.assertEqual(response.json()["file"],ref.path)
        self.assertEqual(response.json()["path"],"arms[0]")
        detail = c.get(f"/api/tasks/{tid}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["stages"][0]["status"], "failed")
        self.assertEqual(detail.json()["stages"][1]["status"], "locked")
        for doc in ("task_card", "sensor_manifest", "embodiment"):
            self.assertEqual(c.get(f"/api/tasks/{tid}/documents/{doc}").status_code, 200)

    def test_segmenter(self):
        ids = ["reach.approach","reach.descend","pinch.close","pinch.lift","carry.raise",
               "carry.transport","carry.lower","release.open","retreat.clear","retreat.rest"]
        phases = [{"steps":[dict(id=id,effector="hand",action="move",object="target") for id in ids]}]
        height = np.interp(np.arange(100),[0,15,30,40,50,60,70,80,90,99],
                           [.1,.1,.02,.02,.06,.06,.02,.02,.08,.08])
        thumb = np.zeros(100);thumb[35:75]=.2
        rows = segment(thumb,height,phases)
        self.assertEqual([r["id"] for r in rows],ids)
        for row, expected in zip(rows,[0,15,35,40,48,50,60,75,80,90]):
            self.assertLessEqual(abs(row["start"]-expected), 2, row)

    def test_malformed_steps_http(self):
        import yaml
        s = service(self, "packing", True)
        tid = s.list_tasks()[0]["id"]
        ref = next(d for d in s.adapter.documents(tid) if d.id == "task_card")
        path = s.root / ref.path
        data = yaml.safe_load(path.read_text())
        data["phases"][1]["steps"] = "text"
        path.write_text(yaml.safe_dump(data))
        c = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1",
                       headers={"X-Studio-Token":"token"})
        route = f"/api/tasks/{tid}"
        packing_fixture(s.adapter)
        for response in (c.get(route+"/readiness"), c.post(route+"/documents/task_card/check"),
                         c.get(route+"/episodes/0")):
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json(), dict(error="expected a list", file=ref.path,
                                                  path="phases[1].steps", status=422))
        self.assertEqual(c.get("/api/tasks").status_code, 200)
        self.assertEqual(c.get(route+"/documents/task_card").json()["data"]["phases"][1]["steps"], "text")

    def test_invalid_episode_metadata(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        c = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        route = f"/api/tasks/{a.episode_task}/episodes/0"
        path = a.dataset/"meta/info.json"
        info = json.loads(path.read_text())
        for key in ("fps", "chunks_size"):
            with self.subTest(key=key):
                path.write_text(json.dumps({k:v for k,v in info.items() if k != key}))
                response = c.get(route)
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["file"], str(path.relative_to(s.root)))
                self.assertEqual(response.json()["path"], key)
        path.write_text("invalid JSON")
        self.assertEqual(c.get(route).status_code, 422)
        path.write_text(json.dumps(info))
        self.assertEqual(c.get(route).status_code, 200)
        run = a.episode_runs/"0_42.json"
        run.write_text("invalid JSON")
        response = c.get(route)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["file"], str(run.relative_to(s.root)))

    def test_new_episode(self):
        a = service(self, "packing", True).adapter
        packing_fixture(a)
        self.assertEqual(len(a.list_episodes(a.episode_task, {})), 1)
        path = a.dataset/"meta/episodes.jsonl"
        with path.open("a") as stream:
            stream.write("\n"+json.dumps(dict(episode_index=1, task="Pick", length=10)))
        (a.episode_runs/"1_43.json").write_text(json.dumps(dict(dataset={"episode_index":1}, seed=43, success=False)))
        row = a.list_episodes(a.episode_task, {})[-1]
        self.assertEqual((row.seed, row.success), (43, False))

    def test_unmapped_task(self):
        a = service(self, "packing", True).adapter
        packing_fixture(a)
        folder = a.folders[0]/"second"
        folder.mkdir()
        (folder/"task_card.yaml").write_text("task: {id: second}")
        with self.assertRaises(NotSupported):
            a.list_episodes("second", {})

    def test_invalid_run_fields(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        c = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        path = a.episode_runs/"0_42.json"
        run = json.loads(path.read_text())
        for key, value in (("success", "yes"), ("seed", True), ("attempts", "one")):
            with self.subTest(key=key):
                path.write_text(json.dumps({**run, key: value}))
                response = c.get(f"/api/tasks/{a.episode_task}/episodes?outcome=success")
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["file"], str(path.relative_to(s.root)))
                self.assertEqual(response.json()["path"], key)

    def test_invalid_action_names_and_parquet(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        c = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        route = f"/api/tasks/{a.episode_task}/episodes/0"
        path = a.dataset/"meta/info.json"
        original = path.read_text()
        info = json.loads(original)
        info["features"]["action"]["names"] = [["different"]]
        path.write_text(json.dumps(info))
        response = c.get(route)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["file"], str(path.relative_to(s.root)))
        self.assertEqual(response.json()["path"], "features.action.names")
        path.write_text(original)
        data = a.dataset/"ep0.parquet"
        data.write_bytes(b"invalid parquet")
        response = c.get(route)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["file"], str(data.relative_to(s.root)))
        self.assertIsNone(response.json()["path"])

    def test_media_requests_reuse_metadata(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        c = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        route = f"/api/tasks/{a.episode_task}/episodes"
        stub_media(s)
        with patch.object(a, "_episode_json", wraps=a._episode_json) as read:
            self.assertEqual(c.get(route).status_code, 200)
            initial = read.call_count
            with patch.object(a, "_refresh_episode_runs", wraps=a._refresh_episode_runs) as runs:
                for _ in range(5):
                    self.assertEqual(c.get(route+"/0/media/camera", headers={"Range":"bytes=0-2"}).status_code, 206)
                self.assertEqual(runs.call_count, 0)
            self.assertEqual(read.call_count, initial)
            # A metadata change invalidates the cache even on the media route.
            path = a.dataset/"meta/info.json"
            info = json.loads(path.read_text())
            info["video_path"] = "new-{video_key}{episode_index}.mp4"
            path.write_text(json.dumps(info))
            (a.dataset/"new-camera0.mp4").write_bytes(b"new")
            self.assertEqual(c.get(route+"/0/media/camera").content, b"new")
            self.assertGreater(read.call_count, initial)

    def test_transcode_cache(self):
        calls = stub_media(self.s, "mpeg4")
        url = self.route+"/0/media/front"
        for _ in range(2):
            response = self.client.get(url)
            self.assertEqual(response.content, b"converted")
            self.assertEqual(response.headers["content-type"], "video/webm")
        self.assertEqual(calls.read_text(), "x")

    def test_transcode_concurrent(self):
        calls = stub_media(self.s, "mpeg4", delay=0.3)
        url = self.route+"/0/media/front"
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: self.client.get(url, headers={"Range":"bytes=0-2"}), range(4)))
        self.assertEqual([r.status_code for r in responses], [206]*4)
        self.assertEqual([r.content for r in responses], [b"con"]*4)
        self.assertEqual(calls.read_text(), "x")

    def test_transcode_bad_range(self):
        stub_media(self.s, "mpeg4")
        response = self.client.get(self.route+"/0/media/front", headers={"Range":"bytes=99-"})
        self.assertEqual(response.status_code, 416)
        self.assertEqual(response.headers["content-range"], "bytes */9")

    def test_playable_vp9(self):
        calls = stub_media(self.s, "vp9")
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.content, bytes(range(256))*8)
        self.assertFalse(calls.exists())

    def test_playable_h264(self):
        calls = stub_media(self.s)
        self.assertEqual(self.client.get(self.route+"/0/media/front").status_code, 200)
        self.assertFalse(calls.exists())

    def test_missing_encoder(self):
        calls = stub_media(self.s, "mpeg4")
        self.s.media_cache.ffmpeg = str(calls)
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 415)
        self.assertEqual(response.json(), dict(error="cannot play codec mpeg4; install ffmpeg or configure media.ffmpeg",
                                              file="media", path="front", status=415))

    def test_media_cache_io_failure(self):
        calls = stub_media(self.s, "mpeg4")
        self.s.media_cache.directory.write_text("not a directory")
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 415)
        self.assertIn(f"cannot write media cache {self.s.media_cache.directory}", response.json()["error"])
        self.assertNotIn("ffmpeg", response.json()["error"])
        self.assertEqual(response.json()["file"], "media")
        self.assertEqual(response.json()["path"], "front")
        self.assertFalse(calls.exists())

    def test_probe_failure(self):
        calls = stub_media(self.s, "mpeg4")
        Path(self.s.media_cache.ffprobe).write_text("#!/bin/sh\necho 'unreadable source' >&2\nexit 1\n")
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 415)
        self.assertIn("cannot probe", response.json()["error"])
        self.assertIn("unreadable source", response.json()["error"])
        self.assertFalse(calls.exists())

    def test_encoder_timeout(self):
        calls = stub_media(self.s, "mpeg4")
        encoder = Path(self.s.media_cache.ffmpeg)
        encoder.write_text("#!/bin/sh\nexec sleep 2\n")
        self.s.media_cache.encode_timeout = 0.1
        url = self.route+"/0/media/front"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 415)
        self.assertIn("timed out", response.json()["error"])
        self.assertEqual(response.json()["path"], "front")
        self.assertEqual(list(self.s.media_cache.directory.iterdir()), [])
        # A retry must acquire the same lock and complete successfully.
        stub_media(self.s, "mpeg4")
        self.s.media_cache.encode_timeout = 5
        self.assertEqual(self.client.get(url).content, b"converted")
        self.assertEqual(calls.read_text(), "x")

    def test_encoder_failure(self):
        stub_media(self.s, "mpeg4")
        Path(self.s.media_cache.ffmpeg).write_text("#!/bin/sh\necho 'encoder unavailable' >&2\nexit 1\n")
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 415)
        self.assertEqual(response.json(), dict(error="cannot transcode codec mpeg4: encoder unavailable",
                                              file="media", path="front", status=415))
        self.assertEqual(list(self.s.media_cache.directory.iterdir()), [])

    def test_missing_probe(self):
        # Without ffprobe an .mp4/.webm file is served as it is and the browser decides.
        self.s.media_cache.ffprobe = "/missing-probe"
        response = self.client.get(self.route+"/0/media/front")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, bytes(range(256))*8)

    def test_media_config_types(self):
        from studio.media import MediaCache
        self.assertEqual(MediaCache("/tmp", None).ffmpeg, "ffmpeg")
        for bad, key in (({"ffmpeg_timeout": "300"}, "ffmpeg_timeout"), ({"ffprobe_timeout": 0}, "ffprobe_timeout"),
                         ({"ffmpeg": 5}, "ffmpeg"), (["x"], "media")):
            with self.assertRaises(ValueError) as cm:
                MediaCache("/tmp", bad)
            self.assertIn(key, str(cm.exception))

    def test_parquet_shape(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        client = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        for column in ("observation.state", "action"):
            data = pd.DataFrame({"observation.state":[[0.]]*1000,"action":[[1.]]*1000})
            data[column] = [[0., 1.]]*1000
            data.to_parquet(a.dataset/"ep0.parquet")
            response = client.get(f"/api/tasks/{a.episode_task}/episodes/0")
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["file"], "ep0.parquet")
            self.assertEqual(response.json()["path"], column)

    def test_npz_shape(self):
        import os
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        client = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        path = a.episode_runs/"0_42.npz"
        for arrays in ({"right_eef_pos":np.zeros(1000)}, {}):
            np.savez(path, **arrays)
            response = client.get(f"/api/tasks/{a.episode_task}/episodes/0")
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["file"], os.path.relpath(path, a.dataset))
            self.assertEqual(response.json()["path"], "right_eef_pos")

    def test_task_episode_flag(self):
        s = service(self, "packing", True)
        a = s.adapter
        packing_fixture(a)
        folder = a.folders[0]/"second"
        folder.mkdir()
        (folder/"task_card.yaml").write_text("task: {id: second}")
        client = TestClient(create_app(s, "token", Path("web")), base_url="http://127.0.0.1")
        rows = {row["id"]: row for row in client.get("/api/tasks").json()}
        self.assertTrue(rows[a.episode_task]["has_episodes"])
        self.assertFalse(rows["second"]["has_episodes"])
