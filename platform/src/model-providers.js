import {readFileSync} from 'node:fs';
import {fail} from './store.js';
const profiles=JSON.parse(readFileSync(new URL('../../config/runtime.json',import.meta.url))).providers;
export function modelProviders(){
 const enabled=Object.entries(profiles).filter(([id])=>id==='ollama'?!!process.env.OLLAMA_BASE_URL:!!(process.env.LLM_API_KEY||process.env.GROQ_API_KEY));
 const requested=process.env.LLM_PROVIDER||'groq';
 return {options:enabled.map(([id,p])=>({id,label:p.label})),default:enabled.some(([id])=>id===requested)?requested:(enabled[0]?.[0]||requested)};
}
export function selectProvider(value){
 const available=modelProviders();
 const id=value||process.env.LLM_PROVIDER||(available.options.length?available.default:null);
 if(id&&!modelProviders().options.some(p=>p.id===id))fail(422,'The selected model provider is not configured.');
 return id;
}
