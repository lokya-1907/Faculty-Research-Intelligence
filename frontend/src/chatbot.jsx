import React,{useEffect,useRef,useState} from 'react';
import {Bot,ChevronDown,LoaderCircle,MessageCircle,Send,Sparkles,Trash2,X} from 'lucide-react';
import './chatbot.css';

const WELCOME="Hello! I'm ResearchPulse AI. How can I help you today?";
const SUGGESTIONS=[
 'Who has the highest Google Scholar citations?',
 'Find faculty researching cybersecurity.',
 'Explain the h-index.',
];

export function ResearchPulseChat({apiFetch}){
 const [open,setOpen]=useState(false);
 const [input,setInput]=useState('');
 const [busy,setBusy]=useState(false);
 const [messages,setMessages]=useState([{id:'welcome',role:'assistant',content:WELCOME}]);
 const bottomRef=useRef(null);
 const inputRef=useRef(null);

 useEffect(()=>{
  if(open)inputRef.current?.focus();
 },[open]);
 useEffect(()=>{
  bottomRef.current?.scrollIntoView({behavior:'smooth',block:'end'});
 },[messages,busy,open]);
 useEffect(()=>{
  if(!open)return undefined;
  const closeOnEscape=event=>{if(event.key==='Escape')setOpen(false)};
  window.addEventListener('keydown',closeOnEscape);
  return()=>window.removeEventListener('keydown',closeOnEscape);
 },[open]);

 const send=async value=>{
  const message=value.trim();
  if(!message||busy)return;
  const history=messages.filter(item=>item.id!=='welcome').slice(-8).map(({role,content})=>({role,content}));
  setMessages(previous=>[...previous,{id:`user-${Date.now()}`,role:'user',content:message}]);
  setInput('');
  setBusy(true);
  try{
   const response=await apiFetch('/api/v1/chat',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({message,conversation_history:history}),
   });
   const result=await response.json();
   if(!response.ok)throw new Error(result.detail||'The assistant could not answer right now.');
   setMessages(previous=>[...previous,{id:`assistant-${Date.now()}`,role:'assistant',content:result.reply,sources:result.sources||[]}]);
  }catch(error){
   setMessages(previous=>[...previous,{id:`error-${Date.now()}`,role:'assistant',content:error.message,isError:true}]);
  }finally{
   setBusy(false);
  }
 };

 const submit=event=>{
  event.preventDefault();
  send(input);
 };

 return <div className="research-chat">
  <section className={`research-chat-panel${open?' is-open':' is-closed'}`} aria-label="ResearchPulse AI Assistant" aria-hidden={!open} inert={!open}>
   <header className="research-chat-header">
    <div className="research-chat-brand"><span className="research-chat-avatar"><Bot size={19}/></span><div><strong>ResearchPulse AI Assistant</strong><small>Research data and general questions</small></div></div>
    <div className="research-chat-tools">
     <button type="button" className="research-chat-icon-button" onClick={()=>setMessages([{id:'welcome',role:'assistant',content:WELCOME}])} aria-label="Clear conversation" title="Clear conversation" disabled={busy}><Trash2 size={16}/></button>
     <button type="button" className="research-chat-icon-button" onClick={()=>setOpen(false)} aria-label="Close assistant"><ChevronDown size={19}/></button>
    </div>
   </header>
   <div className="research-chat-messages" role="log" aria-live="polite" aria-relevant="additions text">
    {messages.map(item=><article key={item.id} className={`research-chat-message ${item.role}${item.isError?' is-error':''}`}>
     {item.role==='assistant'&&<span className="research-chat-message-avatar"><Sparkles size={14}/></span>}
     <div className="research-chat-bubble"><p>{item.content}</p>
      {item.sources?.length>0&&<div className="research-chat-sources"><span>Sources</span>{item.sources.slice(0,5).map((source,index)=><a key={`${source.label}-${index}`} href={source.url&&/^https?:\/\//i.test(source.url)?source.url:undefined} target="_blank" rel="noreferrer">{source.label}{source.captured_at?` · ${source.captured_at.slice(0,10)}`:''}</a>)}</div>}
     </div>
    </article>)}
    {messages.length===1&&!busy&&<div className="research-chat-suggestions"><span>Suggested questions</span>{SUGGESTIONS.map(suggestion=><button type="button" key={suggestion} onClick={()=>send(suggestion)}>{suggestion}</button>)}</div>}
    {busy&&<div className="research-chat-message assistant"><span className="research-chat-message-avatar"><Sparkles size={14}/></span><div className="research-chat-bubble research-chat-typing"><LoaderCircle size={15}/><span>ResearchPulse AI is thinking</span><i/><i/><i/></div></div>}
    <div ref={bottomRef}/>
   </div>
   <form className="research-chat-compose" onSubmit={submit}>
    <label className="research-chat-input-label" htmlFor="researchpulse-chat-input">Message ResearchPulse AI</label>
    <textarea id="researchpulse-chat-input" ref={inputRef} value={input} onChange={event=>setInput(event.target.value)} onKeyDown={event=>{if(event.key==='Enter'&&!event.shiftKey){event.preventDefault();submit(event)}}} placeholder="Ask about faculty, metrics, or anything else..." rows={1} maxLength={2000} disabled={busy}/>
    <button type="submit" className="research-chat-send" disabled={!input.trim()||busy} aria-label="Send message">{busy?<LoaderCircle size={17} className="research-chat-spin"/>:<Send size={17}/>}</button>
    <small>Enter to send · Shift+Enter for a new line</small>
   </form>
  </section>
  <button type="button" className={`research-chat-launcher${open?' is-open':''}`} onClick={()=>setOpen(value=>!value)} aria-label={open?'Close ResearchPulse AI Assistant':'Open ResearchPulse AI Assistant'} aria-expanded={open}>
   {open?<X size={21}/>:<MessageCircle size={22}/>}
  </button>
 </div>;
}
