import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from studio.comments import CommentStore, direction_reasons
from studio.adapter import InvalidDocument


class Comments(unittest.TestCase):
    def test_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CommentStore(Path(tmp))
            store.append("a","human",[dict(event="created",task_id="task",stage_id="stage",item=None,kind="comment",text="Review")])
            store.append("a","agent",[dict(event="picked_up"),dict(event="replied",text="Done",proposal_id="p")])
            self.assertEqual(CommentStore(Path(tmp)).list()[0]["proposal_ids"],["p"])
            store.append("a","agent",[dict(event="resolved")])
            self.assertEqual(store.list()[0]["status"],"resolved")
            store.append("a","human",[dict(event="reopened")])
            self.assertEqual(store.list()[0]["status"],"open")

    def test_concurrent(self):
        with tempfile.TemporaryDirectory() as tmp:
            def create(i):
                return CommentStore(Path(tmp)).append(str(i),"human",[dict(event="created",task_id="task",stage_id="stage",item=None,kind="comment",text="Review")])
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(create,range(12)))
            self.assertEqual(len(CommentStore(Path(tmp)).list()),12)

    def test_packing_terms(self):
        from studio.adapters.packing import Packing
        self.assertTrue(direction_reasons("use object_pose",Packing.direction_terms(None)))

    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            store=CommentStore(Path(tmp))
            store.path.write_text("invalid\n")
            with self.assertRaises(InvalidDocument) as ctx:
                store.list()
            self.assertEqual(ctx.exception.path,"line 1")


def filter_test(value, held):
    def test(self):
        self.assertEqual(bool(direction_reasons(value)),held,value)
    return test


for held, values in (
    (True,["9 cm","5 deg","0.3 s","9 公分","x = 0.2","[207.7, -335.8]","(0.1, 0.2)","ground truth","真值","_diag_pos","2 N","8 毫米","3 m/s","use the GT pose","close the pinch 20% more","2 kg","1 inch"]),
    (False,["try 3 times","SATA2","v2","try again","move outward","look again","return home","重試 3 次","回原位","向外移動","第 2 版","再次觀察","先退開"]),
):
    for index, value in enumerate(values):
        setattr(Comments,f"test_filter_{held}_{index}",filter_test(value,held))

class CommentRoutes(unittest.TestCase):
    def test_routes_and_mcp(self):
        import io
        import json
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from support import service
        from studio.http_app import create_app
        from studio.mcp_server import serve
        s=service(self,"toybench",True)
        client=TestClient(create_app(s,"token",Path("web")),base_url="http://localhost",headers={"X-Studio-Token":"token"})
        path="/api/tasks/reach_target/comments"
        body=dict(stage_id="report",kind="direction",item="config",text="move 9 cm")
        held=client.post(path,json=body)
        self.assertEqual(held.status_code,422)
        self.assertEqual(held.json()["reasons"],[{"reason":"amount","text":"9 cm"}])
        self.assertEqual(client.get(path).json(),[])
        body["kind"]="comment"
        self.assertEqual(client.post(path,json=dict(body,item_label="x"*10000)).status_code,400)
        self.assertEqual(client.get(path).json(),[])
        thread=client.post(path,json=body).json()
        proposal=s.propose_field("reach_target","config",["episodes"],8,"agent")
        calls=[("list_comments",{}),("reply_comment",dict(id=thread["id"],text="Reviewed",proposal_id=proposal["id"])),("resolve_comment",dict(id=thread["id"])),("create_comment",body)]
        requests="".join(json.dumps(dict(jsonrpc="2.0",id=i,method="tools/call",params=dict(name=name,arguments=args)))+"\n" for i,(name,args) in enumerate(calls))
        output=io.StringIO()
        with patch("sys.stdin",io.StringIO(requests)),patch("sys.stdout",output),patch.dict("os.environ",{"STUDIO_AUTHOR":"reviewer"}):
            serve(s)
        replies=[json.loads(line)["result"] for line in output.getvalue().splitlines()]
        self.assertEqual([r["isError"] for r in replies],[False,False,False,True])
        stored=client.get(path).json()[0]
        self.assertEqual(stored["status"],"resolved")
        self.assertEqual({m["author"] for m in stored["messages"]},{"reviewer"})
        self.assertEqual(stored["proposal_ids"],[proposal["id"]])
        self.assertEqual(client.post("/api/comments/"+thread["id"]+"/reopen",json={}).status_code,200)
