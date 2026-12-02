const $=s=>document.querySelector(s);
const post=async(u,b)=>{const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});const d=await r.json().catch(()=>({}));if(!r.ok)throw new Error(d.error||'Something went wrong. Please try again.');return d};
const ORDER=['auth','setup','confirm'],P={auth:$('#pAuth'),setup:$('#pSetup'),confirm:$('#pConfirm')};
let gId='',gReady=false,gTries=0;

function step(n){
 ORDER.forEach((k,i)=>{P[k].hidden=k!==n;$('#s'+(i+1)).className=k===n?'on':(i<ORDER.indexOf(n)?'done':'')});
 ['authErr','setupErr','confirmErr'].forEach(i=>$('#'+i).textContent='');
 if(n==='auth')setupGoogle()}
function setupGoogle(){
 if(!gId){$('#authErr').textContent='Google sign-in is not set up yet. Add GOOGLE_CLIENT_ID to the .env file and restart the server.';return}
 if(!(window.google&&google.accounts&&google.accounts.id)){if(gTries++<30)setTimeout(setupGoogle,300);return}
 if(!gReady){google.accounts.id.initialize({client_id:gId,callback:onGoogle});gReady=true}
 const box=$('#googleButtonDiv');box.replaceChildren();
 google.accounts.id.renderButton(box,{theme:'outline',size:'large',text:'signin_with',width:300})}
async function onGoogle(r){
 try{const d=await post('/api/google-login',{credential:r.credential});
  step(d.stage);
  if(d.stage==='confirm')$('#confirmMsg').textContent='Welcome back'+(d.name?', '+d.name:'')+'. Enter your username and password to continue.'}
 catch(e){$('#authErr').textContent=e.message||'Google sign-in failed.'}}

$('#pSetup').onsubmit=async e=>{e.preventDefault();
 try{await post('/api/setup',{username:$('#setU').value,password:$('#setP').value});
  $('#setP').value='';step('confirm');$('#confirmMsg').textContent='Account created. Now enter your new username and password to confirm.'}
 catch(err){$('#setupErr').textContent=err.message}};
$('#pConfirm').onsubmit=async e=>{e.preventDefault();
 try{await post('/api/confirm',{username:$('#cU').value,password:$('#cP').value});location.href='/'}
 catch(err){$('#confirmErr').textContent=err.message;if(/Google again/i.test(err.message))setTimeout(()=>step('auth'),1500)}};
document.querySelectorAll('.back').forEach(b=>b.onclick=async()=>{await post('/api/logout',{}).catch(()=>{});step('auth')});
[['tSetP','setP'],['tCP','cP']].forEach(([b,i])=>{$('#'+b).onclick=()=>{const f=$('#'+i);f.type=f.type==='password'?'text':'password'}});

Promise.all([fetch('/api/user').then(r=>r.json()),fetch('/api/config').then(r=>r.json())]).then(([d,c])=>{
 gId=c.google_client_id||'';
 if(d.user||!d.accounts){location.replace('/');return}
 step(d.stage||'auth')
}).catch(()=>step('auth'));
