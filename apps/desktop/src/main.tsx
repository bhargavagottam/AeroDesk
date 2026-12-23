import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { AssistantTask, Health } from './types'
import { Microphone } from './microphone'
import './styles.css'

const terminal = new Set(['completed','stopped','error'])
const active = (task:AssistantTask|null) => Boolean(task && !terminal.has(task.status))
const clean = (value:string) => value.toLowerCase().replace(/[^a-z0-9 ]/g,'').trim()

function App() {
  const [health,setHealth]=useState<Health|null>(null)
  const [listening,setListening]=useState(false)
  const [heard,setHeard]=useState('')
  const [task,setTask]=useState<AssistantTask|null>(null)
  const [status,setStatus]=useState('Connect and start listening')
  const [error,setError]=useState('')
  const [speech,setSpeech]=useState(true)
  const [input,setInput]=useState('')
  const mic=useRef<Microphone|null>(null)
  const latest=useRef<AssistantTask|null>(null)
  const taskBusy=useRef(false)
  const speaking=useRef(false)
  const speechEnabled=useRef(true)
  speechEnabled.current=speech
  const ready=useRef(false)
  const enabled=useRef(false)
  const announced=useRef('')
  const routeRef=useRef<(text:string)=>Promise<void>>(async()=>{})

  function speak(text:string) {
    if(!speechEnabled.current || !('speechSynthesis' in window)) return
    const voice=speechSynthesis.getVoices().find(v=>v.localService&&v.lang.startsWith('en'))
    if(!voice) return
    speechSynthesis.cancel()
    speaking.current=true; mic.current?.reset()
    const u=new SpeechSynthesisUtterance(text.slice(0,900)); u.voice=voice
    const finish=()=>{setTimeout(()=>{speaking.current=false; mic.current?.reset()},300)}
    u.onend=finish;u.onerror=finish
    speechSynthesis.speak(u)
  }
  function apply(next:AssistantTask|null) {
    const prev=latest.current
    if(prev && next && prev.id===next.id && prev.revision>next.revision) return
    latest.current=next; setTask(next)
    if(next) {
      const key=next.id+':'+next.revision
      if(announced.current!==key && ['approval','completed','error','stopped'].includes(next.status)) {
        announced.current=key
        if(next.status==='approval') speak(next.message+'. Say allow to proceed, or stop.')
        else speak(next.message)
      }
    }
  }
  useEffect(()=>{
    let alive=true
    const init=async()=>{
      for(let n=0;n<40&&alive;n++){
        try {
          const h=await window.aero.health()
          if(!alive) return
          setHealth(h);ready.current=true;setStatus(h.voice_configured?'Ready for voice commands':'Voice provider not configured');return
        } catch {await new Promise(r=>setTimeout(r,500))}
      }
      if(alive)setError('Backend unavailable. Check the setup and restart.')
    }
    init()
    const interval=setInterval(async()=>{
      try { const state=await window.aero.assistantCurrent();if(alive)apply(state)}catch{}
    },500)
    return ()=>{alive=false;clearInterval(interval);mic.current?.close();enabled.current=false;speechSynthesis.cancel()}
  },[])
  async function stopTask() {
    try {apply(await window.aero.assistantStop());setStatus('Ready for another command')}
    catch(e){setError(String(e))}
  }
  async function route(text:string) {
    if(!text.trim())return
    setHeard(text);setError('')
    const command=clean(text)
    if(['stop listening','aerodesk stop listening','go to sleep'].includes(command)) {
      enabled.current=false;mic.current?.close();mic.current=null;setListening(false);setStatus('Microphone off');await stopTask();return
    }
    if(['stop','stop task','cancel','cancel task','aerodesk stop','pause'].includes(command)) {await stopTask();return}
    const current=latest.current
    if(current?.status==='approval') {
      if(['allow','yes','approve','allow once','go ahead'].includes(command)) {
        try {apply(await window.aero.assistantApprove(current.id,current.revision))}catch(e){setError(String(e))}
      } else if(['deny','no','reject'].includes(command)) await stopTask()
      else speak('Say allow or stop to resolve the current action.')
      return
    }
    if(active(current)||taskBusy.current) {
      await stopTask()
      speak('Stopped. Repeat your new instruction when ready.')
      return
    }
    taskBusy.current=true
    try {apply(await window.aero.assistantStart(text));setStatus('Working on your request')}
    catch(e){setError(String(e));speak('I could not start that task.')}
    finally{taskBusy.current=false}
  }
  routeRef.current=route
  async function toggle() {
    if(listening) {
      enabled.current=false;mic.current?.close();mic.current=null;setListening(false);setStatus('Microphone off');await stopTask();return
    }
    if(!health?.voice_configured||!ready.current)return
    setError('')
    try {
      enabled.current=true
      const instance=new Microphone(async audio=>{
        if(!enabled.current||speaking.current)return
        setStatus('Transcribing…')
        try {
          const result=await window.aero.transcribe(audio)
          if(enabled.current&&!speaking.current&&result.text.trim())await routeRef.current(result.text)
        } catch(e){setError(String(e))}
        finally{if(enabled.current)setStatus('Listening')}
      },()=>speaking.current||!enabled.current)
      mic.current=instance
      await instance.start()
      setListening(true);setStatus('Listening')
    } catch(e){mic.current?.close();mic.current=null;enabled.current=false;setListening(false);setError(String(e))}
  }

  return <main>
    <header><div className="logo">A<span>.</span></div><div className="name">AeroDesk</div><div className={'status '+(listening?'live':'')}><i/>{listening?'Mic on':'Mic off'}</div><button className="quiet" title="Hide panel" onClick={()=>window.aero.hide()}>—</button></header>
    <section className="body">
      <button className={'mic '+(listening?'on':'')} disabled={!health?.voice_configured} onClick={toggle} aria-label={listening?'Stop listening':'Start listening'}>
        {listening?<div className="wave"><i/><i/><i/><i/><i/></div>:<span>◉</span>}
      </button>
      <h1>{listening?'Listening to you':'Start assistant'}</h1>
      <p className="sub">{health?.voice_provider==='gemini'?'Spoken requests and active-window observations go to Gemini.': 'Active-window observations go to your configured model.'} Press the microphone to opt in, and say “stop listening” to turn it off.</p>
      {heard&&<div className="heard"><span>You said</span>{heard}</div>}
      {task&&<div className={'task '+task.status}><div className="taskline"><i/>{task.status==='approval'?'Voice approval needed':task.status==='completed'?'Finished':task.status==='error'?'Needs attention':task.status==='stopped'?'Stopped':'Working'}<small>{task.step} steps</small></div><p>{task.message}</p>
      {task.status==='approval'&&<div className="approve"><button onClick={()=>window.aero.assistantApprove(task.id,task.revision).then(apply).catch(e=>setError(String(e)))}>Allow once</button><button onClick={stopTask}>Stop</button></div>}</div>}
      {error&&<div role="alert" className="error">{error}</div>}
      <p className="tiny">{status} · Ctrl + Alt + Esc to stop</p>
      {active(task)&&<button className="stop" onClick={stopTask}>■ Stop task</button>}
      <details><summary>Keyboard fallback &amp; settings</summary><label><input type="checkbox" checked={speech} onChange={e=>setSpeech(e.target.checked)}/> Speak responses</label><div className="fallback"><input value={input} placeholder="Optional text command" onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&input.trim()){route(input);setInput('')}}}/><button onClick={()=>{if(input.trim()){route(input);setInput('')}}}>Go</button></div></details>
    </section>
  </main>
}
createRoot(document.getElementById('root')!).render(<App/>)
