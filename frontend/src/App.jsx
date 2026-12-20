import React,{lazy,Suspense,useEffect,useState} from 'react'
import {BrowserRouter,Link,NavLink,Routes,Route,useLocation,useNavigate} from 'react-router-dom'
import {Activity, Bell, Boxes, Building2, ChartNoAxesCombined, ChevronRight, ClipboardList, FileBarChart, LayoutDashboard,
  LogOut, Menu, MessageSquareText, Network, ShieldCheck, Truck, UserCircle} from 'lucide-react'
const Dashboard = lazy(() => import('./Dashboard'))
import Assistant from './Assistant'
import {Records,Details} from './Operations'
import {Alerts,Planning,Profile} from './Planning'
import {api,get,useData,State,Title,Field,values,useAction,ErrorNote} from './shared'

const groups=[
  ['Workspace',[['/','Overview',LayoutDashboard],['/alerts','Alerts',Bell],['/reports','Reports',FileBarChart]]],
  ['Operations',[['/suppliers','Suppliers',Building2],['/products','Products',Boxes],['/orders','Purchase orders',ClipboardList],['/shipments','Shipments',Truck]]],
  ['Intelligence',[['/demand','Demand forecast',ChartNoAxesCombined],['/risk','Supplier risk',ShieldCheck],['/assistant','AI assistant',MessageSquareText]]]]
function Brand(){return <div className="brand"><span><Network size={23}/></span>SupplyMind</div>}
function Status(){
  const r=useData(()=>get('/health'),[])
  return <section className="panel"><h2>System status</h2><State resource={r}>{d=><p>MySQL · {d.database} · Schema {d.revision}</p>}</State><button onClick={r.reload}>Check connection</button></section>
}
function Entry({onLogin}) {
  const [register,setRegister]=useState(false),act=useAction(),[status,setStatus]=useState(false)
  const registration=useData(()=>get('/auth/registration'),[])
  return <main className="entry"><section className="entry-cover"><Brand/><div className="cover-copy"><Network size={54}/>
    <h1>Supply chain<br/>intelligence</h1><p>Track shipments, forecast demand and review supplier risk.</p></div>
    <div className="cover-line"><Truck/><span/><Boxes/><span/><Building2/></div></section>
    <section className="entry-form"><h1>{register?'Create an account':'Sign in to SupplyMind'}</h1><p>{register?'New accounts have Analyst access.':'Access your operations workspace.'}</p>
    <form onSubmit={e=>{const body=values(e);act.run(async()=>{if(register)await api.post('/auth/register',body);const token=(await api.post('/auth/login',body)).data.access_token;api.defaults.headers.common.Authorization='Bearer '+token;onLogin(await get('/auth/me'))})}}>
    <Field name="email" title="Email address" type="email" autoComplete="username"/><Field name="password" type="password" minLength={12} autoComplete={register?'new-password':'current-password'}/>
    <ErrorNote error={act.error}/><button className="primary" disabled={act.busy}>{register?'Register':'Sign in'}<ChevronRight size={16}/></button></form>
    {registration.data?.enabled && <button className="plain" onClick={()=>setRegister(!register)}>{register?'Already registered? Sign in':'Create an account'}</button>}
    <button className="plain" onClick={()=>setStatus(!status)}>System status</button>{status&&<Status/>}</section></main>
}
function Workspace() {
  const [user,setUser]=useState(null),[menu,setMenu]=useState(false),location=useLocation(),navigate=useNavigate(),act=useAction()
  useEffect(()=>{setMenu(false)},[location.pathname])
  useEffect(()=>{const id=api.interceptors.response.use(r=>r,e=>{if(e.response?.status===401){delete api.defaults.headers.common.Authorization;setUser(null)}return Promise.reject(e)});return ()=>api.interceptors.response.eject(id)},[])
  if(!user)return <Entry onLogin={setUser}/>
  const nav=groups.flatMap(g=>g[1]).find(([p])=>location.pathname===p||(p!=='/'&&location.pathname.startsWith(p+'/')))
  return <div className="shell"><aside className={menu?'sidebar visible':'sidebar'}><Brand/>
    <nav>{groups.map(([group,items])=><div key={group}><h3>{group}</h3>{items.map(([path,name,Icon])=><NavLink key={path} end={path==='/'} to={path}><Icon size={18}/>{name}</NavLink>)}</div>)}</nav>
    <div className="sidefoot"><NavLink to="/profile"><UserCircle size={19}/> Profile & settings</NavLink>
    <button onClick={()=>act.run(async()=>{await api.post('/auth/logout');delete api.defaults.headers.common.Authorization;setUser(null);navigate('/')})}><LogOut size={16}/> Sign out</button><ErrorNote error={act.error}/></div></aside>
    <div className="work"><header className="topbar"><button className="mobile" aria-label="Toggle navigation" onClick={()=>setMenu(!menu)}><Menu size={21}/></button>
      <span>Workspace</span><ChevronRight size={14}/><b>{nav?.[1]||'Account'}</b><div className="toplinks"><Link to="/status" aria-label="System status"><Activity size={18}/></Link>
      <Link to="/alerts" aria-label="Notifications"><Bell size={18}/></Link><Link className="avatar" to="/profile" aria-label="Your profile">{user.email.slice(0,2).toUpperCase()}</Link></div></header>
    <main className="content"><Suspense fallback={<p role="status" className="notice">Loading workspace…</p>}><Routes><Route path="/" element={<Dashboard/>}/><Route path="/reports" element={<Dashboard key="reports" report/>}/>
    {['suppliers','products','orders','shipments'].flatMap(k=>[<Route key={k} path={'/'+k} element={<Records key={k} kind={k} user={user}/>}/>,
      <Route key={k+'detail'} path={'/'+k+'/:id'} element={<Details key={k} kind={k} user={user}/>}/>])}
    <Route path="/demand" element={<Planning key="demand" user={user}/>}/><Route path="/risk" element={<Planning key="risk" risk user={user}/>}/>
    <Route path="/assistant" element={<Assistant/>}/><Route path="/alerts" element={<Alerts user={user}/>}/>
    <Route path="/profile" element={<Profile user={user} setUser={setUser}/>}/><Route path="/status" element={<Status/>}/>
    <Route path="*" element={<><Title title="Page unavailable"/><Link to="/">Return to overview</Link></>}/></Routes></Suspense></main></div></div>
}
export default function App(){return <BrowserRouter><Workspace/></BrowserRouter>}


