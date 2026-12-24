import unittest
from fastapi.testclient import TestClient
from aerodesk.server import create_app
from test_agent import Driver

TOKEN = "test-token-" + "0"*32
HEADERS = {"X-AeroDesk-Token":TOKEN}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.driver = Driver()
        self.client = TestClient(create_app(self.driver, None, TOKEN))

    def test_auth_required(self):
        self.assertEqual(self.client.get("/health").status_code,401)
        self.assertEqual(self.client.get("/health",headers=HEADERS).status_code,200)

    def test_browser_origin_denied(self):
        self.assertEqual(self.client.get("/windows",headers={**HEADERS,"Origin":"https://example.com"}).status_code,403)

    def test_approval_flow(self):
        r=self.client.post("/tasks",json={"prompt":"open notepad","mode":"agent"},headers=HEADERS)
        self.assertEqual(r.status_code,200)
        s=r.json()
        self.assertEqual(s["status"],"approval")
        self.assertEqual(self.driver.events,[])
        r=self.client.post("/tasks/"+s["id"]+"/approve",json={"revision":s["revision"]},headers=HEADERS)
        self.assertEqual(r.json()["status"],"completed")
        self.assertEqual(self.driver.events,[("launch","notepad")])

    def test_stop_idle(self):
        self.assertIsNone(self.client.post("/stop",headers=HEADERS).json())

    def test_shutdown_requires_authentication(self):
        called=[]
        self.client.app.state.shutdown_callback=lambda:called.append(True)
        self.assertEqual(self.client.post('/shutdown').status_code,401)
        self.assertEqual(called,[])
        self.assertEqual(self.client.post('/shutdown',headers=HEADERS).json(),{'status':'closing'})
        self.assertEqual(called,[True])

    def test_task_validation(self):
        r=self.client.post("/tasks",json={"prompt":"test","share_screen":True},headers=HEADERS)
        self.assertEqual(r.status_code,422)

    def test_websocket_auth(self):
        with self.client.websocket_connect("/events") as ws:
            ws.send_text(TOKEN)
            self.assertIsNone(ws.receive_json())

    def tearDown(self):
        self.client.close()
