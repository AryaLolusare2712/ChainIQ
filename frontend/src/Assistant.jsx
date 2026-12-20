import React, { useState } from 'react'
import {api,all,useData,useAction,Title,ErrorNote,values} from './shared'

function Answer({ answer }) {
  const sections = [['MySQL facts', answer.mysql_facts], ['ML predictions', answer.ml_predictions],
    ['Recommendations', answer.recommendations]]
  return <article className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
    <small>{answer.provider === 'gemini' ? 'Prioritized by Gemini' : 'Local evidence report'}</small>
    {answer.note && <p>{answer.note}</p>}
    {sections.map(([title, rows]) => <section key={title}>
      <h3 className="font-semibold">{title}</h3>
      {title === 'Recommendations' && answer.recommendation_source === 'local_fallback' && <small>Selected from predefined advice</small>}
      {rows.length ? <ul className="list-disc pl-5">{rows.map((r, i) => <li key={i}>
        {r.ref && <b>{r.ref} </b>}{r.text} {r.evidence?.join(', ')}
        {answer.highlights.includes(r.ref) && <small> · Highlight</small>}
      </li>)}</ul> : <p className="text-slate-500">None in this report.</p>}
    </section>)}
  </article>
}


export default function Assistant() {
  const threads=useData(()=>all('/ai/conversations'),[])
  const [thread,setThread]=useState(null), [turns,setTurns]=useState([]), act=useAction()
  return <><Title title="Supply chain assistant" sub="Ask about operational records and saved model estimates."/>
    <section className="panel"><label>Conversation<select disabled={act.busy} value={thread ?? ''} onChange={e=>{
      const key=Number(e.target.value)||null
      act.run(async()=>{const rows=key?await all('/ai/conversations/'+key):[];setTurns(rows.reverse());setThread(key)})
    }}><option value="">New conversation</option>{threads.data?.map(t=><option key={t.id} value={t.id}>Conversation {t.id}</option>)}</select></label>
    <ErrorNote error={threads.error}/>
    {turns.map(t=><div className="turn" key={t.id}><h2>{t.question}</h2><Answer answer={t.answer}/></div>)}
    <form onSubmit={e=>{const form=e.currentTarget, fields=values(e);act.run(async()=>{
      const {data}=await api.post('/ai/chat',{...fields,conversation_id:thread})
      setThread(data.conversation_id);setTurns([...turns,{id:data.turn_id,question:fields.question,answer:data.answer}]);form.reset();threads.reload()
    })}}><label>Question<textarea required name="question" maxLength={1000} placeholder="Which suppliers have the highest delays?"/></label>
    <button className="primary" disabled={act.busy}>{act.busy?'Checking evidence…':'Ask assistant'}</button></form><ErrorNote error={act.error}/></section></>
}

