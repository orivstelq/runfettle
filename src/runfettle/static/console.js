document.documentElement.classList.add('js')
const menu=document.querySelector('.menu')
menu?.addEventListener('click',()=>menu.setAttribute('aria-expanded',document.querySelector('.rail').classList.toggle('open')))
document.addEventListener('keydown',event=>{
 if(event.key==='Escape'){
  const details=event.target.closest('details[open]')
  if(details){details.open=false;details.querySelector('summary').focus()}
  else if(menu?.getAttribute('aria-expanded')==='true'){menu.click();menu.focus()}
 }
})
function labelTables(){
 for(const table of document.querySelectorAll('.responsive table')){
  const headers=[...table.querySelectorAll('thead th')]
  for(const cell of table.querySelectorAll('tbody td')) cell.dataset.label=headers[cell.cellIndex]?.textContent||''
 }
}
labelTables()
const workflow=document.querySelector('[name=workflow]#workflow')
if(workflow){
 const toggle=()=>{
  const input=document.querySelector('[name=routing]')
  input.disabled=workflow.value!=='ticket'
  const budget=document.querySelector('[name=tool_budget]')
  input.onchange=()=>{budget.min=!input.disabled&&input.checked?2:1}
  input.onchange()
  input.closest('label').hidden=input.disabled
  document.querySelector('#reader').textContent=workflow.selectedOptions[0].dataset.reader
 }
 workflow.onchange=toggle
 toggle()
}
for(const form of document.querySelectorAll('form[data-progress]'))form.addEventListener('submit',()=>{
 form.querySelector('[role=status]').textContent=form.dataset.progress
})
const live=document.querySelector('[data-watch]')
if(live){
 const status=document.querySelector('#freshness')
 let delay=2500
 async function refresh(){
  if(document.hidden||live.contains(document.activeElement)||live.querySelector('textarea')?.value){
   setTimeout(refresh,delay)
   return
  }
  try{
   const response=await fetch(location.href,{redirect:'error',signal:AbortSignal.timeout(6000)})
   if(!response.ok)throw Error()
   const parsed=new DOMParser().parseFromString(await response.text(),'text/html')
   const next=parsed.querySelector('#inspection')
   if(!next)throw Error()
   if(live.contains(document.activeElement)||live.querySelector('textarea')?.value){setTimeout(refresh,delay);return}
   if(next.dataset.seq!==live.dataset.seq||next.dataset.review!==live.dataset.review){
    const open=[...live.querySelectorAll('details[open]')].map(d=>d.id)
    live.replaceChildren(...next.childNodes)
    live.dataset.seq=next.dataset.seq
    const side=document.querySelector('.results')
    const updated=parsed.querySelector('.results')
    if(side && updated && !side.contains(document.activeElement)){
      const y=side.scrollTop
      side.replaceChildren(...updated.childNodes)
      side.scrollTop=y
    }
    live.dataset.review=next.dataset.review
    for(const id of open)if(id&&document.getElementById(id))document.getElementById(id).open=true
    status.textContent='Execution updated'
   }else status.textContent=''
   if(!next.hasAttribute('data-watch')){
    if(['queued','running','waiting'].includes(next.dataset.state))status.textContent='Deadline passed. Refresh for final worker status.'
    return
   }
   delay=Math.min(delay*1.5,15000)
  }catch{
   status.textContent='Snapshot may be stale. Refresh before deciding.'
   delay=Math.min(delay*2,60000)
  }
  setTimeout(refresh,delay)
 }
 setTimeout(refresh,delay)
}
