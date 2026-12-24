import unittest
import sys
from pathlib import Path
from fastapi.testclient import TestClient
from studio.http_app import create_app
from support import service

class Prompt(unittest.TestCase):
    def setUp(self):
        self.s=service(self,"toybench")
        self.c=TestClient(create_app(self.s,"x",Path("web")),base_url="http://127.0.0.1",headers={"X-Studio-Token":"x"})
        self.route="/api/tasks/reach_target/documents/config/prompt"
    def test_unconfigured(self):
        self.assertEqual(self.c.post(self.route,json={"instruction":"more"}).status_code,409)
    def test_timeout(self):
        self.s.config={"prompt":{"command":[sys.executable,"-c","import time; time.sleep(2)"],"timeout":.01}}
        self.assertEqual(self.c.post(self.route,json={"instruction":"more"}).status_code,409)
    def test_provider(self):
        script="""import json,subprocess
cfg=json.load(open(__import__('sys').argv[1]))['mcpServers']['studio']
msg=dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name='propose_field_edit',arguments=dict(task_id='reach_target',doc_id='config',path=['episodes'],value=9)))
subprocess.run([cfg['command'],*cfg['args']],env={**__import__('os').environ,**cfg['env']},input=json.dumps(msg)+'\\n',text=True,check=True)
"""
        self.s.config={"prompt":{"command":[sys.executable,"-c",script,"{mcp_config}"]}}
        r=self.c.post(self.route,json={"instruction":"more"})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(len(r.json()),1)
