import React,{useRef,useState} from 'react'
import {Link,useParams} from 'react-router-dom'
import {Plus} from 'lucide-react'
import {api,get,all,useData,State,Title,Table,Badge,Field,Dialog,values,useAction,ErrorNote,label} from './shared'

const singular={suppliers:'supplier',products:'product',orders:'purchase order',shipments:'shipment'}
const columns={suppliers:['code','name','location','active'],products:['sku','name','category','price'],
  orders:['number','supplier_id','ordered_at','status'],shipments:['tracking_number','origin','destination','status','expected_at']}
const catalogFields={suppliers:['code','name','location','contact_email'],products:['sku','name','category','price']}
const canProcure=r=>['Admin','Procurement Manager'].includes(r)
const canShip=r=>['Admin','Supply Chain Manager'].includes(r)
function RecordForm({kind,row,onDone,onClose}) {
  const act=useAction(), [lines,setLines]=useState([0]), [next,setNext]=useState(1)
  const data=useData(()=>kind==='orders'?Promise.all([all('/suppliers'),all('/products')]):kind==='shipments'?all('/orders'):Promise.resolve(null),[kind])
  function submit(e) {
    const v=values(e)
    act.run(async()=>{
      let body=v
      if (kind==='orders') body={number:v.number,supplier_id:Number(v.supplier_id),items:lines.map(i=>({product_id:Number(v['product'+i]),quantity:Number(v['quantity'+i])}))}
      if (kind==='shipments') body={...v,order_id:Number(v.order_id),expected_at:new Date(v.expected_at).toISOString()}
      if (kind==='suppliers' && !body.contact_email) body.contact_email=null
      if (row) await api.put('/'+kind+'/'+row.id,body)
      else await api.post('/'+kind,body)
      onDone()
    })
  }
  return <Dialog title={(row?'Edit ':'Create ')+singular[kind]} onClose={onClose}><State resource={data}>{look=><form onSubmit={submit}>
    {catalogFields[kind]?.map(k=><Field key={k} name={k} required={k!=='contact_email'} initial={row?.[k]} type={k==='price'?'number':k==='contact_email'?'email':'text'} {...(k==='price'?{step:'.01',min:0}:{})}/>)}
    {kind==='orders' && <><Field name="number" title="Order number"/><Field name="supplier_id" title="Supplier" options={look[0].filter(s=>s.active).map(s=>[s.id,s.name])}/>
      {lines.map(i=><div key={i} className="line"><Field name={'product'+i} title="Product" options={look[1].map(p=>[p.id,p.sku+' · '+p.name])}/>
        <Field name={'quantity'+i} type="number" min="1" title="Quantity" initial="1"/>
        {lines.length>1 && <button type="button" onClick={()=>setLines(lines.filter(v=>v!==i))}>Remove</button>}</div>)}
      <button type="button" onClick={()=>{setLines([...lines,next]);setNext(next+1)}}>Add item</button></>}
    {kind==='shipments' && <><Field name="tracking_number"/><Field name="order_id" title="Purchase order" options={look.filter(o=>['Confirmed','Processing'].includes(o.status)).map(o=>[o.id,o.number])}/>
      <Field name="origin"/><Field name="destination"/><Field name="transport_mode" options={['Road','Rail','Sea','Air'].map(v=>[v,v])}/>
      <Field name="distance_km" type="number" min=".0001" step=".0001"/><Field name="expected_at" title="Expected delivery (local time)" type="datetime-local"/></>}
    <ErrorNote error={act.error}/><button disabled={act.busy} className="primary">Save {singular[kind]}</button></form>}</State></Dialog>
}

export function Records({kind,user}) {
  const resource=useData(()=>all('/'+kind),[kind]),[editing,setEditing]=useState(false),act=useAction()
  const canWrite=kind==='shipments'?canShip(user.role):canProcure(user.role)
  const cols=columns[kind].map((key,i)=>[key,label(key),r=>{
    if (!i) return <Link to={'/'+kind+'/'+r.id}>{r[key]}</Link>
    if (key==='active') return <Badge value={r.active?'Active':'Inactive'}/>
    if (key==='status') return <Badge value={r.status}/>
    return String(r[key]).replace('T',' ')
  }])
  if(canWrite && catalogFields[kind]) cols.push(['edit','Actions',r=><div className="actions"><button onClick={()=>setEditing(r)}>Edit</button>
    {(kind==='products'||r.active) && <button onClick={()=>{if(confirm((kind==='products'?'Delete ':'Deactivate ')+r.name+'?'))act.run(async()=>{await api.delete('/'+kind+'/'+r.id);resource.reload()})}}> {kind==='products'?'Delete':'Deactivate'}</button>}</div>])
  return <><Title title={kind==='orders'?'Purchase orders':label(kind)}>{canWrite&&<button className="primary" onClick={()=>setEditing(true)}><Plus size={16}/>Create {singular[kind]}</button>}</Title>
    <ErrorNote error={act.error}/><section className="panel"><State resource={resource}>{rows=><Table search rows={rows} cols={cols}/>}</State></section>
    {editing&&<RecordForm kind={kind} row={editing===true?null:editing} onClose={()=>setEditing(false)} onDone={()=>{setEditing(false);resource.reload()}}/>}</>
}

