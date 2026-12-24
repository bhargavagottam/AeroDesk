export type Ref = { hwnd: number; pid: number }
export type WindowInfo = { ref: Ref; title: string; bounds: { left: number; top: number; right: number; bottom: number } }
export type Request = { prompt: string; mode: 'guide' | 'agent'; target: Ref | null; share_screen: boolean; share_controls: boolean }
export type Action = { kind: string; target?: Ref; x?: number; y?: number; text?: string; key?: string; app?: string; delta?: number }
export type Point = { x: number; y: number }
export type Task = { id: string; status: string; message: string; revision: number; step: number; action: Action | null; marker: Point | null; history: string[]; engine: string; mode: string }
export type Health = { status: string; engine: string; model_configured: boolean; voice_configured: boolean; voice_provider?: string }
export type AssistantTask = {id:string; status:string; message:string; revision:number; step:number; history:string[]; finished?:boolean}
export interface Aero {
  health(): Promise<Health>; windows(): Promise<WindowInfo[]>; current(): Promise<Task | null>
  start(request: Request): Promise<Task>; approve(id: string, revision: number): Promise<Task>
  next(id: string, revision: number): Promise<Task>; stop(): Promise<Task | null>
  marker(point: Point): Promise<void>; clearMarker(): Promise<void>
  transcribe(bytes: Uint8Array): Promise<{text: string}>; hide(): Promise<void>
  expand(value:boolean):Promise<void>
  close():Promise<void>
  onState(callback: (task:Task|null)=>void): ()=>void
  assistantStart(prompt:string):Promise<AssistantTask>
  assistantCurrent():Promise<AssistantTask|null>
  assistantApprove(id:string,revision:number):Promise<AssistantTask>
  assistantStop():Promise<AssistantTask|null>
}
declare global { interface Window { aero: Aero } }
