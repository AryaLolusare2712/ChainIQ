import React,{useState} from 'react'
import {Link} from 'react-router-dom'
import {RefreshCw} from 'lucide-react'
import {api,get,all,useData,useAction,State,Title,ErrorNote,Badge,Field,Table,values} from './shared'

export function Planning({risk=false,user}) {
  const endpoint='/predictions/'+(risk?'supplier-risk':'demand'), field=risk?'supplier_id':'product_id'
  const resource=useData(()=>Promise.all([all(risk?'/suppliers':'/products'),all(endpoint+'/history')]),[endpoint])
  const act=useAction(), [notice,setNotice]=useState('')
  const yesterday=new Date(Date.now()-86400000).toISOString().slice(0,10)
  return <><Title title={risk?'Supplier risk':'Demand forecasting'} sub={risk?'Estimate delivery risk over the next 28 days.':'Forecast purchased units over the next 7, 30 or 90 days.'}/>
    {risk && <p className="notice">Supplier-risk estimates are based on historical data. Validate the model on your own operations before relying on its estimates.</p>}
    <State resource={resource}>{([entities,history])=>{
      const names=new Map(entities.map(r=>[r.id,r.name]))
      return <><form className="panel filters" onSubmit={e=>{
        const body=values(e);body[field]=Number(body[field]);if(body.horizon_days)body.horizon_days=Number(body.horizon_days);else delete body.horizon_days
        act.run(async()=>{setNotice('');await api.post(endpoint,body);setNotice('Saved to prediction history.');resource.reload()})
      }}><Field name={field} title={risk?'Supplier':'Product'} options={entities.map(r=>[r.id,r.name])}/>
      <Field name="as_of" title="History through" type="date" initial={yesterday} min={yesterday} max={yesterday}/>
      <p>Uses current records for completed days through {yesterday}, including corrections entered later.</p>
      {!risk&&<label>Horizon<select name="horizon_days"><option value="">All horizons</option>{[7,30,90].map(h=><option key={h} value={h}>{h} days</option>)}</select></label>}
      <button className="primary" disabled={act.busy}>{risk?'Estimate risk':'Run forecast'}</button></form>
      {!risk && ["Admin","Supply Chain Manager"].includes(user.role) && <DemandUpload entities={entities} onSaved={resource.reload}/>}<ErrorNote error={act.error}/>{notice&&<p role="status" className="notice">{notice}</p>}
      <section className="panel"><h2>Prediction history</h2><Table search rows={history} cols={[
        [field,risk?'Supplier':'Product',r=><Link to={(risk?'/suppliers/':'/products/')+r[field]}>{names.get(r[field])}</Link>],
        ['as_of','History through',r=>risk?r.result.as_of:r.as_of],
        ...(risk?[['risk','Risk level',r=><Badge value={r.result.risk_level}/>],['probability','High-risk probability',r=>(r.result.probabilities.High*100).toFixed(1)+'%'],
          ['rates','Late rate · previous → recent',r=>[r.features.previous_late_rate,r.features.late_rate_28d].map(v=>(v*100).toFixed(1)+'%').join(' → ')],
          ['evaluation','Test high-risk recall',r=>r.result.evaluation?.test_high_risk_recall != null?(r.result.evaluation.test_high_risk_recall*100).toFixed(1)+'%':'Not recorded']]
          :[['horizon_days','Horizon (days)'],['predicted_quantity','Forecast units',r=>Number(r.predicted_quantity).toLocaleString(undefined,{maximumFractionDigits:2})]]),
        ['model_version_id','Model ID']
      ]}/></section></>
    }}</State></>
}

