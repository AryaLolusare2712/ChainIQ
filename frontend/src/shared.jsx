import React, { useCallback, useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { Search, Inbox, X } from 'lucide-react'

export const api = axios.create({baseURL: import.meta.env.VITE_API_BASE_URL || '/api', timeout: 30000})
export const get = async (url, params) => (await api.get(url, {params})).data
export async function all(url, params = {}) {
  const rows = []
  for (let offset = 0; ; offset += 200) {
    const page = await get(url, {...params, limit:200, offset})
    rows.push(...page)
    if (page.length < 200) return rows
  }
}
export function message(e) {
  const detail = e.response?.data?.detail
  if (Array.isArray(detail)) return detail.map(v => v.loc.slice(1).join('.') + ' ' + v.msg).join('. ')
  return typeof detail === 'string' ? detail : e.message || 'Request failed'
}
export function useData(loader, deps) {
  const [state, set] = useState({loading:true})
  const [revision, update] = useState(0)
  useEffect(() => {
    let active = true
    set({loading:true})
    loader().then(data => active && set({data})).catch(e => active && set({error:message(e)}))
    return () => { active = false }
  }, [...deps, revision])
  return {...state, reload: useCallback(() => update(n => n+1), [])}
}
export function State({resource, children}) {
  if (resource.loading) return <p role="status" className="notice">Loading records…</p>
  if (resource.error) return <p role="alert" className="error">{resource.error} <button onClick={resource.reload}>Retry</button></p>
  return children(resource.data)
}
export function useAction() {
  const [busy,setBusy] = useState(false), [error,setError] = useState('')
  const lock = useRef(false)
  async function run(action) {
    if (lock.current) return
    lock.current=true; setBusy(true); setError('')
    try { await action() } catch (e) {setError(message(e))}
    finally {lock.current=false; setBusy(false)}
  }
  return {run,busy,error}
}
export function ErrorNote({error}) {return error && <p role="alert" className="error">{error}</p>}
export function Title({title,sub,children}) {
  return <div className="title"><div><h1>{title}</h1>{sub && <p>{sub}</p>}</div><div className="actions">{children}</div></div>
}
export function Badge({value}) {
  const good = ['Delivered','Confirmed','Low','Active','Resolved','On time'].includes(value)
  const warn = ['High','Inactive','Open','Cancelled','Delayed'].includes(value)
  return <span className={'badge '+(good?'good':warn?'warn':'neutral')}>{value}</span>
}
export const label = key => key.replaceAll('_',' ').replace(/^./, c=>c.toUpperCase())
export function Table({cols,rows,empty='No matching records.',search=false, printAll=false}) {
  const [query,setQuery] = useState(''), [page,setPage] = useState(0)
  const filtered = query ? rows.filter(r=>Object.values(r).some(v=>String(v).toLowerCase().includes(query.toLowerCase()))) : rows
  const current = Math.min(page, Math.max(0,Math.ceil(filtered.length/15)-1))
  return <>{search && <label className="search"><Search size={16}/><input aria-label="Search records" placeholder="Search records…" value={query} onChange={e=>{setQuery(e.target.value);setPage(0)}}/></label>}
    {filtered.length ? <div className="scroll"><table><thead><tr>{cols.map(([key,title])=><th key={key}>{title || label(key)}</th>)}</tr></thead>
    <tbody>{(printAll ? filtered : filtered.slice(current*15,(current+1)*15)).map((r,i)=><tr key={r.id ?? i}>{cols.map(([key,,render])=><td key={key}>{render?render(r):String(r[key] ?? '—')}</td>)}</tr>)}</tbody></table></div> : <p className="empty"><Inbox size={18}/> {empty}</p>}
    {!printAll && filtered.length>15 && <div className="pager"><button disabled={!current} onClick={()=>setPage(current-1)}>Previous</button> Page {current+1} of {Math.ceil(filtered.length/15)} <button disabled={(current+1)*15>=filtered.length} onClick={()=>setPage(current+1)}>Next</button></div>}</>
}
export function Field({title,name,type='text',options,required=true,initial,...props}) {
  return <label>{title || label(name)}{options ? <select aria-label={title || label(name)} name={name} required={required} defaultValue={initial ?? ''} {...props}><option value="">Select…</option>{options.map(([k,v])=><option key={k} value={k}>{v}</option>)}</select>
    : <input name={name} type={type} defaultValue={initial ?? ''} required={required} {...props}/>}</label>
}
export function Dialog({title,onClose,children}) {
  const ref=useRef(null)
  useEffect(()=>{ref.current.showModal()},[])
  return <dialog ref={ref} onCancel={onClose}><div className="title"><h2>{title}</h2><button aria-label="Close" onClick={onClose}><X size={16}/></button></div>{children}</dialog>
}
export const values = e => {e.preventDefault(); return Object.fromEntries(new FormData(e.currentTarget))}


