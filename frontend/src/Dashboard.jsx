import React, {useState} from 'react'
import {Link} from 'react-router-dom'
import {ResponsiveContainer, AreaChart, Area, BarChart, Bar, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip} from 'recharts'
import {Boxes, Building2, ClipboardList, Truck, CircleAlert, PackageCheck, Timer, ShieldAlert, Download, SlidersHorizontal} from 'lucide-react'
import {get,all,useData,State,Title,Table,Badge,Field,values} from './shared'

const metrics = [
 ['suppliers','Suppliers',Building2],['products','Products',Boxes],['orders','Purchase orders',ClipboardList],['active','Active shipments',Truck],
 ['delivered','Delivered',PackageCheck],['delayed','Late shipments',Timer],['high_risk','High-risk suppliers',ShieldAlert],['shortages','Predicted shortages',CircleAlert]]
const colors=['#007e71','#4973b1','#d9953c','#7c70b2']
function Plot({title,data,type='bar',series=['value']}) {
  return <section className="panel"><h2>{title}</h2>{!data.length ? <p className="empty">No matching observations.</p> :
    <div className="plot"><ResponsiveContainer width="100%" height="100%">
    {type==='pie'? <PieChart><Pie data={data} dataKey="value" nameKey="name" innerRadius="43%" outerRadius="70%" label={({value})=>value}>
      {data.map((r,i)=><Cell key={r.name} fill={colors[i%4]}/>)}</Pie><Tooltip/></PieChart> :
    type==='area'? <AreaChart data={data}><CartesianGrid vertical={false} strokeDasharray="3 4"/><XAxis dataKey="name"/><YAxis allowDecimals={false} width={30}/><Tooltip/>
      {series.map((k,i)=><Area key={k} type="monotone" dataKey={k} stroke={colors[i]} fill={colors[i]} fillOpacity={0.12} strokeWidth={2.5}/>)}</AreaChart> :
    <BarChart data={data}><CartesianGrid vertical={false} strokeDasharray="3 4"/><XAxis dataKey="name" tickFormatter={v=>String(v).slice(0,14)}/><YAxis width={32}/><Tooltip/>
      {series.map((k,i)=><Bar key={k} dataKey={k} fill={colors[i]} radius={[4,4,0,0]}/>)}</BarChart>}
    </ResponsiveContainer></div>}
    {!!data.length && <div className="legend">{(type==='pie'?data.map(r=>r.name):series.filter(k=>k!=='value')).map((k,i)=><span key={k}><i style={{background:colors[i%4]}}/>{k.replace('_',' ')}</span>)}</div>}</section>
}
export default function Dashboard({report=false}) {
  const [filters,setFilters]=useState({}),[open,setOpen]=useState(false)
  const lookups=useData(()=>Promise.all([all('/suppliers'),all('/products')]),[])
  const resource=useData(async()=>{const data=await get('/analytics/dashboard',filters); if(report) data.latest=await all('/analytics/shipments',filters); return data},[JSON.stringify(filters),report])
  return <><Title title={report?'Operations report':'Operations overview'} sub={report?'Printable summary of the selected order cohort.':'Shipment activity, supplier performance and inventory signals.'}>
    <button onClick={()=>setOpen(!open)}><SlidersHorizontal size={16}/> Filters{Object.keys(filters).length?' · '+Object.keys(filters).length:''}</button>
    {report?<button className="primary" disabled={!resource.data} onClick={()=>window.print()}><Download size={16}/>Print / save PDF</button>:<Link className="button primary" to="/reports">View reports</Link>}</Title>
    {open && <State resource={lookups}>{([ss,ps])=><form className="panel filters" onSubmit={e=>setFilters(Object.fromEntries(Object.entries(values(e)).filter(([,v])=>v)))}>
      <Field name="start" title="Ordered from" type="date" required={false} initial={filters.start}/><Field name="end" title="Ordered through" type="date" required={false} initial={filters.end}/>
      <Field name="supplier" required={false} options={ss.map(r=>[r.id,r.name])} initial={filters.supplier}/><Field name="product" required={false} options={ps.map(r=>[r.id,r.name])} initial={filters.product}/>
      <Field name="status" required={false} options={['Dispatched','In transit','Delivered'].map(v=>[v,v])} initial={filters.status}/><button>Apply filters</button></form>}</State>}
    <State resource={resource}>{d=><>{Object.keys(filters).length>0 && <p className="notice">Order cohort · {Object.entries(filters).map(([k,v])=>k+' '+v).join(' · ')}</p>}
    <div className="metrics">{metrics.map(([key,title,Icon])=><div className="metric" key={key}><span><Icon size={17}/>{title}</span><strong>{d.kpi[key]}</strong></div>)}</div>
    <div className="charts"><Plot title="Monthly shipment activity" data={d.trend} type="area" series={['shipments','delayed']}/>
    <Plot title="Shipment status" data={d.statuses} type="pie"/></div>
    <section className="panel"><h2>{report ? "All matching shipments" : "Recent shipments"}</h2><Table rows={d.latest} cols={shipCols} printAll={report}/></section>
    <div className="charts even"><Plot title="Supplier delivery performance" data={d.performance} series={['delivered','on_time']}/>
    <Plot title="Supplier risk distribution" data={d.risks} type="pie"/><Plot title="Inventory on hand" data={d.inventory}/>
    <Plot title="Latest 30-day demand forecasts" data={d.forecasts.filter(r=>r.horizon_days===30).map(r=>({...r,value:Number(r.value)}))}/></div></>}</State></>
}
const shipCols=[['tracking_number','Shipment',r=><Link to={'/shipments/'+r.id}>{r.tracking_number}</Link>],['supplier'],['destination'],['status','Status',r=><Badge value={r.status}/>],['expected_at','Expected (UTC)',r=>r.expected_at?.slice(0,10)]]

