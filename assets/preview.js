// SPDX-License-Identifier: Apache-2.0 AND MIT
// Shared phone-preview QR and dialog. The canvas page and the list page both load this file.
// The <qr-encoder> block is adapted from Project Nayuki's QR Code generator (MIT License); see NOTICE.
// <qr-encoder> Minimal QR Code encoder (byte mode, error correction M, versions 1-10, UTF-8). No DOM, no network. qrEncode(text) -> {size,modules} or null when too long.
// Adapted from Project Nayuki QR Code generator (https://www.nayuki.io/page/qr-code-generator-library), MIT License, see NOTICE.
// SPDX-License-Identifier: MIT
function qrEncode(text){
 const T=[null,[16,10,1,16,0],[28,16,1,28,0],[44,26,1,44,0],[64,18,2,32,0],[86,24,2,43,0],[108,16,4,27,0],[124,18,4,31,0],[154,22,2,38,2],[182,22,3,36,2],[216,26,4,43,1]]; // [data codewords, EC per block, short blocks, short block data, long blocks (+1 byte)]
 const bytes=Array.from(new TextEncoder().encode(text));
 let ver=0;for(let v=1;v<=10;v++){if(4+(v<10?8:16)+8*bytes.length<=8*T[v][0]){ver=v;break}}
 if(!ver)return null;
 const [dataCw,ecLen,nShort,shortLen,nLong]=T[ver],size=ver*4+17;
 const bits=[];const put=(val,n)=>{for(let i=n-1;i>=0;i--)bits.push((val>>>i)&1)};
 put(4,4);put(bytes.length,ver<10?8:16);bytes.forEach(b=>put(b,8));
 put(0,Math.min(4,dataCw*8-bits.length));while(bits.length%8)bits.push(0);
 const data=[];for(let i=0;i<bits.length;i+=8)data.push(parseInt(bits.slice(i,i+8).join(''),2));
 for(let pad=0xEC;data.length<dataCw;pad^=0xEC^0x11)data.push(pad);
 const gfMul=(x,y)=>{let z=0;for(let i=7;i>=0;i--){z=(z<<1)^((z>>>7)*0x11D);z^=((y>>>i)&1)*x}return z};
 const div=new Array(ecLen).fill(0);div[ecLen-1]=1;for(let i=0,root=1;i<ecLen;i++){for(let j=0;j<ecLen;j++){div[j]=gfMul(div[j],root);if(j+1<ecLen)div[j]^=div[j+1]}root=gfMul(root,2)}
 const blocks=[];let k=0;
 for(let i=0;i<nShort+nLong;i++){const len=shortLen+(i<nShort?0:1),d=data.slice(k,k+len);k+=len;const r=new Array(ecLen).fill(0);for(const b of d){const f=b^r.shift();r.push(0);div.forEach((c,x)=>{r[x]^=gfMul(c,f)})}blocks.push({d,r})}
 const all=[];for(let i=0;i<=shortLen;i++)blocks.forEach(b=>{if(i<b.d.length)all.push(b.d[i])});for(let i=0;i<ecLen;i++)blocks.forEach(b=>all.push(b.r[i]));
 const mod=[],fn=[];for(let i=0;i<size;i++){mod.push(new Array(size).fill(false));fn.push(new Array(size).fill(false))}
 const setFn=(x,y,dark)=>{mod[y][x]=dark;fn[y][x]=true},bit=(v,i)=>((v>>>i)&1)!==0;
 for(let i=0;i<size;i++){setFn(6,i,i%2===0);setFn(i,6,i%2===0)}
 const finder=(cx,cy)=>{for(let dy=-4;dy<=4;dy++)for(let dx=-4;dx<=4;dx++){const d=Math.max(Math.abs(dx),Math.abs(dy)),x=cx+dx,y=cy+dy;if(x>=0&&x<size&&y>=0&&y<size)setFn(x,y,d!==2&&d!==4)}};
 finder(3,3);finder(size-4,3);finder(3,size-4);
 const pos=[];if(ver>1){const n=Math.floor(ver/7)+2,step=Math.ceil((ver*4+4)/(n*2-2))*2;pos.push(6);for(let p=size-7;pos.length<n;p-=step)pos.splice(1,0,p)}
 pos.forEach((cx,i)=>pos.forEach((cy,j)=>{if((i===0&&j===0)||(i===0&&j===pos.length-1)||(i===pos.length-1&&j===0))return;for(let dy=-2;dy<=2;dy++)for(let dx=-2;dx<=2;dx++)setFn(cx+dx,cy+dy,Math.max(Math.abs(dx),Math.abs(dy))!==1)}));
 const drawFormat=m=>{const d=(0<<3)|m;let r=d;for(let i=0;i<10;i++)r=(r<<1)^((r>>>9)*0x537);const f=((d<<10)|r)^0x5412; // ECC level M = 00
  for(let i=0;i<=5;i++)setFn(8,i,bit(f,i));setFn(8,7,bit(f,6));setFn(8,8,bit(f,7));setFn(7,8,bit(f,8));for(let i=9;i<15;i++)setFn(14-i,8,bit(f,i));
  for(let i=0;i<8;i++)setFn(size-1-i,8,bit(f,i));for(let i=8;i<15;i++)setFn(8,size-15+i,bit(f,i));setFn(8,size-8,true)};
 drawFormat(0);
 if(ver>=7){let r=ver;for(let i=0;i<12;i++)r=(r<<1)^((r>>>11)*0x1F25);const v=(ver<<12)|r;for(let i=0;i<18;i++){const b=bit(v,i),a=size-11+i%3,c=Math.floor(i/3);setFn(a,c,b);setFn(c,a,b)}}
 let n=0;for(let right=size-1;right>=1;right-=2){if(right===6)right=5;for(let vert=0;vert<size;vert++)for(let j=0;j<2;j++){const x=right-j,up=((right+1)&2)===0,y=up?size-1-vert:vert;if(!fn[y][x]&&n<all.length*8){mod[y][x]=bit(all[n>>>3],7-(n&7));n++}}}
 const MASKS=[(x,y)=>(x+y)%2===0,(x,y)=>y%2===0,(x,y)=>x%3===0,(x,y)=>(x+y)%3===0,(x,y)=>(Math.floor(x/3)+Math.floor(y/2))%2===0,(x,y)=>x*y%2+x*y%3===0,(x,y)=>(x*y%2+x*y%3)%2===0,(x,y)=>((x+y)%2+x*y%3)%2===0];
 const applyMask=m=>{for(let y=0;y<size;y++)for(let x=0;x<size;x++)if(!fn[y][x]&&MASKS[m](x,y))mod[y][x]=!mod[y][x]};
 const addHist=(run,h)=>{if(h[0]===0)run+=size;h.pop();h.unshift(run)};
 const countPat=h=>{const c=h[1],core=c>0&&h[2]===c&&h[3]===c*3&&h[4]===c&&h[5]===c;return(core&&h[0]>=c*4&&h[6]>=c?1:0)+(core&&h[6]>=c*4&&h[0]>=c?1:0)};
 const penalty=()=>{let res=0;
  for(let dir=0;dir<2;dir++){for(let a=0;a<size;a++){let color=false,run=0;const h=[0,0,0,0,0,0,0];for(let b=0;b<size;b++){const v=dir?mod[b][a]:mod[a][b];if(v===color){run++;if(run===5)res+=3;else if(run>5)res++}else{addHist(run,h);if(!color)res+=countPat(h)*40;color=v;run=1}}
   if(color){addHist(run,h);run=0}run+=size;addHist(run,h);res+=countPat(h)*40}}
  for(let y=0;y<size-1;y++)for(let x=0;x<size-1;x++){const c=mod[y][x];if(c===mod[y][x+1]&&c===mod[y+1][x]&&c===mod[y+1][x+1])res+=3}
  let dark=0;mod.forEach(r=>r.forEach(v=>{if(v)dark++}));res+=(Math.ceil(Math.abs(dark*20-size*size*10)/(size*size))-1)*10;return res};
 let best=0,bestP=Infinity;for(let m=0;m<8;m++){applyMask(m);drawFormat(m);const p=penalty();if(p<bestP){bestP=p;best=m}applyMask(m)}
 applyMask(best);drawFormat(best);
 return{size,modules:mod.map(r=>r.slice()),version:ver,mask:best};
}
// Inline SVG (black on white, 4-module quiet zone). Returns null when the text does not fit.
function qrSvg(text){
 const q=qrEncode(text);if(!q)return null;const N=q.size+8,NS='http://www.w3.org/2000/svg';let d='';
 q.modules.forEach((row,y)=>row.forEach((v,x)=>{if(v)d+='M'+(x+4)+' '+(y+4)+'h1v1h-1z'}));
 const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 '+N+' '+N);svg.setAttribute('shape-rendering','crispEdges');svg.setAttribute('aria-hidden','true');
 const bg=document.createElementNS(NS,'rect');bg.setAttribute('width',N);bg.setAttribute('height',N);bg.setAttribute('fill','#fff');
 const path=document.createElementNS(NS,'path');path.setAttribute('d',d);path.setAttribute('fill','#000');svg.append(bg,path);return svg;
}
// </qr-encoder>
// <preview-hosts> Phone-preview addresses. Pure: no DOM, no network. The current page origin is always choice 0
// when it is a real host. 0.0.0.0 and :: are never a choice. QR text, the shown URL and the copied text are the same string.
function previewBareHost(host){return String(host==null?'':host).trim().replace(/^\[|\]$/g,'').split('%')[0]}
function unspecifiedHost(host){const bare=previewBareHost(host).toLowerCase();return bare==='0.0.0.0'||bare==='::'||bare==='::0'||bare==='0::0'}
function loopbackHost(host){const bare=previewBareHost(host).toLowerCase();return bare==='localhost'||bare.endsWith('.localhost')||bare==='::1'||/^127(?:\.\d{1,3}){3}$/.test(bare)}
function previewPath(rev, start, base){
 const q=[];
 if(rev!=null&&String(rev))q.push('rev='+encodeURIComponent(String(rev)));
 if(start!=null&&String(start))q.push('start='+encodeURIComponent(String(start)));
 const prefix=(typeof base==='string'&&base)?base.replace(/\/+$/,''):'';
 const path=prefix+'/m/';
 return q.length?path+'?'+q.join('&'):path;
}
function previewProtocol(origin){const m=String(origin||'').match(/^([a-zA-Z][a-zA-Z0-9+.-]*):/);return m?m[1].toLowerCase():'http'}
function previewUrlFor(protocol, host, port, rev, start, base){
 const bare=previewBareHost(host),formatted=bare.indexOf(':')>=0?'['+bare+']':bare;
 let url=String(protocol||'http').replace(/:$/,'').toLowerCase()+'://'+formatted;
 if(port!=null&&port!=='')url+=':'+port;
 return url+previewPath(rev, start, base);
}
function previewOriginKey(url){try{return new URL(url).origin}catch(e){return String(url||'')}}
function previewChoiceLabel(choice, labels){
 labels=labels||{};
 const kind=choice.current?(labels.current||labels.thisPage||''):(labels[choice.access]||labels.explicit||'');
 let hostport=choice.host||'';
 try{hostport=new URL(choice.url).host}catch(e){}
 return kind?hostport+' — '+kind:hostport;
}
function buildPreviewChoices(page, report, rev, start){
 page=page||{};
 const origin=String(page.origin||'').replace(/\/+$/,''),choices=[],seen=new Set(),base=page.base||'';
 let host='';
 try{if(origin)host=new URL(origin).hostname}catch(e){host=''}
 function push(choice){const key=previewOriginKey(choice.url);if(!choice.url||seen.has(key))return;seen.add(key);choices.push(choice)}
 if(origin&&host&&!unspecifiedHost(host)){const bare=previewBareHost(host);push({url:origin+previewPath(rev, start, base),host:bare,access:loopbackHost(bare)?'local-only':'explicit',current:true,loopback:loopbackHost(bare)})}
 const rows=report&&Array.isArray(report.addresses)?report.addresses:[];
 const port=report&&report.port!=null&&report.port!==''?report.port:null;
 if(port!=null)rows.forEach(row=>{
  if(!row||unspecifiedHost(row.address))return;
  const bare=previewBareHost(row.address);
  push({url:previewUrlFor(previewProtocol(origin),bare,port,rev,start,base),host:bare,access:row.access||'explicit',current:false,loopback:loopbackHost(bare)});
 });
 return {choices:choices,selected:0,showSelect:choices.length>1,discoveryFailed:!!(report&&report.discovery==='failed'),empty:choices.length===0};
}
function previewIndexFor(choices, keepUrl){
 choices=choices||[];
 if(keepUrl){const found=choices.findIndex(choice=>choice.url===keepUrl);if(found>=0)return found}
 return choices.length?0:-1;
}
function previewSync(choices, index){
 choices=choices||[];
 if(!choices.length)return {index:-1,url:'',qr:'',copy:'',host:'',current:false,loopback:false};
 let i=index|0;if(i<0||i>=choices.length)i=0;
 const choice=choices[i];
 return {index:i,url:choice.url,qr:choice.url,copy:choice.url,host:choice.host,current:!!choice.current,loopback:!!choice.loopback,access:choice.access};
}
function previewHintCode(choice, choices){
 if(!choice)return 'none-share';
 if(choice.loopback)return (choices||[]).some(item=>!item.loopback)?'loop-switch':'loop-only';
 if(!choice.current)return 'unchecked';
 return '';
}
// </preview-hosts>
// <clipboard> navigator.clipboard exists only in a secure context (https / localhost). Plain HTTP on a LAN
// or Tailscale address falls back to a textarea + execCommand('copy'), which must run in the click.
// The textarea has to sit in the open modal <dialog>: a closed dialog and document.body are inert
// while showModal() is up, focus/select fail, and execCommand('copy') can still return true after
// copying nothing. The field is left editable (no readonly) so Safari can select it.
function copyTextHost(){
 const open=document.querySelectorAll('dialog[open]');
 for(let i=open.length-1;i>=0;i--){
  const dlg=open[i];
  try{if(dlg.matches(':modal'))return dlg}catch(e){}
 }
 return open.length?open[open.length-1]:document.body;
}
function copyTextFallback(text){
 text=String(text==null?'':text);
 const prev=document.activeElement,area=document.createElement('textarea');
 area.value=text;area.setAttribute('aria-hidden','true');area.tabIndex=-1;
 area.style.cssText='position:fixed;top:0;left:0;width:1px;height:1px;padding:0;margin:0;border:0;outline:none;opacity:0.01;';
 copyTextHost().append(area);
 try{area.focus({preventScroll:true})}catch(e){try{area.focus()}catch(e2){}}
 area.select();try{area.setSelectionRange(0,area.value.length)}catch(e){}
 const selected=document.activeElement===area&&area.selectionStart===0&&area.selectionEnd===area.value.length&&area.value===text;
 let ok=false,saw=false,payload='';
 const onCopy=e=>{saw=true;const t=e.target;payload=t&&typeof t.value==='string'?t.value.slice(t.selectionStart||0,t.selectionEnd||0):String(window.getSelection())};
 document.addEventListener('copy',onCopy,true);
 if(selected){try{ok=!!document.execCommand('copy')}catch(e){ok=false}}
 document.removeEventListener('copy',onCopy,true);
 if(ok&&saw&&payload!==text)ok=false;
 area.remove();
 if(prev&&prev!==document.body&&typeof prev.focus==='function')try{prev.focus({preventScroll:true})}catch(e){}
 return ok;
}
async function copyText(text){
 if(navigator.clipboard&&window.isSecureContext){try{await navigator.clipboard.writeText(text);return true}catch(e){}}
 return copyTextFallback(text);
}
// </clipboard>
// <phone-preview-dialog> One dialog. The address this page was opened with is first and selected.
// Other rows are concrete binds from GET /api/preview-hosts (refreshed on open).
function bindPhonePreviewDialog(){
 const $=id=>document.getElementById(id);
 const ppDialog=$('phone-preview-dialog');
 if(!ppDialog)return {open:function(){},openChoices:function(){},isOpen:function(){return false}};
let previewModel={choices:[]},previewTicket=0;
function previewLabels(){return {current:tr('c.ppThisPage'),'local-only':tr('c.ppLocal'),lan:tr('c.ppLan'),tailscale:tr('c.ppTailscale'),explicit:tr('c.ppBound')}}
function addrMenuOpen(){const menu=$('pp-addr-menu');return !!(menu&&(menu.matches(':popover-open')||(!menu.hidden&&$('pp-addr').getAttribute('aria-expanded')==='true')))}
function closeAddrMenu(focusTrigger){
 const menu=$('pp-addr-menu'),btn=$('pp-addr');
 if(typeof menu.hidePopover==='function'&&menu.matches(':popover-open'))menu.hidePopover();
 menu.hidden=true;btn.setAttribute('aria-expanded','false');
 if(focusTrigger)btn.focus();
}
function placeAddrMenu(){
 const menu=$('pp-addr-menu'),r=$('pp-addr').getBoundingClientRect(),gap=4;
 const width=Math.min(r.width,window.innerWidth-16);
 let left=r.left;if(left+width>window.innerWidth-8)left=window.innerWidth-8-width;if(left<8)left=8;
 menu.style.width=width+'px';menu.style.left=left+'px';menu.style.right='auto';menu.style.bottom='auto';
 menu.style.maxHeight='min(240px, calc(100dvh - 16px))';
 const height=menu.offsetHeight||0;
 let top=r.bottom+gap;
 if(top+height>window.innerHeight-8&&r.top-gap-height>=8)top=r.top-gap-height;
 if(top<8)top=8;
 menu.style.top=top+'px';
 menu.style.maxHeight=Math.max(96,window.innerHeight-top-8)+'px';
}
function openAddrMenu(){
 const menu=$('pp-addr-menu');
 if($('pp-addr-label').hidden||!menu.querySelector('[role="option"]'))return;
 menu.hidden=false;
 if(typeof menu.showPopover==='function'&&!menu.matches(':popover-open')){try{menu.showPopover()}catch(e){}}
 $('pp-addr').setAttribute('aria-expanded','true');
 placeAddrMenu();
 const current=menu.querySelector('[aria-selected="true"]')||menu.querySelector('[role="option"]');
 if(current)current.focus();
}
function applyPreview(model, index){
 const view=previewSync(model.choices, index),box=$('pp-qr'),hint=$('pp-hint'),menu=$('pp-addr-menu');
 if(view.index>=0){
  $('pp-addr-value').textContent=previewChoiceLabel(model.choices[view.index], previewLabels());
  menu.querySelectorAll('[role="option"]').forEach((opt,i)=>opt.setAttribute('aria-selected',String(i===view.index)));
 }
 $('pp-url').value=view.url;$('pp-copy').disabled=!view.url;box.replaceChildren();
 if(!view.url){const s=document.createElement('span');s.className='pp-qr-fail';s.textContent=tr('c.ppNoShare');box.append(s)}
 else{const svg=qrSvg(view.url);if(svg)box.append(svg);else{const s=document.createElement('span');s.className='pp-qr-fail';s.textContent=tr('c.qrTooLong');box.append(s)}}
 const code=previewHintCode(view.index>=0?model.choices[view.index]:null, model.choices);
 if(code==='loop-switch'){hint.hidden=false;hint.textContent=tr('c.ppLoopSwitch')}
 else if(code==='loop-only'){hint.hidden=false;hint.textContent=tr('h.a_phone_cannot_reach_a_localhost')}
 else if(code==='unchecked'){hint.hidden=false;hint.textContent=tr('c.ppUnchecked')}
 else hint.hidden=true;
}
function fillPreview(model, index){
 closeAddrMenu(false);
 const menu=$('pp-addr-menu');menu.replaceChildren();
 model.choices.forEach((choice,i)=>{
  const opt=document.createElement('button');opt.type='button';opt.className='pp-opt';opt.tabIndex=-1;opt.setAttribute('role','option');opt.id='pp-opt-'+i;opt.setAttribute('aria-selected','false');
  const text=document.createElement('span');text.className='pp-opt-text';text.textContent=previewChoiceLabel(choice, previewLabels());
  const mark=document.createElement('span');mark.className='pp-opt-mark';mark.setAttribute('aria-hidden','true');
  opt.append(text,mark);
  opt.addEventListener('click',e=>{e.preventDefault();applyPreview(previewModel,i);closeAddrMenu(true)});
  menu.append(opt);
 });
 $('pp-addr-label').hidden=model.choices.length<2;
 applyPreview(model, index);
}
function openPreview(frame){
 endWheelRound();
 const start=frame&&frame.id?String(frame.id):'';
 const title=frame?(String(frame.title||'').trim()||start):'';
 if(UIC){
  const url=exportMobileHref(location.href, start);
  if(location.protocol==='file:'){location.assign(url);return}
  const host=(()=>{try{return new URL(url).hostname}catch(e){return ''}})(),loop=loopbackHost(host);
  previewModel={choices:[{url:url,host:host,access:loop?'local-only':'explicit',current:true,loopback:loop}],discoveryFailed:false};
  fillPreview(previewModel,0);
  $('pp-status').hidden=true;
  $('pp-sub').textContent=title?tr('c.ppSubFrame',{title:title}):tr('h.scan_with_a_phone_to_open');
  $('pp-copy').textContent=tr('h.copy_preview_link');
  if(!ppDialog.open)ppDialog.showModal();
  return;
 }
 const rev=historyRev||'',ticket=++previewTicket,page={origin:location.origin,base:canvasBasePath(location.pathname)};
 previewModel=buildPreviewChoices(page, null, rev, start);
 fillPreview(previewModel, 0);
 $('pp-status').hidden=true;
 $('pp-sub').textContent=title?(rev?tr('c.ppSubHistFrame',{rev:rev,title:title}):tr('c.ppSubFrame',{title:title})):(rev?tr('c.ppSubHist',{rev:rev}):tr('h.scan_with_a_phone_to_open'));
 $('pp-copy').textContent=tr('h.copy_preview_link');
 if(!ppDialog.open)ppDialog.showModal();
 fetch(canvasApi('/api/preview-hosts'),{cache:'no-store'}).then(res=>{if(!res.ok)throw new Error('preview-hosts');return res.json()}).then(data=>{
  if(ticket!==previewTicket||!ppDialog.open)return;
  const keep=$('pp-url').value;
  previewModel=buildPreviewChoices(page, data, rev, start);
  fillPreview(previewModel, previewIndexFor(previewModel.choices, keep));
  $('pp-status').hidden=!previewModel.discoveryFailed;
  if(previewModel.discoveryFailed)$('pp-status').textContent=tr('c.ppDiscoveryFailed');
 }).catch(()=>{
  if(ticket!==previewTicket||!ppDialog.open)return;
  $('pp-status').hidden=false;$('pp-status').textContent=tr('c.ppDiscoveryFailed');
 });
}
let copyTimer=0;
if($('pp-cancel'))$('pp-cancel').onclick=()=>ppDialog.close();
$('pp-copy').onclick=async()=>{
 const input=$('pp-url'),url=input.value;if(!url)return;
 const ok=await copyText(url);
 $('pp-copy').textContent=ok?tr('c.copied1'):tr('c.copyManual');clearTimeout(copyTimer);copyTimer=setTimeout(()=>{$('pp-copy').textContent=tr('h.copy_preview_link')},1500);
};
if(typeof $('pp-addr-menu').showPopover!=='function')$('pp-addr-menu').hidden=true;
$('pp-addr').onclick=()=>{if(addrMenuOpen())closeAddrMenu(false);else openAddrMenu()};
$('pp-addr').onkeydown=e=>{
 if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Enter'||e.key===' '){e.preventDefault();if(!addrMenuOpen())openAddrMenu()}
};
$('pp-addr-menu').onkeydown=e=>{
 const opts=[...$('pp-addr-menu').querySelectorAll('[role="option"]')];if(!opts.length)return;
 let i=opts.indexOf(document.activeElement);
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();e.stopPropagation();const next=e.key==='ArrowDown'?Math.min(opts.length-1,Math.max(0,i)+1):Math.max(0,i<=0?0:i-1);opts[next].focus()}
 else if(e.key==='Home'){e.preventDefault();opts[0].focus()}
 else if(e.key==='End'){e.preventDefault();opts[opts.length-1].focus()}
 else if(e.key==='Enter'||e.key===' '){e.preventDefault();e.stopPropagation();if(i>=0){applyPreview(previewModel,i);closeAddrMenu(true)}}
 else if(e.key==='Escape'){e.preventDefault();e.stopPropagation();closeAddrMenu(true)}
 else if(e.key==='Tab')closeAddrMenu(false);
};
$('pp-close').onclick=()=>ppDialog.close();
ppDialog.addEventListener('cancel',e=>{if(!addrMenuOpen())return;e.preventDefault();closeAddrMenu(true)});
ppDialog.addEventListener('close',()=>closeAddrMenu(false));
ppDialog.addEventListener('scroll',()=>{if(addrMenuOpen())placeAddrMenu()});
window.addEventListener('resize',()=>{if(addrMenuOpen())placeAddrMenu()});
ppDialog.addEventListener('click',e=>{
 if(addrMenuOpen()&&!e.target.closest('#pp-addr')&&!e.target.closest('#pp-addr-menu'))closeAddrMenu(false);
 if(e.target!==ppDialog)return;const r=ppDialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)ppDialog.close()
});

 function openChoices(choices, subtitle){
  previewModel={choices:choices||[],discoveryFailed:false};
  fillPreview(previewModel,0);
  $('pp-status').hidden=true;
  $('pp-sub').textContent=subtitle||tr('h.scan_with_a_phone_to_open');
  $('pp-copy').textContent=tr('h.copy_preview_link');
  if(!ppDialog.open)ppDialog.showModal();
 }
 function open(opts){
  opts=opts||{};
  const rev=opts.rev||'', start=opts.start||'', ticket=++previewTicket;
  const page=opts.page||{origin:location.origin,base:''};
  previewModel=buildPreviewChoices(page, null, rev, start);
  fillPreview(previewModel, 0);
  $('pp-status').hidden=true;
  $('pp-sub').textContent=opts.subtitle||tr('h.scan_with_a_phone_to_open');
  $('pp-copy').textContent=tr('h.copy_preview_link');
  if(!ppDialog.open)ppDialog.showModal();
  const hostsUrl=opts.hostsUrl||'/api/preview-hosts';
  fetch(hostsUrl,{cache:'no-store'}).then(res=>{if(!res.ok)throw new Error('preview-hosts');return res.json()}).then(data=>{
   if(ticket!==previewTicket||!ppDialog.open)return;
   const keep=$('pp-url').value;
   previewModel=buildPreviewChoices(page, data, rev, start);
   fillPreview(previewModel, previewIndexFor(previewModel.choices, keep));
   $('pp-status').hidden=!previewModel.discoveryFailed;
   if(previewModel.discoveryFailed)$('pp-status').textContent=tr('c.ppDiscoveryFailed');
  }).catch(()=>{
   if(ticket!==previewTicket||!ppDialog.open)return;
   $('pp-status').hidden=false;$('pp-status').textContent=tr('c.ppDiscoveryFailed');
  });
 }
 return {open:open, openChoices:openChoices, isOpen:function(){return !!ppDialog.open}};
}
// </phone-preview-dialog>
