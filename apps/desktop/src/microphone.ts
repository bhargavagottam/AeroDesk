/** Locally segment utterances; only speech segments go to configured transcription. */
export class Microphone {
  private context:AudioContext|null=null
  private stream:MediaStream|null=null
  private node:ScriptProcessorNode|null=null
  private source:MediaStreamAudioSourceNode|null=null
  private gain:GainNode|null=null
  private pre:Float32Array[]=[]
  private parts:Float32Array[]=[]
  private voiced=0
  private speechDuration=0
  private silence=0
  private recording=false
  private processing=false
  private closed=false
  constructor(private onAudio:(wav:Uint8Array)=>Promise<void>,private muted:()=>boolean){}
  async start(){
    this.stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false})
    // Native WebAudio resampling gives Whisper its preferred 16 kHz input.
    try { this.context=new AudioContext({sampleRate:16000}) }
    catch { this.context=new AudioContext() }
    await this.context.resume()
    this.source=this.context.createMediaStreamSource(this.stream)
    this.node=this.context.createScriptProcessor(2048,1,1)
    this.gain=this.context.createGain();this.gain.gain.value=0
    this.node.onaudioprocess=e=>this.receive(new Float32Array(e.inputBuffer.getChannelData(0)))
    this.source.connect(this.node);this.node.connect(this.gain);this.gain.connect(this.context.destination)
  }
  reset(){this.parts=[];this.pre=[];this.voiced=0;this.speechDuration=0;this.silence=0;this.recording=false}
  private receive(samples:Float32Array){
    if(this.closed||this.processing||this.muted()||!this.context){this.reset();return}
    const rate=this.context.sampleRate
    let sum=0;for(const s of samples)sum+=s*s
    const loud=Math.sqrt(sum/samples.length)>.014
    const duration=samples.length/rate
    if(!this.recording){
      this.pre.push(samples)
      while(this.pre.reduce((n,x)=>n+x.length,0)>rate*.35&&this.pre.length>1)this.pre.shift()
      this.voiced=loud?this.voiced+duration:0
      if(this.voiced>=.16){this.recording=true;this.parts=[...this.pre];this.pre=[];this.silence=0;this.speechDuration=this.voiced}
      return
    }
    this.parts.push(samples)
    if(loud)this.speechDuration+=duration
    this.silence=loud?0:this.silence+duration
    const length=this.parts.reduce((n,x)=>n+x.length,0)
    if(this.silence>0.72||length>rate*17){
      const valid=this.speechDuration>=.24
      const wav=valid?this.wav(this.parts,rate,length):null
      this.reset()
      if(!wav||length<rate*.35)return
      this.processing=true
      this.onAudio(wav).catch(()=>{}).finally(()=>{this.processing=false;this.reset()})
    }
  }
  private wav(parts:Float32Array[],rate:number,length:number):Uint8Array{
    const buf=new ArrayBuffer(44+length*2),v=new DataView(buf),bytes=new Uint8Array(buf)
    const word=(s:string,o:number)=>{for(let i=0;i<s.length;i++)bytes[o+i]=s.charCodeAt(i)}
    word('RIFF',0);v.setUint32(4,36+length*2,true);word('WAVE',8);word('fmt ',12)
    v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true)
    v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);word('data',36);v.setUint32(40,length*2,true)
    let o=44;for(const part of parts)for(const x of part){v.setInt16(o,Math.round(Math.max(-1,Math.min(1,x))*32767),true);o+=2}
    return bytes
  }
  close(){this.closed=true;this.reset();this.node?.disconnect();this.source?.disconnect();this.gain?.disconnect();this.stream?.getTracks().forEach(t=>t.stop());void this.context?.close()}
}
