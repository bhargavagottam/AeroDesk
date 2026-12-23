import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { Action, Health, Task, WindowInfo } from './types'
import './styles.css'

const terminal = new Set(['completed','stopped','error'])
const actionLabel = (a: Action) => a.kind === 'launch' ? 'Open ' + a.app :
  a.kind === 'click' ? 'Click at (' + a.x + ', ' + a.y + ')' :
  a.kind === 'scroll' ? 'Scroll ' + (a.delta! < 0 ? 'down' : 'up') + ' at (' + a.x + ', ' + a.y + ')' :
  a.kind === 'type' ? 'Type the text below' : 'Press ' + (a.key || '')
function label(status: string) {
  return ({approval:'Awaiting approval', next:'Ready for next step', planning:'Planning', executing:'Executing', completed:'Ready', error:'Attention needed', stopped:'Stopped'} as Record<string,string>)[status] || status
}

function App() {
  const [health, setHealth] = useState<Health|null>(null)
  const [windows, setWindows] = useState<WindowInfo[]>([])
  const [selected, setSelected] = useState('')
  const [mode, setMode] = useState<'guide'|'agent'>('guide')
  const [prompt, setPrompt] = useState('')
  const [shareScreen, setShareScreen] = useState(false)
  const [shareControls, setShareControls] = useState(false)
  const [task, setTask] = useState<Task|null>(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [recording, setRecording] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const recorder = useRef<MediaRecorder|null>(null)
  const stream = useRef<MediaStream|null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>|null>(null)
  const chunks = useRef<Blob[]>([])
  const busy = pending || Boolean(task && !terminal.has(task.status))
  const target = windows.find(w => String(w.ref.hwnd) === selected)
  const apply = (next:Task|null) => setTask(prev => prev && next && prev.id === next.id && prev.revision > next.revision ? prev : next)

  async function refresh() {
    try { const [h,w] = await Promise.all([window.aero.health(),window.aero.windows()]); setHealth(h); setWindows(w); setError('') }
    catch(e) { setError(String(e)); }
  }
  useEffect(() => {
    let active = true
    const connect = async () => {
      for (let n=0;n<40 && active;n++) {
        try {
          const h=await window.aero.health()
          if (!active) return
          setHealth(h)
          setWindows(await window.aero.windows())
          return
        } catch { await new Promise(r=>setTimeout(r,500)) }
      }
      if(active) setError('Backend could not start. Check the Python setup and restart.')
    }
    connect()
    const unsubscribe = window.aero.onState(state => { if(active) apply(state) })
    const interval = setInterval(async () => {
      try { const state=await window.aero.current(); if(active) apply(state) } catch {}
    }, 800)
    return () => { active=false; unsubscribe(); clearInterval(interval); stream.current?.getTracks().forEach(t=>t.stop()); if(timer.current) clearTimeout(timer.current) }
  }, [])
  useEffect(() => {
    if (task?.marker) window.aero.marker(task.marker).catch(e=>setError(String(e)))
  }, [task?.id, task?.revision])

  async function run(fn:()=>Promise<Task|null>) {
    setPending(true); setError('')
    try { apply(await fn()) } catch (e) { setError(String(e)) } finally { setPending(false) }
  }
  function submit() {
    if (!prompt.trim() || busy || recording || transcribing) return
    run(()=>window.aero.start({prompt:prompt.trim(),mode,target:target?.ref||null,share_screen:shareScreen&&Boolean(target),share_controls:shareControls&&Boolean(target)}))
  }
  async function stop() {
    setError('')
    try { apply(await window.aero.stop()) } catch(e) { setError(String(e)) }
  }
  async function toggleMic() {
    if (recording) { recorder.current?.stop(); return }
    setError('')
    try {
      const source = await navigator.mediaDevices.getUserMedia({audio:true,video:false})
      stream.current = source
      const mic = new MediaRecorder(source, {mimeType: 'audio/webm'})
      recorder.current=mic; chunks.current=[]
      mic.ondataavailable = e=> { if(e.data.size) chunks.current.push(e.data) }
      mic.onstop = async()=> {
        source.getTracks().forEach(t=>t.stop())
        stream.current=null; setRecording(false)
        if(timer.current) clearTimeout(timer.current)
        setTranscribing(true)
        try {
          const bytes=new Uint8Array(await new Blob(chunks.current,{type:'audio/webm'}).arrayBuffer())
          const result=await window.aero.transcribe(bytes); setPrompt(result.text)
        } catch(e) { setError(String(e)) } finally { setTranscribing(false); chunks.current=[] }
      }
      mic.start(); setRecording(true)
      timer.current=setTimeout(()=>{if(mic.state==='recording') mic.stop()},20000)
    } catch(e) { stream.current?.getTracks().forEach(t=>t.stop()); setError(String(e)) }
  }
  function speak(text:string) {
    const voice=speechSynthesis.getVoices().find(v=>v.localService && v.lang.startsWith('en'))
    if(!voice) {setError('No local speech voice found.'); return}
    const utterance=new SpeechSynthesisUtterance(text); utterance.voice=voice
    speechSynthesis.cancel(); speechSynthesis.speak(utterance)
  }

  return <div className="shell">
    <header className="header">
      <div className="brand-mark"><span/><span/><span/></div>
      <div className="brand"><h1>AeroDesk<span>.</span></h1><p>Desktop assistant</p></div>
      <div className={'connection '+(health?'connected':'')}><i/>{health?'Local engine':'Connecting'}</div>
    </header>
    <main>
      <div className="hero">
        <div className="kicker">YOUR DESKTOP, IN FOCUS</div>
        <h2>What are we<br/>working on?</h2>
        <p>Ask for guidance or approve a desktop action.</p>
      </div>
      <div className="modes" role="group" aria-label="Mode">
        <button disabled={busy} className={mode==='guide'?'active':''} onClick={()=>setMode('guide')}><span>◎</span> Guide</button>
        <button disabled={busy} className={mode==='agent'?'active':''} onClick={()=>setMode('agent')}><span>↗</span> Agent</button>
      </div>
      <section className="panel">
        <div className="line"><label htmlFor="target">Target application</label><button className="text-btn" disabled={busy} onClick={refresh}>Refresh ↻</button></div>
        <select id="target" value={selected} disabled={busy} onChange={e=>{setSelected(e.target.value);setShareScreen(false);setShareControls(false)}}>
          <option value="">Choose a window (or run a local launch)</option>
          {windows.map(w=><option key={w.ref.hwnd} value={w.ref.hwnd}>{w.title}</option>)}
        </select>
        {target && <div className="consent">
          <label><input type="checkbox" checked={shareScreen} disabled={busy} onChange={e=>setShareScreen(e.target.checked)}/> Share selected screen crop with configured model</label>
          <label><input type="checkbox" checked={shareControls} disabled={busy} onChange={e=>setShareControls(e.target.checked)}/> Share accessibility control metadata</label>
          {(shareScreen||shareControls)&&<p>Use a disposable window. Overlaps and sensitive visible text may be shared.</p>}
        </div>}
        <label htmlFor="command">Your instruction</label>
        <textarea id="command" value={prompt} disabled={busy} onChange={e=>setPrompt(e.target.value)} placeholder={mode==='guide'?'How do I find this button?':'Open notepad'} maxLength={2000}/>
        <div className="composer">
          <button className={recording?'mic recording':'mic'} disabled={busy||transcribing||!health?.voice_configured} onClick={toggleMic} title="Record up to 20 seconds; transcript is reviewed before sending">{recording?'■ Stop recording':transcribing?'Transcribing…':'◉ Mic'}</button>
          <button className="primary" disabled={busy||!prompt.trim()||recording||transcribing||!health} onClick={submit}>{pending?'Working…':'Start task'} <span>↗</span></button>
        </div>
        {!health?.model_configured && <p className="note">Offline commands work without an AI key. Select Agent and try “open notepad”.</p>}
      </section>
      {error && <div className="notice" role="alert">{error}</div>}
      {task && <section className="activity">
        <div className="line"><span className={'status '+task.status}><i/>{label(task.status)}</span><span className="muted">Step {task.step}/8</span></div>
        <p className="message">{task.message}</p>
        {task.action && task.status==='approval' && <div className="approval">
          <strong>{actionLabel(task.action)}</strong>
          {task.action.target && <small>Window {task.action.target.hwnd} · PID {task.action.target.pid}</small>}
          {task.action.kind==='type' && <pre>{task.action.text}</pre>}
          <p>Confirm this exact input. It may change the target application.</p>
          <div className="actions"><button className="secondary" onClick={stop}>Deny</button><button className="primary" disabled={pending} onClick={()=>run(()=>window.aero.approve(task.id,task.revision))}>Allow once</button></div>
        </div>}
        {task.status==='next'&&<button className="primary full" disabled={pending} onClick={()=>run(()=>window.aero.next(task.id,task.revision))}>Observe result & continue ↗</button>}
        {task.marker&&<button className="secondary full" onClick={()=>window.aero.marker(task.marker!).catch(e=>setError(String(e)))}>Show pointer again</button>}
        {task.history.length>0&&<details><summary>Action history</summary>{task.history.map((h,i)=><p key={i}>{h}</p>)}</details>}
        {task.status==='completed'&&<button className="text-btn" onClick={()=>speak(task.message)}>Read aloud</button>}
      </section>}
      {busy&&<button className="stop" onClick={stop}>■ Stop task</button>}
    </main>
    <footer><div><i/>{health?.engine||'Starting engine'}</div><span>Ctrl + Alt + Esc to stop</span><button title="Hide panel (Ctrl+Alt+Space to summon)" onClick={()=>window.aero.hide()}>Hide</button></footer>
  </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
