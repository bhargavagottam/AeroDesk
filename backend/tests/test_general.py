import unittest
import time
from unittest.mock import patch
from io import BytesIO
import wave
from aerodesk.general import GeneralManager, GeneralRequest, Proposal, validate, safe_url, request_json, exact_launch, proposal_schema
from aerodesk.controller import DesktopError
from aerodesk.models import Bounds, WindowInfo, WindowRef, UIControl
from threading import Event
from test_controller import FakeDesktop, INFO, REF


class MultiDesktop(FakeDesktop):
    def __init__(self):
        super().__init__()
        self.browser=WindowInfo(ref=WindowRef(hwnd=101,pid=21),title="Browser",bounds=INFO.bounds)
        self.active=INFO
        self.catalog=[{"name":"Chrome","id":"chrome"},{"name":"Settings","id":"settings"},{"name":"Document editor","id":"editor"}]
    def installed_apps(self):return self.catalog
    def foreground_window(self):return self.active
    def windows(self):return [INFO,self.browser]
    def describe(self,target):
        if target==REF:return INFO
        if target==self.browser.ref:return self.browser
        raise DesktopError("Stale")
    def launch_installed(self,app,stop):
        self.events.append(("launch_installed",app["name"]))
        self.active=self.browser
    def activate(self,target,stop):
        self.active=self.describe(target)
        self.events.append(("activate",target))
    def navigate(self,target,url,stop):
        self.events.append(("navigate",target,url))
    def controls(self,target):return []
    def capture(self,target):return b"fake image"


def until(manager,statuses):
    for i in range(200):
        t=manager.snapshot()
        if t and t["status"] in statuses:return t
        time.sleep(.02)
    raise AssertionError(manager.snapshot())