export function Details({kind,user}) {
  const {id}=useParams(),path='/'+kind+'/'+id, act=useAction()
  const resource=useData(async()=>{
    const row=await get(path)
    if(kind==='suppliers')return {row,performance:await get(path+'/performance'),orders:await all(path+'/orders')}
    if(kind==='products')return {row,inventory:await get(path+'/inventory')}
    if(kind==='shipments')return {row,events:await all(path+'/events'),history:await all('/predictions/history?shipment_id='+id)}
    return {row}
  },[path])
  return <><Link to={'/'+kind}>← {kind==='orders'?'Purchase orders':label(kind)}</Link><State resource={resource}>{d=>{
    const r=d.row
    return <><Title title={r.name || r.number || r.tracking_number}/><section className="panel"><h2>Record details</h2><dl className="details">{Object.entries({...r,...d.inventory,...d.performance}).filter(([k])=>k!=='items').map(([k,v])=><div key={k}><dt>{label(k)}</dt><dd>{v==null?'—':String(v).replace('T',' ')}</dd></div>)}</dl></section>
    {d.orders&&<section className="panel"><h2>Order history</h2><Table rows={d.orders} cols={ [['number','Order',o=><Link to={'/orders/'+o.id}>{o.number}</Link>],['ordered_at'],['status']] }/></section>}
    {kind==='products' && <InventoryPanel product={r} user={user} onChanged={resource.reload}/>}
    {kind==='suppliers' && canProcure(user.role) && <QualityForm supplier={r} onChanged={resource.reload}/>}
    {r.items&&<section className="panel"><h2>Order items</h2><Table rows={r.items} cols={ [['product_id','Product',o=><Link to={'/products/'+o.product_id}>{o.product_id}</Link>],['quantity'],['unit_price']] }/></section>}
    {kind==='orders' && canProcure(user.role)&&['Pending','Confirmed','Processing'].includes(r.status)&&<form className="panel filters" onSubmit={e=>{
      const body=values(e);if(body.status==='Cancelled'&&!confirm('Cancel this order?'))return
      act.run(async()=>{await api.put(path,body);resource.reload()})
    }}><Field name="status" title="Order status" options={([...({Pending:['Confirmed'],Confirmed:['Processing'],Processing:[]}[r.status]),'Cancelled']).map(v=>[v,v])}/><button disabled={act.busy}>Update order</button></form>}
    {d.events&&<><section className="panel"><h2>Shipment events</h2><Table rows={d.events} cols={ [['occurred_at'],['status'],['location']] }/></section>
    {canShip(user.role)&&r.status!=='Delivered'&&<form className="panel filters" onSubmit={e=>{const body=values(e);act.run(async()=>{await api.put(path,body);resource.reload()})}}>
      <Field name="status" options={(r.status==='Dispatched'?['In transit','Delivered']:['Delivered']).map(v=>[v,v])}/><Field name="location"/><button disabled={act.busy}>Record event</button></form>}
    <section className="panel"><div className="title"><h2>Delay predictions</h2>{r.status!=='Delivered'&&<button disabled={act.busy} onClick={()=>act.run(async()=>{await api.post('/predictions/shipment-delay',{shipment_id:r.id});resource.reload()})}>Predict delay</button>}</div>
    <Table rows={d.history} cols={ [['created_at'],['risk','Risk',p=><Badge value={p.result.risk_level}/>],['probability','Delay probability',p=>(p.result.delay_probability*100).toFixed(1)+'%'],['model','Model',p=>p.result.model_version]] }/></section></>}
    <ErrorNote error={act.error}/></>
  }}</State></>
}

function QualityForm({supplier,onChanged}) {
  const act=useAction()
  return <form className="panel filters" onSubmit={e=>{
    const v=values(e)
    act.run(async()=>{await api.put('/suppliers/'+supplier.id+'/quality',{day:v.day,inspected:Number(v.inspected),defective:Number(v.defective)});onChanged()})
  }}><h2>Record inspection</h2><Field name="day" type="date" title="Inspection day"/><Field name="inspected" type="number" min="1"/>
  <Field name="defective" type="number" min="0"/><button disabled={act.busy}>Save inspection</button><ErrorNote error={act.error}/></form>
}

function InventoryPanel({product,user,onChanged}) {
  const act=useAction(), key=useRef(crypto.randomUUID()), [message,setMessage]=useState('')
  const data=useData(()=>Promise.all([all('/warehouses'),all('/inventory/movements?product_id='+product.id)]),[product.id])
  const canManage=['Admin','Supply Chain Manager'].includes(user.role)
  return <section className="panel"><h2>Inventory movements</h2><State resource={data}>{([warehouses,movements])=><>
    <Table rows={movements} cols={ [['occurred_at'],['warehouse_id','Warehouse',m=>warehouses.find(w=>w.id===m.warehouse_id)?.name || m.warehouse_id],['quantity_delta','Change'],['reason']] }/>
    {canManage && <><form onSubmit={e=>{
      const v=values(e)
      act.run(async()=>{await api.post('/inventory/movements',{product_id:product.id,warehouse_id:Number(v.warehouse_id),
        quantity_delta:Number(v.quantity_delta),reason:v.reason,request_id:key.current})
        key.current=crypto.randomUUID();setMessage('Inventory updated.');data.reload();onChanged()})
    }}><Field name="warehouse_id" title="Warehouse" options={warehouses.map(w=>[w.id,w.name])}/>
      <Field name="quantity_delta" title="Quantity change" type="number" step="1"/><Field name="reason"/>
      <button disabled={act.busy}>Record movement</button></form>
      <details><summary>Create warehouse</summary><form onSubmit={e=>{const v=values(e);act.run(async()=>{await api.post('/warehouses',v);setMessage('Warehouse created.');data.reload()})}}>
        <Field name="code" title="Warehouse code"/><Field name="name" title="Warehouse name"/><Field name="location" title="Warehouse location"/>
        <button disabled={act.busy}>Save warehouse</button></form></details></>}
    <ErrorNote error={act.error}/><p role="status">{message}</p></>}</State></section>
}
