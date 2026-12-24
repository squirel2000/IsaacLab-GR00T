import json
import os
import subprocess
import sys
import unittest
from support import service

class MCP(unittest.TestCase):
    def test_protocol(self):
        s=service(self,"toybench")
        messages=[{"method":"initialize"},{"method":"tools/list"},{"method":"tools/call","params":{"name":"read_document","arguments":{"task_id":"reach_target","doc_id":"config"}}},{"method":"tools/call","params":{"name":"propose_field_edit","arguments":{"task_id":"reach_target","doc_id":"config","path":["episodes"],"value":8}}}]
        data="".join(json.dumps(dict(m,jsonrpc="2.0",id=i))+"\n" for i,m in enumerate(messages))
        r=subprocess.run([sys.executable,"-m","studio","mcp","--adapter","toybench"],input=data,text=True,capture_output=True,env={**os.environ,"STUDIO_STATE_DIR":str(s.store.directory)},check=True)
        replies=[json.loads(line)["result"] for line in r.stdout.splitlines()]
        self.assertEqual(replies[0]["protocolVersion"],"2025-06-18")
        names={t["name"] for t in replies[1]["tools"]}
        self.assertFalse(names.intersection({"apply","reject","launch","stop","apply_proposal","reject_proposal"}))
        self.assertFalse(replies[2]["isError"])
        self.assertFalse(replies[3]["isError"])
        self.assertEqual(len(s.list_proposals()),1)

    def test_protocol_errors(self):
        s = service(self, "toybench")
        data = '\n{bad\n{"jsonrpc":"2.0","id":1}\n{"jsonrpc":"2.0","id":2,"method":"unknown"}\n'
        result = subprocess.run(
            [sys.executable, "-m", "studio", "mcp", "--adapter", "toybench"],
            input=data, text=True, capture_output=True, check=True,
            env={**os.environ, "STUDIO_STATE_DIR": str(s.store.directory)})
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([r["error"]["code"] for r in replies], [-32700, -32600, -32601])
        self.assertIsNone(replies[0]["id"])
        self.assertEqual(replies[1]["id"], 1)
        self.assertEqual(replies[2]["id"], 2)

    def test_readiness_tool(self):
        s = service(self, "toybench")
        request = {"jsonrpc":"2.0", "id":1, "method":"tools/call",
                   "params":{"name":"get_readiness", "arguments":{"task_id":"insert_peg"}}}
        result = subprocess.run([sys.executable, "-m", "studio", "mcp", "--adapter", "toybench"],
                                input=json.dumps(request)+"\n", text=True, capture_output=True,
                                env={**os.environ, "STUDIO_STATE_DIR":str(s.store.directory)}, check=True)
        response = json.loads(result.stdout)["result"]
        self.assertFalse(response["isError"])
        self.assertEqual(json.loads(response["content"][0]["text"]), s.get_readiness("insert_peg"))

    def test_episode_tools(self):
        s = service(self,"toybench")
        requests = [{"jsonrpc":"2.0","id":i,"method":"tools/call",
                     "params":{"name":name,"arguments":args}}
                    for i,(name,args) in enumerate([
                        ("list_episodes",{"task_id":"reach_target"}),
                        ("get_episode",{"task_id":"reach_target","ep_id":"0"})])]
        result = subprocess.run([sys.executable,"-m","studio","mcp","--adapter","toybench"],
                                input="\n".join(map(json.dumps,requests))+"\n",text=True,capture_output=True,
                                env={**os.environ,"STUDIO_STATE_DIR":str(s.store.directory)},check=True)
        replies=[json.loads(line)["result"] for line in result.stdout.splitlines()]
        self.assertTrue(all(not r["isError"] for r in replies))
        self.assertEqual(len(json.loads(replies[0]["content"][0]["text"])),3)
        self.assertEqual(json.loads(replies[1]["content"][0]["text"])["summary"]["id"],"0")
