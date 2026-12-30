const el=id=>document.getElementById(id)
let tab,data,code,preview
async function local(action) {
 const r=await fetch('http://127.0.0.1:18727/v4',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:code,url:tab.url,action}),redirect:'error'})
 if(!r.ok)throw Error('配对无效、页面地址不同或岗位已更新。请重新核对并生成配对码。')
 return r.json()
}
// Runs in the isolated world of the active tab, only on an explicit user gesture.
function onPage(expected,write=null){
 const stop=msg=>{throw Error(msg)}
 if(location.href!==expected||location.protocol!=='https:')stop('页面已变更')
 const body=document.body.innerText
 if(document.querySelector('input[type=password],input[autocomplete=one-time-code],iframe[src*="captcha" i],[class*="captcha" i],[id*="captcha" i],iframe[src*="turnstile" i]')||/captcha|security check|verify you|verification code|human verification|one.time password|sign in to continue|online assessment|coding test|automation (is )?(prohibited|not permitted)|no automated|prohibit.{0,40}automat|验证码|人机验证/i.test(body))stop('验证、登录、测评或禁止自动化，已停止。')
 const roles={name:['full name','name','your name'],first_name:['first name','given name','givenname','firstname'],last_name:['last name','family name','last name','surname','lastname'],phone:['phone','phone number','mobile','mobile number','telephone','tel'],email:['email','email address','e mail','e mail address'],city:['city'],state:['state'],school:['school','university','school name','school or university','college or university'],major:['major','field of study'],education:['education history','education background'],experience:['work history','work experience','professional experience'],resume:['resume','resume cv','cv','upload resume','attach resume','resume file'],letter:['cover letter','upload cover letter','coverletter']}
 const norm=s=>s.replace(/([a-z])([A-Z])/g,'$1 $2').toLowerCase().replaceAll('é','e').replace(/[^a-z0-9]+/g,' ').replace(/\b(required|optional)\b/g,'').trim()
 const role=s=>Object.keys(roles).find(k=>roles[k].includes(norm(s)))
 const inputs=[...document.querySelectorAll('input,textarea,select')]
 const plan=[],skip=[],seen={}
 let warning=/visa|sponsorship|authorization|salary|consent|privacy|certify|[?？]/i.test(body)
 for(const [index,x] of inputs.entries()){
  if(['hidden','submit','button','reset','image'].includes(x.type)||x.disabled||x.readOnly||!x.getClientRects().length||getComputedStyle(x).visibility!=='visible'||x.closest('[inert],[aria-hidden=true]'))continue
  const labels=[...[...(x.labels||[])].map(l=>l.innerText),x.getAttribute('aria-label'),...(x.getAttribute('aria-labelledby')||'').split(' ').map(id=>document.getElementById(id)?.innerText)].filter(Boolean)
  const ids=[x.id,x.name,x.getAttribute('data-automation-id')].filter(Boolean)
  const label=labels[0]||ids[0]||x.type
  if(['radio','checkbox'].includes(x.type)){warning=true;continue}
  if(x.value)continue
  const k=role(label)
  if(!k||labels.some(v=>role(v)!==k)||ids.some(v=>role(v)&&role(v)!==k)||/visa|sponsor|consent|salary|authoriz|citizen|legal|certif|salary|ssn|passport|password|signature|assessment|disability|ethnic|reference|referr|emergency/i.test([...ids,...labels,x.placeholder].join(' '))||
    x.multiple||x.webkitdirectory||x.matches('[role=combobox]')||x.form&&(x.form.target||new URL(x.form.action||location.href).origin!==location.origin)||
    !(['letter','resume'].includes(k)?x.type==='file'&&(!x.accept||/\.docx\b|wordprocessingml.document|\*\/\*/i.test(x.accept)):['experience','education'].includes(k)?x.tagName==='TEXTAREA':x.type==='text'||k==='email'&&x.type==='email'||k==='phone'&&x.type==='tel')){
    skip.push(label.slice(0,55));continue
  }
  seen[k]=(seen[k]||0)+1
  plan.push({k,index,label,max:x.maxLength,id:x.id,name:x.name})
 }
 const fields=plan.filter(f=>seen[f.k]===1)
 if(!write)return {fields,skip,warning:warning||plan.length!==fields.length}
 const field=fields.find(f=>JSON.stringify(f)===JSON.stringify(write.field))
 if(!field||skip.some(x=>!write.skip.includes(x))||warning&&!write.warning)stop('出现新字段或表单变化，停止填写。')
 const x=inputs[field.index]
 if(x.type==='file'){
  const dt=new DataTransfer()
  dt.items.add(new File([Uint8Array.from(atob(write.file),c=>c.charCodeAt(0))],write.value,{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}))
  x.files=dt.files
 } else {
  if(x.maxLength>=0&&write.value.length>x.maxLength)stop('字段长度不符')
  Object.getOwnPropertyDescriptor(x.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype,'value').set.call(x,write.value)
 }
 x.dispatchEvent(new Event('input',{bubbles:true}))
 x.dispatchEvent(new Event('change',{bubbles:true}))
 return x.type==='file'?x.files[0]?.name===write.value:x.value===write.value
}
async function run(write=null){
 const [current]=await chrome.tabs.query({active:true,currentWindow:true})
 if(current.id!==tab.id||current.url!==tab.url)throw Error('请重新预览')
 const [r]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:onPage,args:[tab.url,write]})
 if(!r?.result)throw Error('表单不支持、页面变化或检测到验证，已停止。请手动核对。')
 return r.result
}
function error(e){el('msg').textContent=e.message;el('confirm').hidden=true}
el('scan').onclick=async()=>{
 try{
 el('fields').replaceChildren();el('confirm').hidden=true;el('ok').checked=false
 ;[tab]=await chrome.tabs.query({active:true,currentWindow:true})
 code=el('key').value.trim()
 data=await local('load')
 el('title').textContent=data.job+' · '+new URL(tab.url).hostname
 preview=await run()
 el('msg').textContent=(preview.warning?'请先手动核对所有资格、法律问题及选择题。\n':'')+'未填字段仅手动处理 '+preview.skip.slice(0,8).join(' / ')
 for(const field of preview.fields){
  const k=field.k,file=data.files[k],value=file?data.stem+'_'+k+'.docx':data.profile[k]
  if(!value||field.max>=0&&field.max<value.length)continue
  const row=document.createElement('label'),box=document.createElement('input')
  box.type='checkbox';box.checked=!file&&!['education','experience'].includes(k)
  box.entry={field,value,file,skip:preview.skip,warning:preview.warning}
  row.append(box,document.createTextNode(field.label+' → '+value));el('fields').append(row)
 }
 if(!el('fields').children.length)throw Error('没有可识别的空字段。请进入表单，或手动填写。')
 el('confirm').hidden=false
 }catch(e){error(e)}
}
el('fill').onclick=async()=>{
 const chosen=[...el('fields').querySelectorAll('input:checked')].map(x=>x.entry).sort((a,b)=>Number(!!a.file)-Number(!!b.file))
 if(!el('ok').checked||!chosen.length){el('msg').textContent='请勾选要填写的字段并确认。';return}
 el('confirm').hidden=true
 try{
 await local('load')
 for(const entry of chosen){await run(entry);await new Promise(r=>setTimeout(r,230))}
 await local('filled')
 el('msg').textContent='已填写 '+chosen.length+' 项，未提交。本人核对并提交后，在看板确认或等待回执。'
 el('fields').replaceChildren()
 }catch(e){error(e)}
}
