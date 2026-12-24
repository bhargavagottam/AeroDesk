import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import type { AssistantTask, Health } from './types'
import { Microphone } from './microphone'
import './styles.css'

const terminal = new Set(['completed','stopped','error'])
const active = (task:AssistantTask|null) => Boolean(task && !terminal.has(task.status))
const clean = (value:string) => value.toLowerCase().replace(/[^a-z0-9 ]/g,'').trim()
const errorText = (e:unknown) => String(e).replace(/^Error: Error invoking remote method '[^']+': Error: /,'')
function App() {
  const [health,setHealth]=useState<Health|null>(null)
  const [listening,setListening]=useState(false)
  const [heard,setHeard]=useState('')
  const [task,setTask]=useState<AssistantTask|null>(null)
  const [status,setStatus]=useState('Connecting')
  const [error,setError]=useState('')
  const [speech,setSpeech]=useState(true)
  const [expanded,setExpanded]=useState(false)
  const [input,setInput]=useState('')
  const mic=useRef<Microphone|null>(null)
  const latest=useRef<AssistantTask|null>(null)
  const taskBusy=useRef(false)
  const speaking=useRef(false)
  const speechSeq=useRef(0)
  const requestEpoch=useRef(0)
  const lastSpoken=useRef({text:'',until:0})
  const lastAccepted=useRef({text:'',until:0})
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
    const seq=++speechSeq.current
    speechSynthesis.cancel()
    speaking.current=true;mic.current?.reset()
    lastSpoken.current={text:clean(text),until:Date.now()+15000}
    const u=new SpeechSynthesisUtterance(text.slice(0,500));u.voice=voice
    const finish=()=>{setTimeout(()=>{if(seq===speechSeq.current){speaking.current=false;mic.current?.reset()}},900)}
    u.onend=finish;u.onerror=finish
    speechSynthesis.speak(u)
  }
  function apply(next:AssistantTask|null) {
    const prev=latest.current
    if(prev&&next&&prev.id===next.id&&prev.revision>next.revision)return
    latest.current=next;setTask(next)
    if(next) {
      const key=next.id+':'+next.status+(next.status==='approval'?':'+next.revision:'')
      if(announced.current!==key&&['approval','completed'].includes(next.status)) {
        announced.current=key
        if(next.status==='approval')speak(next.message+'. Say allow to proceed.')
        else speak(next.message.startsWith('Opened ')?'Done.':next.message)
      }
    }
  }
  useEffect(()=>{
    let alive=true
    const init=async()=>{
      for(let n=0;n<40&&alive;n++){
        try {const h=await window.aero.health();if(!alive)return;setHealth(h);ready.current=true;setStatus(h.voice_configured?'Ready':'Voice not configured');return}
        catch{await new Promise(r=>setTimeout(r,500))}
      }
      if(alive)setError('Backend unavailable. Restart AeroDesk.')
    }
    init()
    let polling=false
    const interval=setInterval(async()=>{
      if(!ready.current||polling||taskBusy.current)return
      polling=true;const epoch=requestEpoch.current
      try{const state=await window.aero.assistantCurrent();if(alive&&!taskBusy.current&&epoch===requestEpoch.current)apply(state)}catch{}finally{polling=false}
    },500)
    return()=>{alive=false;clearInterval(interval);mic.current?.close();enabled.current=false;++speechSeq.current;speechSynthesis.cancel()}
  },[])
  async function stopTask() {
    ++requestEpoch.current
    const epoch=requestEpoch.current
    ++speechSeq.current;speechSynthesis.cancel();speaking.current=false;mic.current?.reset()
    try{const next=await window.aero.assistantStop();if(epoch===requestEpoch.current)apply(next);setStatus('Ready')}
    catch(e){setError(errorText(e))}
  }
  async function approve(current:AssistantTask) {
    const epoch=++requestEpoch.current
    try{const next=await window.aero.assistantApprove(current.id,current.revision);if(epoch===requestEpoch.current)apply(next)}
    catch(e){setError(errorText(e))}
  }
  async function route(text:string,source:'voice'|'text'='voice') {
    if(!text.trim())return
    const command=clean(text)
    if(['stop listening','aerodesk stop listening','go to sleep'].includes(command)) {
      enabled.current=false;mic.current?.close();mic.current=null;setListening(false);setStatus('Mic off');await stopTask();return
    }
    if(['stop','stop task','cancel','cancel task','aerodesk stop','aero desk stop','pause'].includes(command)){await stopTask();return}
    const current=latest.current
    if(current?.status==='approval'){
      if(['allow','yes','approve','allow once','go ahead'].includes(command)){await approve(current);return}
      if(['deny','no','reject'].includes(command)){await stopTask();return}
    }
    // A continuously listening microphone must not cancel a task because of its
    // own TTS, room conversation, or a duplicate transcription.
    if(source==='voice'){
      if(Date.now()<lastSpoken.current.until&&(command===lastSpoken.current.text||command.length>4&&lastSpoken.current.text.includes(command)))return
      if(['done','okay','ok','yes','no','thank you','thanks','you'].includes(command))return
      if(Date.now()<lastAccepted.current.until&&command===lastAccepted.current.text&&current?.status!=='error'&&current?.status!=='stopped')return
      const replacement=text.match(/^\s*(?:aerodesk|aero desk|instead|new command)[,:\s]+(.+)$/i)
      if(active(current)){
        if(!replacement)return
      }
      if(replacement)text=replacement[1].trim()
    }
    if(taskBusy.current)return
    lastAccepted.current={text:clean(text),until:Date.now()+8000}
    setHeard(text);setError('')
    taskBusy.current=true
    const epoch=++requestEpoch.current
    try{const next=await window.aero.assistantStart(text);if(epoch===requestEpoch.current)apply(next);setStatus('Working')}
    catch(e){setError(errorText(e))}
    finally{taskBusy.current=false}
  }
  routeRef.current=route
  async function toggle() {
    if(enabled.current){
      enabled.current=false;mic.current?.close();mic.current=null;setListening(false);setStatus('Mic off');await stopTask();return
    }
    if(!health?.voice_configured||!ready.current)return
    setError('')
    try{
      enabled.current=true
      const instance=new Microphone(async audio=>{
        if(!enabled.current||speaking.current)return
        setStatus('Transcribing')
        try{
          const result=await window.aero.transcribe(audio)
          if(enabled.current&&!speaking.current&&result.text.trim())await routeRef.current(result.text)
        }catch(e){setError(errorText(e))}
        finally{if(enabled.current)setStatus('Listening')}
      },()=>speaking.current||!enabled.current)
      mic.current=instance
      await instance.start()
      if(enabled.current){setListening(true);setStatus('Listening')}else instance.close()
    }catch(e){mic.current?.close();mic.current=null;enabled.current=false;setListening(false);setError(errorText(e))}
  }
  const label=error||task?.status==='error'?'Check details':task?.status==='approval'?'Say allow':active(task)?task?.status==='switching'?'Switching':task?.status==='executing'?task.message:'Planning':listening?status==='Transcribing'?'Hearing you':task?.status==='completed'?'Done · listening':task?.status==='stopped'?'Stopped · ready':'Listening':health?health.voice_configured?'Mic off':'Set up voice':'Connecting'
  const detail=error||task?.message||heard||'Press the microphone to listen.'
  useEffect(()=>{
    if(error||task?.status==='error'||task?.status==='approval'){
      setExpanded(true);void window.aero.expand(true)
    }
  },[error,task?.status])
  function showDetails(){const next=!expanded;setExpanded(next);void window.aero.expand(next)}
  function closeApp(){
    enabled.current=false;mic.current?.close();mic.current=null;setListening(false)
    ++requestEpoch.current;++speechSeq.current;speechSynthesis.cancel()
    void window.aero.close().catch(e=>setError(errorText(e)))
  }
  return <main className={expanded?'expanded':''}>
    <div className="dock">
      <div className="dockstate" title={detail}><div className={'dot '+(listening?'live':'')}/><div><strong>AeroDesk</strong><small>{label}</small></div></div>
      <button className={'mic '+(listening?'on':'')} disabled={!health?.voice_configured} onClick={toggle} aria-label={listening?'Stop listening':'Start listening'} title={listening?'Stop listening':'Start listening'}>
        {listening?<div className="wave"><i/><i/><i/><i/><i/></div>:<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3M9 22h6"/></svg>}
      </button>
      <div className="dockactions"><button className="quiet" title="Stop task (Ctrl+Alt+Esc)" onClick={stopTask} aria-label="Stop task">■</button><button className="quiet" title="Details and settings" onClick={showDetails} aria-expanded={expanded}>{expanded?'⌄':'···'}</button><button className="quiet close" title="Close AeroDesk" onClick={closeApp} aria-label="Close AeroDesk">×</button></div>
    </div>
    {expanded&&<section className="details">
      <div className="summary" title={detail}>{detail}</div>
      {heard&&<div className="heard">{heard}</div>}
      {task?.status==='approval'&&<div className="approve"><button onClick={()=>approve(task)}>Allow once</button><button onClick={stopTask}>Stop</button></div>}
      <label><input type="checkbox" checked={speech} onChange={e=>setSpeech(e.target.checked)}/> Spoken responses</label>
      <div className="fallback"><input value={input} placeholder="Optional text command" onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&input.trim()){route(input,'text');setInput('')}}}/><button onClick={()=>{if(input.trim()){route(input,'text');setInput('')}}}>Go</button></div>
      <small>{health?.voice_provider==='local'?'Local speech':health?.voice_provider==='gemini'?'Gemini speech':'Voice not configured'} · Ctrl+Alt+Esc stops</small>
    </section>}
  </main>
}
createRoot(document.getElementById('root')!).render(<App/>)