export function Alerts({user}) {
  const resource=useData(()=>all('/alerts'),[]), act=useAction(),[status,setStatus]=useState('Open')
  const manage=user.role!=='Analyst'
  return <><Title title="Alerts" sub="Operational exceptions and model warnings.">{manage&&<button disabled={act.busy} onClick={()=>act.run(async()=>{await api.post('/alerts/refresh');resource.reload()})}><RefreshCw size={16}/> Check now</button>}</Title>
    <section className="panel"><div className="tabs">{['Open','Resolved','All'].map(s=><button className={s===status?'selected':''} key={s} onClick={()=>setStatus(s)}>{s}</button>)}</div>
    <ErrorNote error={act.error}/><State resource={resource}>{rows=><Table search rows={rows.filter(r=>status==='All'||Boolean(r.resolved_at)===(status==='Resolved'))} cols={[
      ['severity','Severity',r=><Badge value={r.severity}/>],['category'],['description'],['created_at','Created (UTC)',r=>r.created_at.replace('T',' ')],
      ['record','Record',r=>r.shipment_id?<Link to={'/shipments/'+r.shipment_id}>Shipment {r.shipment_id}</Link>:r.supplier_id?<Link to={'/suppliers/'+r.supplier_id}>Supplier {r.supplier_id}</Link>:<Link to={'/products/'+r.product_id}>Product {r.product_id}</Link>],
      ['resolved_at','Status',r=>r.resolved_at?<Badge value="Resolved"/>:manage?<button disabled={act.busy} onClick={()=>act.run(async()=>{await api.put('/alerts/'+r.id+'/resolve');resource.reload()})}>Resolve</button>:<Badge value="Open"/>]
    ]}/>}</State></section></>
}

export function Profile({user,setUser}) {
  const act=useAction(),[note,setNote]=useState('')
  return <><Title title="Profile & settings"/><section className="panel"><h2>Account details</h2><p className="notice">{user.role} · User {user.id}</p>
    <form onSubmit={e=>{const body=values(e);act.run(async()=>{setUser((await api.put('/auth/me',body)).data);setNote('Email updated.')})}}>
    <Field name="email" type="email" initial={user.email}/><button disabled={act.busy}>Save changes</button></form>
    {user.role==='Admin'&&<form onSubmit={e=>{const v=values(e);act.run(async()=>{await api.put('/auth/users/'+v.id+'/role',{role:v.role});setUser(await get('/auth/me'));setNote('Role updated.')})}}>
      <h2>Assign access</h2><Field name="id" title="User ID" type="number" min="1"/><Field name="role" options={['Admin','Supply Chain Manager','Procurement Manager','Analyst'].map(v=>[v,v])}/>
      <button disabled={act.busy}>Update role</button></form>}
    {user.role==='Admin'&&<form onSubmit={e=>{const form=e.currentTarget, v=values(e);act.run(async()=>{await api.post('/auth/users',v);form.reset();setNote('User created.')})}}>
      <h2>Create user</h2><Field name="email" title="New user email" type="email"/><Field name="password" title="Temporary password" type="password" minLength={12}/>
      <Field name="role" options={['Analyst','Supply Chain Manager','Procurement Manager','Admin'].map(v=>[v,v])}/>
      <button disabled={act.busy}>Create user</button></form>}
    <ErrorNote error={act.error}/><p role="status">{note}</p></section></>
}

function DemandUpload({entities,onSaved}) {
  const action=useAction(), [file,setFile]=useState(null), [done,setDone]=useState('')
  return <form className="panel" onSubmit={e=>{
    const fields=values(e)
    action.run(async()=>{
      setDone('')
      const lines=(await file.text()).replace(/\r/g,'').trim().split('\n')
      if (lines.shift()?.trim().toLowerCase() !== 'day,quantity') throw new Error('CSV header must be day,quantity')
      const observations=lines.map(line=>{
        const parts=line.split(',')
        if(parts.length!==2 || !/^\d{4}-\d{2}-\d{2}$/.test(parts[0].trim()) || !/^\d+$/.test(parts[1].trim())) throw new Error('Each row must contain a date and non-negative integer')
        return {day:parts[0].trim(),quantity:Number(parts[1].trim())}
      })
      await api.put('/predictions/demand/observations',{product_id:Number(fields.product_id),observations})
      setDone('Demand observations saved.');onSaved()
    })
  }}><h2>Import daily demand</h2><Field name="product_id" title="Product for import" options={entities.map(r=>[r.id,r.name])}/>
  <label>CSV file<input type="file" accept=".csv,text/csv" required onChange={e=>setFile(e.target.files[0])}/></label>
  <p>Header day,quantity. Include zero-demand days.</p><button disabled={action.busy}>Import demand</button><ErrorNote error={action.error}/><p role="status">{done}</p></form>
}