class GeneralTests(unittest.TestCase):
    def test_exact_app_launch_does_not_call_model(self):
        d=MultiDesktop()
        m=GeneralManager(d,None,lambda *_:self.fail("Simple app launch should not need a model"))
        m.start(GeneralRequest(prompt="Open Chrome.",consent=True,excluded_hwnd=0))
        self.assertEqual(until(m,{"completed","error"})["status"],"completed")
        self.assertEqual(d.events,[("launch_installed","Chrome")])
        self.assertIsNone(exact_launch("Open Chrome and find shoes",d.catalog))

    def test_duplicate_builtin_app_uses_exact_builtin(self):
        apps=[{"name":"Notepad","id":"builtin:notepad"},{"name":"Notepad","id":"Windows.Notepad"}]
        self.assertEqual(exact_launch("Open Notepad",apps).app,0)

    def test_app_launch_uses_builtin_without_slow_catalog_and_verifies(self):
        d=MultiDesktop()
        d.builtin_apps=lambda:[{'name':'Notepad','id':'builtin:notepad'}]
        d.installed_apps=lambda:self.fail('Full discovery must not run for a builtin launch')
        d.verify_launch=lambda app,stop: d.browser
        m=GeneralManager(d,None)
        m.start(GeneralRequest(prompt='Open the note pad.',consent=True,excluded_hwnd=0))
        state=until(m,{'completed','error'})
        self.assertEqual(state['status'],'completed')
        self.assertIn('window verified',state['message'])
        self.assertEqual(d.events,[('launch_installed','Notepad')])

    def test_duplicate_command_does_not_cancel_inflight_task(self):
        d=MultiDesktop()
        m=GeneralManager(d,None,lambda *_:Proposal(kind='click',x=500,y=500,message='Click'))
        req=GeneralRequest(prompt='Click a button',consent=True,excluded_hwnd=0)
        m.start(req)
        old=until(m,{'approval'})
        repeat=m.start(GeneralRequest(prompt='Click a button.',consent=True,excluded_hwnd=0))
        self.assertEqual(repeat['id'],old['id'])
        self.assertEqual(repeat['status'],'approval')
        m.stop()

    def test_failed_window_verification_does_not_claim_completion(self):
        d=MultiDesktop()
        def fail(_app,_stop):raise DesktopError('No matching window')
        d.verify_launch=fail
        m=GeneralManager(d,None)
        m.start(GeneralRequest(prompt='Open Chrome',consent=True,excluded_hwnd=0))
        state=until(m,{'completed','error'})
        self.assertEqual(state['status'],'error')
        self.assertIn('No matching window',state['message'])

    def test_action_schema_requires_each_actions_fields(self):
        variants={v['properties']['kind']['enum'][0]:v for v in proposal_schema()['oneOf']}
        self.assertIn('app',variants['launch']['required'])
        self.assertIn('x',variants['click']['required'])
        self.assertIn('y',variants['click']['required'])
        self.assertNotIn('app',variants['finish']['properties'])
        self.assertTrue(all(not v['additionalProperties'] for v in variants.values()))

    def test_accessible_control_click_uses_actual_bounds(self):
        b=INFO.bounds
        control=UIControl(name='Open Search',control_type='Button',bounds=Bounds(left=b.left+1,top=b.top+1,right=b.left+21,bottom=b.top+21))
        action=validate(Proposal(kind='click_control',control=0,message='Open search'),{'active':INFO,'controls':[control]})
        self.assertEqual(action['kind'],'click')
        self.assertEqual((action['x'],action['y']),(b.left+10,b.top+10))
        self.assertFalse(action['confirm'])
        with self.assertRaises(DesktopError):validate(Proposal(kind='click_control',control=1,message='Open search'),{'active':INFO,'controls':[control]})

    def test_new_instruction_replaces_pending_approval(self):
        d=MultiDesktop()
        m=GeneralManager(d,None,lambda *_:Proposal(kind="click",x=500,y=500,message="Click"))
        m.start(GeneralRequest(prompt="Click a button",consent=True,excluded_hwnd=0))
        old=until(m,{"approval"})
        m.start(GeneralRequest(prompt="Open Chrome",consent=True,excluded_hwnd=0))
        self.assertEqual(until(m,{"completed","error"})["status"],"completed")
        self.assertNotEqual(m.snapshot()["id"],old["id"])
        self.assertEqual(d.events,[("launch_installed","Chrome")])
        with self.assertRaises(DesktopError):m.approve(old["id"],old["revision"])

    def test_ollama_native_structured_vision_request(self):
        from aerodesk.provider import CompatiblePlanner
        from unittest.mock import MagicMock
        import json
        planner=CompatiblePlanner(base_url="http://127.0.0.1:11434/v1",key="",model="qwen3-vl:4b-instruct",local=True)
        planner.opener=MagicMock()
        planner.opener.open.return_value.__enter__.return_value.read.return_value=b'{"message":{"content":"{}"}}'
        request_json(planner,[{"role":"user","content":[{"type":"text","text":"look"},{"type":"image_url","image_url":{"url":"data:image/png;base64,YQ=="}}]}],Proposal.model_json_schema())
        req=planner.opener.open.call_args.args[0]
        body=json.loads(req.data)
        self.assertEqual(req.full_url,"http://127.0.0.1:11434/api/chat")
        self.assertEqual(body["messages"][0]["images"],["YQ=="])
        self.assertEqual(body["format"],Proposal.model_json_schema())
        self.assertFalse(body["think"])

    def test_native_gemini_errors_and_payload(self):
        from aerodesk.provider import CompatiblePlanner
        from unittest.mock import MagicMock
        from urllib.error import HTTPError
        import json
        planner=CompatiblePlanner(base_url="https://generativelanguage.googleapis.com/v1beta/openai",key="fake-test-key",model="test-model",local=False)
        planner.opener=MagicMock()
        planner.opener.open.return_value.__enter__.return_value.read.return_value=b'{"candidates":[{"content":{"parts":[{"text":"{}"}]}}]}'
        self.assertEqual(request_json(planner,[{"role":"user","content":[{"type":"text","text":"look"}]}]),"{}")
        req=planner.opener.open.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/models/test-model:generateContent"))
        self.assertEqual(json.loads(req.data)["generationConfig"]["responseMimeType"],"application/json")
        planner.opener.open.side_effect=HTTPError(req.full_url,429,"quota",None,None)
        with self.assertRaisesRegex(DesktopError,"HTTP 429"):request_json(planner,[{"role":"user","content":"test"}])
    def test_dynamic_launch_and_navigation(self):
        d=MultiDesktop()
        actions=iter([Proposal(kind="launch",app=0,message="Open browser"),
                      Proposal(kind="navigate",url="https://example.org/search?q=shoes",message="Search"),
                      Proposal(kind="finish",message="Search results are ready")])
        m=GeneralManager(d,None,lambda *_:next(actions))
        m.start(GeneralRequest(prompt="Find shoes in the browser",consent=True,excluded_hwnd=0))
        result=until(m,{"completed","error"})
        self.assertEqual(result["status"],"completed")
        self.assertEqual(d.events,[("launch_installed","Chrome"),("navigate",d.browser.ref,"https://example.org/search?q=shoes")])

    def test_generic_focus_and_voice_approval(self):
        d=MultiDesktop()
        actions=iter([Proposal(kind="focus",window=1,message="Focus browser"),
                      Proposal(kind="type",text="test text",message="Enter text"),
                      Proposal(kind="finish",message="Review")])
        m=GeneralManager(d,None,lambda *_:next(actions))
        m.start(GeneralRequest(prompt="Write test text in browser",consent=True,excluded_hwnd=0))
        s=until(m,{"approval","error"})
        self.assertEqual(s["status"],"approval")
        self.assertNotIn(("type","test text"),d.events)
        with self.assertRaises(DesktopError):m.approve(s["id"],s["revision"]-1)
        m.approve(s["id"],s["revision"])
        self.assertEqual(until(m,{"completed","error"})["status"],"completed")
        self.assertIn(("type","test text"),d.events)

    def test_stop_pending_input(self):
        d=MultiDesktop()
        m=GeneralManager(d,None,lambda *_:Proposal(kind="click",x=500,y=500,message="Click"))
        m.start(GeneralRequest(prompt="Click a button",consent=True,excluded_hwnd=0))
        s=until(m,{"approval"})
        m.stop()
        with self.assertRaises(DesktopError):m.approve(s["id"],s["revision"])
        self.assertEqual(d.events,[])

    def test_unknown_app_and_bad_navigation(self):
        with self.assertRaises(DesktopError):validate(Proposal(kind="launch",app=5,message="Open"),{"apps":[]})
        for url in ["file:///C:/Windows","http://127.0.0.1/","https://user:secret@example.org","javascript:alert(1)"]:
            with self.assertRaises(DesktopError):safe_url(url)

    def test_routine_semantic_click_vs_risky(self):
        obs={"active":INFO,"controls":[UIControl(name="Search",control_type="Button",bounds=INFO.bounds)]}
        a=validate(Proposal(kind="click",x=500,y=500,message="Open search"),obs)
        self.assertFalse(a["confirm"])
        obs["controls"]=[UIControl(name="Buy now",control_type="Button",bounds=INFO.bounds)]
        self.assertTrue(validate(Proposal(kind="click",x=500,y=500,message="Continue"),obs)["confirm"])

    def test_window_excluded(self):
        d=MultiDesktop()
        def propose(user,obs,hist):
            self.assertNotIn(INFO,obs["windows"])
            self.assertIsNone(obs["active"])
            return Proposal(kind="finish",message="Ready")
        m=GeneralManager(d,None,propose)
        m.start(GeneralRequest(prompt="Inspect another app",consent=True,excluded_hwnd=REF.hwnd))
        self.assertEqual(until(m,{"completed","error"})["status"],"completed")

    def test_model_overwrites_general_input_rejected(self):
        with self.assertRaises(ValueError):Proposal(kind="navigate",url="https://example.org",app=0,message="bad")

    def test_gemini_voice_uses_wav_and_same_adapter(self):
        from aerodesk.gemini_voice import transcribe_gemini
        from types import SimpleNamespace
        planner=SimpleNamespace(url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
        buf=BytesIO()
        with wave.open(buf,"wb") as wav:
            wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000);wav.writeframes(b"\x00\x00"*1600)
        with patch("aerodesk.gemini_voice.request_json",return_value='{"text":"open browser"}') as mocked:
            self.assertEqual(transcribe_gemini(planner,buf.getvalue()),"open browser")
            self.assertEqual(mocked.call_args.args[1][0]["content"][1]["input_audio"]["format"],"wav")
