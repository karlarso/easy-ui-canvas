// SPDX-License-Identifier: Apache-2.0 AND MIT
// QR encoding and the phone-preview dialog live in preview.js (Nayuki QR, MIT); see NOTICE.
// <scroll-lock> Wheel-round routing. Pure logic (no DOM globals) so node tests can load this block verbatim.
// A "round" is a run of wheel events with no gap longer than `gap` ms (trackpad inertia belongs to the same round).
// The target (frame scroller vs canvas) is decided once, on the first event of a round, and stays until the round ends.
function createWheelRouter(opts){
 const gap=opts.gap==null?180:opts.gap,isFrame=opts.isFrame,styleOf=opts.styleOf;
 let lastT=-Infinity,lock=null;
 function canScroll(el,vertical,dir){
  const s=styleOf(el),ov=vertical?s.overflowY:s.overflowX;
  if(ov!=='auto'&&ov!=='scroll'&&ov!=='overlay')return false;
  const size=vertical?el.scrollHeight-el.clientHeight:el.scrollWidth-el.clientWidth;
  if(!(size>1))return false;
  const pos=vertical?el.scrollTop:el.scrollLeft;
  return dir<0?pos>0:pos<size-1;
 }
 function frameOf(el){for(;el;el=el.parentElement)if(isFrame(el))return el;return null}
 // Nearest ancestor (up to and including the frame root) that can still move in this direction.
 function findScroller(start,vertical,dir){for(let el=start;el;el=el.parentElement){if(canScroll(el,vertical,dir))return el;if(isFrame(el))break}return null}
 function route(ev){
  if(ev.ctrl)return{action:'zoom',frame:null,scroller:null,newRound:false};
  if(!ev.dx&&!ev.dy)return{action:'noop',frame:lock&&lock.frame,scroller:null,newRound:false};
  const vertical=Math.abs(ev.dy)>=Math.abs(ev.dx),dir=Math.sign(vertical?ev.dy:ev.dx);
  const fresh=!lock||!(ev.t-lastT<=gap);
  if(fresh){
   const frame=frameOf(ev.target);
   if(!frame)lock={kind:'canvas',reason:'blank'};
   else if(ev.space)lock={kind:'canvas',reason:'space'};
   else if(findScroller(ev.target,vertical,dir))lock={kind:'frame',frame,target:ev.target};
   else lock={kind:'canvas',reason:'frame-unscrollable'};
  }
  lastT=ev.t;
  if(lock.kind==='canvas')return{action:'pan',frame:null,scroller:null,newRound:fresh,reason:lock.reason};
  // Inside a locked round the scroller is re-picked per event (nested scrollers chain inside the frame);
  // when nothing can move any more the event is swallowed: it never reaches the canvas.
  const start=ev.target&&lock.frame.contains(ev.target)?ev.target:lock.target;
  return{action:'scroll',frame:lock.frame,scroller:findScroller(start,vertical,dir),newRound:fresh};
 }
 return{route,reset(){lock=null;lastT=-Infinity},canScroll,findScroller,get lock(){return lock}};
}
// </scroll-lock>
// <flow-core> Pure helpers shared by the canvas "Flow" view and the /m/ phone page (node tests load this block verbatim).
// data-goto="<frame id>" marks a jump button. The tile view never looks at it.
const flowDemoEnd=()=>typeof tr==='function'?tr('flow.demoEnd'):'End of demo';
function canvasBasePath(pathname){const m=String(pathname||'').match(/^\/c\/([^/?#]+)/);return m?'/c/'+m[1]:''}
function canvasHomePath(pathname){const base=canvasBasePath(pathname);return base?base+'/':'/'}
function canvasApi(path,pathname){return canvasBasePath(pathname!=null?pathname:(typeof location!=='undefined'?location.pathname:''))+path}
function rewriteProjectUrls(html,base){if(!base)return html;return String(html).replace(/(\s(?:src|href)=["'])\/project\//gi,'$1'+base+'/project/').replace(/url\((['"]?)\/project\//gi,'url($1'+base+'/project/')}
function flowFrameUrl(rev,path){const prefix=canvasBasePath(typeof location!=='undefined'?location.pathname:'');return prefix+(rev?'/api/snapshots/'+encodeURIComponent(rev)+'/'+path.split('/').map(encodeURIComponent).join('/'):'/project/'+path)}
// Browse entry: ?start= (want) wins, then project.flow_start, then the first frame. An id that is not a frame falls through.
// This is the frame Flow view calls "Back to start" and the frame the phone preview (/m/) opens on.
function flowPickStart(ids,flowStart,want){for(const c of [want,flowStart])if(typeof c==='string'&&ids.includes(c))return c;return ids[0]}
// Phone preview load / refresh. Always the browse entry. hashFrame (location.hash) and historyFrame (history.state
// from the screen open before the refresh) are ignored: a reload must not resume them. The canvas Flow view is the
// opposite — flowBootFrame keeps a valid hash frame.
function mobileLoadFrame(o){
 o=o||{};
 return flowPickStart(o.ids||[],o.flowStart,o.want);
}
function mobileHashFrame(hash){
 try{return new URLSearchParams(String(hash||'').replace(/^#/,'')).get('frame')||''}catch(e){return ''}
}
// history.state.f captured at the start of this document, when it is not the browse entry. A popstate that names it
// is the browser replaying the screen from before a refresh; mobilePopTarget ignores that one.
function mobileReplayFrame(restored,entry){return typeof restored==='string'&&restored&&restored!==entry?restored:''}
// null: ignore this popstate (it is the pre-refresh replay). Otherwise the frame to show.
function mobilePopTarget(replay,stateFrame,entry,ids){
 if(replay&&stateFrame===replay)return null;
 return typeof stateFrame==='string'&&(ids||[]).includes(stateFrame)?stateFrame:entry;
}
// Canvas Flow view only: a reload stays on the hashed frame. An unknown id falls through to the browse entry.
function flowBootFrame(ids,flowStart,hashFrame){return flowPickStart(ids,flowStart,hashFrame)}
// What a click means in flow mode: {kind:'goto',id,el} | {kind:'demo',el} | null (leave the event alone: inputs, text selection, ...).
// Only a, button, [role=button] and elements with data-goto are intercepted; data-goto on an ancestor of the clicked element counts.
function flowClickAction(target,root,ids){
 if(!target||!target.closest||!root)return null;
 const g=target.closest('[data-goto]');
 if(g&&root.contains(g)){const v=(g.getAttribute('data-goto')||'').trim();if(v)return ids.includes(v)?{kind:'goto',id:v,el:g}:{kind:'demo',el:g,missing:v}}
 const c=target.closest('a,button,[role="button"]');
 if(c&&root.contains(c))return{kind:'demo',el:c};
 return null;
}
// What the board's comment click handler does with a click (it runs before the Flow jump handler, both in the capture phase on the board).
// s = {history, editorOpen, flow, commentMode, hasTarget (inside a [data-comment]), onButton}. Returns:
//  'close-editor' history view: read-only, a click only closes an open comment box; 'block' a comment box is open (or comment mode is on in the Flow view and the click hit nothing commentable): swallow the click, no jump;
//  'hint' tile view, comment mode off, a button was clicked: show the design-preview hint; 'select' select the element and open the comment box; 'ignore' do nothing (in the Flow view the jump handler then sees the click).
function commentClickPlan(s){
 if(s.history)return s.editorOpen?'close-editor':'ignore';
 if(s.editorOpen)return'block';
 if(s.boxSelect)return'ignore';
 if(!s.hasTarget)return s.flow&&s.commentMode?'block':'ignore';
 if(!s.commentMode)return !s.flow&&s.onButton?'hint':'ignore';
 return'select';
}
// Bottom hint that disappears by itself (1.5 s).
function createDemoToast(el,ms){ms=ms||1500;let t=0;return function(text){el.textContent=text||flowDemoEnd();el.classList.add('show');clearTimeout(t);t=setTimeout(()=>el.classList.remove('show'),ms)}}
// </flow-core>
// <tile-layout> Tile view layout: the one function behind the board (dimensions, frame placement) and the minimap (frameBoxes), so they cannot drift. Pure (no DOM); node tests load this block verbatim.
// Frames keep their order and are cut into sections by consecutive runs of the same `group` (blank or missing = no group). A section starts on a new row; a grouped section has a title bar above its grid.
// Each section has its own column count (project.groupColumns[group], else project.columns, else 3; at most the frames in the section) and its own column widths (widest frame per column in that section).
// Optional titleHeights: content height (px) of each frame's title bar, measured in the browser. Each row uses max(TILE.titleH, the heights in that row), so a wrapped title grows the row, every frame in the row shares that title bar (phones stay level) and later rows move down. Missing, non-finite or smaller values keep TILE.titleH.
// A project without any group is one section: same columns, sizes and positions as the old single global grid when titleHeights is omitted. Returns {boxes: [{x,y,w,h}] per frame, sections: [{group,start,count,cols,rows,x,y,w,h,bar}], w, h}.
const TILE={gapX:40,gapY:44,pad:12,titleH:68,barH:36,barGap:20,sectionGap:72,columns:3};
function tileGroupOf(f){const g=f&&f.group;return typeof g==='string'&&g.trim()?g:''}
function tilePositive(v){return typeof v==='number'&&Number.isInteger(v)&&v>=1?v:0}
function tileLayout(project,titleHeights){
 const T=TILE,frames=project.frames||[],gc=project.groupColumns&&typeof project.groupColumns==='object'?project.groupColumns:null,baseCols=tilePositive(project.columns)||T.columns;
 const boxes=new Array(frames.length),sections=[];let y=T.pad,maxW=0,end=T.pad;
 const th=Array.isArray(titleHeights)?titleHeights:null;
 const titlePx=i=>{const h=th&&th[i];return typeof h==='number'&&Number.isFinite(h)&&h>T.titleH?h:T.titleH};
 for(let i=0;i<frames.length;){
  const group=tileGroupOf(frames[i]);let j=i+1;while(j<frames.length&&tileGroupOf(frames[j])===group)j++;
  const n=j-i,own=group&&gc&&Object.prototype.hasOwnProperty.call(gc,group)?tilePositive(gc[group]):0,cols=Math.min(own||baseCols,n),rows=Math.ceil(n/cols);
  const widths=Array(cols).fill(0),heights=Array(rows).fill(0),rowTitle=Array(rows).fill(T.titleH);
  for(let k=0;k<n;k++){const f=frames[i+k],r=Math.floor(k/cols);widths[k%cols]=Math.max(widths[k%cols],f.width);rowTitle[r]=Math.max(rowTitle[r],titlePx(i+k))}
  for(let k=0;k<n;k++){const f=frames[i+k],r=Math.floor(k/cols);heights[r]=Math.max(heights[r],f.height+rowTitle[r])}
  const xs=[T.pad];for(let c=1;c<cols;c++)xs[c]=xs[c-1]+widths[c-1]+T.gapX;
  const top=y,gridTop=top+(group?T.barH+T.barGap:0),ys=[gridTop];for(let r=1;r<rows;r++)ys[r]=ys[r-1]+heights[r-1]+T.gapY;
  for(let k=0;k<n;k++){const f=frames[i+k],r=Math.floor(k/cols);boxes[i+k]={x:xs[k%cols],y:ys[r],w:f.width,h:f.height+rowTitle[r]}}
  const w=widths.reduce((a,b)=>a+b,0)+(cols-1)*T.gapX;end=ys[rows-1]+heights[rows-1];
  sections.push({group,start:i,count:n,cols,rows,x:T.pad,y:top,w,h:end-top,bar:group?{x:T.pad,y:top,w,h:T.barH}:null});
  maxW=Math.max(maxW,w);y=end+T.sectionGap;i=j;
 }
 return{boxes,sections,w:maxW+2*T.pad,h:end+T.pad};
}
// </tile-layout>
function tileProject(proj){
 if(typeof innerWidth==='number'&&innerWidth<=700)return Object.assign({},proj,{columns:2,groupColumns:null});
 return proj;
}
// <lazy-frames> Desktop start-up camera and which frames to load (only frames near the visible area are fetched). Pure (no DOM); node tests load this block verbatim.
// initialCamera: the "fit window" scale (centred, at most 100%) when it is at least LAZY.minScale; otherwise LAZY.minScale with the board's top-left corner LAZY.edge px from the viewport's.
// framesInView: indices of the boxes (board coordinates) that touch the viewport grown by `margin` (a fraction of its size), nearest to the centre first.
// focusFrameCamera: pan that centres one tile box. Used once when leaving Flow; Flow navigation does not call it.
const LAZY={minScale:.5,edge:28,fitPad:56,margin:.5,concurrency:5};
function initialCamera(bw,bh,vw,vh){
 const fit=Math.max(.1,Math.min(1,(vw-LAZY.fitPad)/Math.max(bw,1),(vh-LAZY.fitPad)/Math.max(bh,1)));
 if(fit>=LAZY.minScale)return{scale:fit,panX:(vw-bw*fit)/2,panY:(vh-bh*fit)/2};
 return{scale:LAZY.minScale,panX:LAZY.edge,panY:LAZY.edge};
}
function framesInView(boxes,cam,vw,vh,margin){
 const mx=vw*margin,my=vh*margin,out=[];
 (boxes||[]).forEach((b,i)=>{const l=cam.panX+b.x*cam.scale,t=cam.panY+b.y*cam.scale,r=l+b.w*cam.scale,bt=t+b.h*cam.scale;
  if(r>-mx&&l<vw+mx&&bt>-my&&t<vh+my)out.push({i,d:Math.hypot((l+r)/2-vw/2,(t+bt)/2-vh/2)})});
 return out.sort((a,b)=>a.d-b.d||a.i-b.i).map(x=>x.i);
}
// Pan that puts the centre of one tile-layout box at the centre of the viewport. Scale is not part of the result: the caller keeps it.
// null when there is nothing to aim at (missing box, bad numbers, empty viewport). The caller then leaves the camera where it is.
function focusFrameCamera(box,scale,vw,vh){
 if(!box||!(scale>0)||!(vw>0)||!(vh>0))return null;
 const x=box.x,y=box.y,w=box.w,h=box.h;
 if(![x,y,w,h].every(n=>typeof n==='number'&&Number.isFinite(n)))return null;
 return{panX:vw/2-(x+w/2)*scale,panY:vh/2-(y+h/2)*scale};
}
// </lazy-frames>
// <board-notes> Notes: free-standing HTML blocks on the board, outside every frame (project.notes). Pure (no DOM); node tests load this block verbatim.
// {id, path, x, y, width?, title?, anchor?}: x/y are board px, or measured from the top-left corner of the anchor frame's box (title included) when `anchor` names a frame.
// The server rejects bad entries; this function only keeps well-formed ones, so a hand-edited snapshot can never break the board.
const NOTE={width:320,max:20000};
function noteNum(v){return typeof v==='number'&&v>=0&&v<=NOTE.max}
function boardNotes(project){
 const list=project&&Array.isArray(project.notes)?project.notes:[],seen=new Set(),out=[];
 for(const n of list){
  if(!n||typeof n!=='object'||typeof n.id!=='string'||!/^[A-Za-z0-9_-]{1,120}$/.test(n.id)||seen.has(n.id)||typeof n.path!=='string'||!noteNum(n.x)||!noteNum(n.y))continue;
  const w=n.width==null?NOTE.width:n.width;if(!Number.isInteger(w)||w<40||w>4000)continue;
  seen.add(n.id);out.push({id:n.id,path:n.path,x:n.x,y:n.y,width:w,title:typeof n.title==='string'?n.title:'',anchor:typeof n.anchor==='string'?n.anchor:''});
 }
 return out;
}
// Top-left corner of a note on the board; `layout` is the result of tileLayout(project). An unknown anchor falls back to board coordinates.
function noteOrigin(note,project,layout){
 const i=note.anchor?(project.frames||[]).findIndex(f=>f.id===note.anchor):-1,b=i>=0&&layout.boxes[i]?layout.boxes[i]:{x:0,y:0};
 return{x:b.x+note.x,y:b.y+note.y};
}
// Target ids of the group title bars (one per grouped section; '' for a section without a bar). A group has no id of its own: its name is the identifier.
// 'group~<name>~title'; '~' and '%' in the name are percent-escaped so the name part never contains '~'. A name that starts another section later gets 'group~<name>~<n>~title' (n = 2, 3, ...).
// This is the only place that builds them; scripts/canvas.py (group_title_targets) mirrors it.
function groupTitleIds(sections){
 const seen=new Map();
 return sections.map(s=>{
  if(!s.bar)return'';
  const n=(seen.get(s.group)||0)+1;seen.set(s.group,n);
  return'group~'+s.group.replace(/%/g,'%25').replace(/~/g,'%7E')+(n>1?'~'+n:'')+'~title';
 });
}
// </board-notes>

// <keep-scroll> Opt-in scroll carry-over between frames (Flow view and /m/). An element with data-keep-scroll="<group>" hands its scroll position to the element with the same
// group name in the next frame that is shown. Put it on the scroll container; on a non-scrolling element the nearest scrollable ancestor (at most the .phone) is used.
// Frames without the attribute keep the old behaviour (a new frame starts at the top). The position is captured before the old frame is hidden (display:none drops scroll offsets)
// and applied after the new one is displayed and laid out; if its content is still too short to scroll that far (images / fonts / late layout), it is re-applied for a short while
// unless the user scrolls in the meantime.
function keepScrollGroup(el){return(el.getAttribute('data-keep-scroll')||'').trim()}
function keepScrollOwner(el,root){for(let n=el;n&&n!==root;n=n.parentElement){const c=getComputedStyle(n);if(/auto|scroll|overlay|hidden/.test(c.overflowX+' '+c.overflowY))return n}return root}
function keepScrollCapture(root){
 const saved=new Map();if(!root)return saved;
 root.querySelectorAll('[data-keep-scroll]').forEach(el=>{const g=keepScrollGroup(el);if(saved.has(g))return;const sc=keepScrollOwner(el,root);saved.set(g,{top:sc.scrollTop,left:sc.scrollLeft})});
 return saved;
}
let keepScrollRun=0;
function keepScrollRestore(root,saved){
 const run=++keepScrollRun;if(!root||!saved.size)return;
 const jobs=[],seen=new Set();
 root.querySelectorAll('[data-keep-scroll]').forEach(el=>{const g=keepScrollGroup(el),s=saved.get(g);if(!s||seen.has(g))return;seen.add(g);jobs.push({el:keepScrollOwner(el,root),top:s.top,left:s.left,last:null,done:false})});
 const t0=performance.now();
 const tick=()=>{
  if(run!==keepScrollRun||!root.isConnected||!root.getClientRects().length)return;
  let pending=false;
  for(const j of jobs){
   if(j.done)continue;const e=j.el;
   if(j.last&&(e.scrollTop!==j.last.top||e.scrollLeft!==j.last.left)){j.done=true;continue}
   e.scrollTop=j.top;e.scrollLeft=j.left;j.last={top:e.scrollTop,left:e.scrollLeft};
   if(Math.abs(j.last.top-j.top)>1||Math.abs(j.last.left-j.left)>1)pending=true;else j.done=true;
  }
  if(pending&&performance.now()-t0<1500)requestAnimationFrame(tick);
 };
 tick();
}
// </keep-scroll>
// <design-md> Tiny Markdown renderer for the read-only "Design notes" dialog (DESIGN.md). Pure (no DOM); node tests load this block verbatim.
// Supports headings, paragraphs, ordered / unordered (nested) lists, tables, quotes, rules, fenced code, **bold**, `code` and [text](http(s)/mailto link).
// Everything is HTML-escaped first; raw HTML is shown as text. Images are shown as plain text (no request); relative and other links show their text only.
function mdEsc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;')}
function mdSafeUrl(u){return /^(https?:\/\/[^\s<>"'`]+|mailto:[^\s<>"'`]+)$/i.test(u)}
const MD_IMG=/!\[[^\]\n]{0,500}\]\([^)\n]{0,2000}\)/y,MD_LINK=/\[([^\]\n]{1,500})\]\(\s*([^)\s]{1,2000})(?:\s+"[^"\n]*")?\s*\)/y;
function mdInline(s,noLink){
 let out='',i=0;const n=s.length;
 while(i<n){
  const c=s[i];
  if(c==='`'){let j=i;while(j<n&&s[j]==='`')j++;const run=s.slice(i,j);let k=s.indexOf(run,j);while(k>=0&&s[k+run.length]==='`'){k=s.indexOf(run,k+run.length+1)}
   if(k>j){let code=s.slice(j,k);if(code.length>1&&code[0]===' '&&code[code.length-1]===' '&&code.trim())code=code.slice(1,-1);out+='<code>'+mdEsc(code)+'</code>';i=k+run.length}else{out+=mdEsc(run);i=j}
   continue}
  if(c==='!'&&s[i+1]==='['){MD_IMG.lastIndex=i;const m=MD_IMG.exec(s);if(m){out+=mdEsc(m[0]);i+=m[0].length;continue}}
  if(c==='['&&!noLink){MD_LINK.lastIndex=i;const m=MD_LINK.exec(s);if(m){const label=mdInline(m[1],true);out+=mdSafeUrl(m[2])?'<a href="'+mdEsc(m[2])+'" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">'+label+'</a>':label;i+=m[0].length;continue}}
  if(c==='*'&&s[i+1]==='*'){const k=s.indexOf('**',i+2);if(k>i+2){out+='<strong>'+mdInline(s.slice(i+2,k),noLink)+'</strong>';i=k+2;continue}}
  out+=mdEsc(c);i++;
 }
 return out;
}
function mdCells(line){let t=line.trim();if(t[0]==='|')t=t.slice(1);if(t.length&&t[t.length-1]==='|'&&t[t.length-2]!=='\\')t=t.slice(0,-1);const cells=[];let cur='';for(let i=0;i<t.length;i++){const c=t[i];if(c==='\\'&&t[i+1]==='|'){cur+='|';i++}else if(c==='|'){cells.push(cur.trim());cur=''}else cur+=c}cells.push(cur.trim());return cells}
const MD_SEP=/^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/,MD_LI=/^( *)([-*+]|\d{1,9}[.)])[ \t]+(.*)$/,MD_FENCE=/^ {0,3}(```+|~~~+)/,MD_HEAD=/^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$/;
function mdList(items){
 let out='';const st=[];
 const open=it=>{const ord=/^\d/.test(it.mark),start=ord?parseInt(it.mark,10):0;out+=ord?'<ol'+(start>1?' start="'+start+'"':'')+'>':'<ul>';st.push({ind:it.ind,ord})};
 const close=()=>{out+='</li></'+(st.pop().ord?'ol':'ul')+'>'};
 for(const it of items){
  while(st.length&&it.ind<st[st.length-1].ind)close();
  const top=st[st.length-1],ord=/^\d/.test(it.mark);
  if(top&&top.ind===it.ind&&top.ord===ord)out+='</li>';
  else if(top&&top.ind===it.ind){close();open(it)}
  else open(it);
  out+='<li>'+it.lines.map(x=>mdInline(x)).join('<br>');
 }
 while(st.length)close();
 return out;
}
function renderDesignMd(src){
 const lines=String(src).replace(/^\uFEFF/,'').replace(/\r\n?/g,'\n').replace(/\t/g,'    ').split('\n');
 let out='',i=0;
 const blank=l=>!l.trim();
 const special=(l,next)=>MD_FENCE.test(l)||MD_HEAD.test(l)||MD_LI.test(l)||/^ {0,3}>/.test(l)||/^ {0,3}([-*_])( *\1){2,} *$/.test(l)||(l.includes('|')&&next!==undefined&&MD_SEP.test(next)&&next.includes('-')&&(next.includes('|')||l.trim()[0]==='|'));
 while(i<lines.length){
  const l=lines[i];
  if(blank(l)){i++;continue}
  let m=MD_FENCE.exec(l);
  if(m){const f=m[1],buf=[];i++;while(i<lines.length&&!(lines[i].trim().startsWith(f[0].repeat(f.length))&&/^[`~]+\s*$/.test(lines[i].trim()))){buf.push(lines[i]);i++}i++;out+='<pre><code>'+mdEsc(buf.join('\n'))+'</code></pre>';continue}
  m=MD_HEAD.exec(l);
  if(m){const lv=Math.min(m[1].length+2,6);out+='<h'+lv+'>'+mdInline(m[2])+'</h'+lv+'>';i++;continue}
  if(/^ {0,3}([-*_])( *\1){2,} *$/.test(l)){out+='<hr>';i++;continue}
  if(/^ {0,3}>/.test(l)){const buf=[];while(i<lines.length&&/^ {0,3}>/.test(lines[i])){buf.push(lines[i].replace(/^ {0,3}> ?/,''));i++}out+='<blockquote>'+renderDesignMd(buf.join('\n'))+'</blockquote>';continue}
  if(l.includes('|')&&i+1<lines.length&&MD_SEP.test(lines[i+1])&&lines[i+1].includes('-')&&(lines[i+1].includes('|')||l.trim()[0]==='|')){
   const head=mdCells(l),al=mdCells(lines[i+1]).map(x=>/^:-+:$/.test(x)?'c':/^-+:$/.test(x)?'r':/^:-+$/.test(x)?'l':'');
   const cell=(tag,x,k)=>'<'+tag+(al[k]?' class="al-'+al[k]+'"':'')+'>'+mdInline(x||'')+'</'+tag+'>';
   out+='<div class="md-table"><table><thead><tr>'+head.map((x,k)=>cell('th',x,k)).join('')+'</tr></thead><tbody>';i+=2;
   while(i<lines.length&&!blank(lines[i])&&lines[i].includes('|')){const row=mdCells(lines[i]);out+='<tr>'+head.map((_,k)=>cell('td',row[k],k)).join('')+'</tr>';i++}
   out+='</tbody></table></div>';continue}
  m=MD_LI.exec(l);
  if(m){
   const items=[];
   while(i<lines.length){
    const mm=MD_LI.exec(lines[i]);
    if(mm&&!/^ {0,3}([-*_])( *\1){2,} *$/.test(lines[i])){items.push({ind:mm[1].length,mark:mm[2],lines:[mm[3]]});i++;continue}
    if(blank(lines[i])){let k=i;while(k<lines.length&&blank(lines[k]))k++;if(k<lines.length&&MD_LI.test(lines[k])&&!/^ {0,3}([-*_])( *\1){2,} *$/.test(lines[k])){i=k;continue}break}
    if(/^ +\S/.test(lines[i])&&!special(lines[i],lines[i+1])){items[items.length-1].lines.push(lines[i].trim());i++;continue}
    break;
   }
   out+=mdList(items);continue}
  const buf=[l.trim()];i++;
  while(i<lines.length&&!blank(lines[i])&&!special(lines[i],lines[i+1])){buf.push(lines[i].trim());i++}
  out+='<p>'+buf.map(x=>mdInline(x)).join('<br>')+'</p>';
 }
 return out;
}
// </design-md>
// <frame-ref> "Copy frame reference": plain text that points a person (or an AI chat) at one frame of this canvas. The page builds it from what it already knows:
// the address it was opened with (location.origin), the canvas id (/healthz), the snapshot rev and the frame. Never a file path, no server endpoint. Pure (no DOM); node tests load this block verbatim.
// o.rev is the snapshot shown in the text; the link carries &rev only for a history version (o.history), so a link copied from the latest version opens the live canvas.
// Numbered canvas ids are shown as #1, #2, … The stored id and /healthz id stay digits (a bare # is a URL fragment). A value that already starts with # is kept.
// Exactly 6 digits are left alone: that shape is also a legacy random id. /healthz display_id carries the hash for a real numbered canvas of any length.
// Keep frameRefCanvasLabel in sync with canvasLabel in list.html (that page does not load this file): server display_id wins there; this fallback is the same '#' + digits rule, except exactly 6 digits.
function frameRefHome(path){return typeof path==='string'&&(path==='/'||/^\/c\/(?:[1-9]\d*|[a-z0-9]{6})\/$/.test(path))?path:'/'}
function frameRefLink(origin,frameId,rev,path){const p=new URLSearchParams();p.set('view','flow');p.set('frame',String(frameId||''));if(rev)p.set('rev',rev);const home=frameRefHome(path);return String(origin||'').replace(/\/+$/,'')+home+'#'+p.toString()}
function frameRefCanvasLabel(id){const s=String(id==null?'':id);if(!s||s.charAt(0)==='#')return s;return /^[1-9]\d*$/.test(s)&&s.length!==6?'#'+s:s}
function frameRefText(o,tr){
 const home=frameRefHome(o.path),base=String(o.origin||'').replace(/\/+$/,'')+home,f=o.frame||{},id=String(f.id||''),title=String(f.title||'').trim(),rev=o.rev?String(o.rev):'';
 const lines=[tr('c.ref.head'),o.canvasId?tr('c.ref.canvas',{url:base,id:frameRefCanvasLabel(o.canvasId)}):tr('c.ref.canvasNoId',{url:base})];
 if(rev)lines.push(tr('c.ref.rev',{rev}));
 lines.push(title&&title!==id?tr('c.ref.frame',{id,title}):tr('c.ref.frameNoTitle',{id}),tr('c.ref.link',{url:frameRefLink(o.origin,id,o.history?rev:'',home)}));
 return lines.join('\n');
}
// The newest usable snapshot in a GET /api/snapshots list (the server sorts it newest first); '' when there is none.
function latestSnapshotRev(list){if(!Array.isArray(list))return'';const it=list.find(x=>x&&x.valid!==false&&typeof x.rev==='string'&&x.rev);return it?it.rev:''}
// </frame-ref>
// <element-address> Plain text for "Copy element address" in the add-comment box.
// The canvas line is the same as a frame reference (origin + canvas id). The revision is the one the caller is showing:
// a history snapshot, or the revision the tab loaded — not the newest snapshot. Element ID is the comment target
// (the host id comments already store): <frame id>--<data-ui-id>, <frame id>--screen, <frame id>~title,
// <frame id>~subtitle, group~<group>~title, ~note~<note id>, ~note~<note id>~<data-ui-id>.
// No file path and no server endpoint. Needs frameRefCanvasLabel from <frame-ref>. Pure (no DOM); node tests load both blocks verbatim.
function elementAddressText(o, tr){
 const one=s=>String(s==null?'':s).replace(/[\r\n]+/g,' ').trim();
 const home=frameRefHome(o.path), base=String(o.origin||'').replace(/\/+$/,'')+home, rev=o.rev?String(o.rev):'';
 const frameId=String(o.frameId||''), title=one(o.frameTitle), element=one(o.element), target=String(o.target==null?'':o.target);
 const lines=[tr('c.addr.head'), o.canvasId?tr('c.ref.canvas',{url:base,id:frameRefCanvasLabel(o.canvasId)}):tr('c.ref.canvasNoId',{url:base})];
 if(rev)lines.push(tr('c.addr.rev',{rev}));
 if(frameId)lines.push(title&&title!==frameId?tr('c.ref.frame',{id:frameId,title}):tr('c.ref.frameNoTitle',{id:frameId}));
 else lines.push(tr('c.addr.frameCanvas'));
 lines.push(tr('c.addr.element',{element}), tr('c.addr.target',{target}));
 return lines.join('\n');
}
// </element-address>
// <history-link> Shareable URL for the snapshot on screen. The id is the snapshots/ directory name (the same rev as History and /m/?rev=).
// ?rev= on the canvas page pins that snapshot. A Flow hash (#view=flow&frame=&rev=) still pins one when ?rev= is absent; when both name a rev, ?rev= wins.
// An id the server would reject (empty, leading dot, longer than 120, or outside [A-Za-z0-9._-]) is not a pin. Pure (no DOM); node tests load this block verbatim.
function historyRevOk(rev){return typeof rev==='string'&&rev.length>0&&rev.length<=120&&rev.charAt(0)!=='.'&&/^[A-Za-z0-9._-]+$/.test(rev)}
function historyQueryRev(search){try{const v=new URLSearchParams(String(search||'').replace(/^\?/,'')).get('rev');return historyRevOk(v)?v:''}catch(e){return ''}}
function historyQueryRejected(search){try{const p=new URLSearchParams(String(search||'').replace(/^\?/,''));return p.has('rev')&&!historyRevOk(p.get('rev'))}catch(e){return false}}
function historyHashRev(hash){try{const p=new URLSearchParams(String(hash||'').replace(/^#/,''));if(p.get('view')!=='flow')return '';const rev=p.get('rev')||'';return historyRevOk(rev)?rev:''}catch(e){return ''}}
function historyBootRev(search,hash){const q=historyQueryRev(search);return q||historyHashRev(hash)}
function historySearch(search,rev){const p=new URLSearchParams(String(search||'').replace(/^\?/,''));if(rev)p.set('rev',rev);else p.delete('rev');const s=p.toString();return s?'?'+s:''}
function historyShareUrl(o){o=o||{};const origin=String(o.origin||'').replace(/\/+$/,''),rev=historyRevOk(o.rev)?o.rev:'';let home=typeof o.path==='string'&&o.path?o.path:'/';if(home.charAt(0)!=='/')home='/'+home;if(!home.endsWith('/'))home+='/';if(!rev)return origin+home;const q=new URLSearchParams();q.set('rev',rev);let url=origin+home+'?'+q.toString();if(o.flow){const p=new URLSearchParams();p.set('view','flow');if(o.frame)p.set('frame',String(o.frame));p.set('rev',rev);url+='#'+p.toString()}return url}
// Bound addresses for one history version. Same host rules as phone preview: the open page is first, 0.0.0.0 and :: are
// not links, and a host already in the list is not repeated. No bound address still leaves the open page's link.
function historyBareHost(host){return String(host==null?'':host).trim().replace(/^\[|\]$/g,'').split('%')[0]}
function historyUnspecifiedHost(host){const bare=historyBareHost(host).toLowerCase();return bare==='0.0.0.0'||bare==='::'||bare==='::0'||bare==='0::0'}
function historyLoopbackHost(host){const bare=historyBareHost(host).toLowerCase();return bare==='localhost'||bare.endsWith('.localhost')||bare==='::1'||/^127(?:\.\d{1,3}){3}$/.test(bare)}
function historyOriginKey(url){try{return new URL(url).origin}catch(e){return ''}}
function historyProtocol(origin){const m=String(origin||'').match(/^([a-zA-Z][a-zA-Z0-9+.-]*):/);return m?m[1].toLowerCase():'http'}
function historyOriginFor(protocol, host, port){const bare=historyBareHost(host),formatted=bare.indexOf(':')>=0?'['+bare+']':bare;let url=String(protocol||'http').replace(/:$/,'').toLowerCase()+'://'+formatted;if(port!=null&&port!=='')url+=':'+port;return url}
function historyChoiceLabel(choice, labels){
 labels=labels||{};choice=choice||{};
 const access=labels[choice.access]||(choice.access?labels.explicit||'':'');
 const current=choice.current?(labels.current||''):'';
 const parts=[];if(access)parts.push(access);if(current&&current!==access)parts.push(current);
 return {access:access,current:current,kind:parts.join(' · '),url:choice.url||''};
}
function historyLinkChoices(page, report, share){
 page=page||{};share=share||{};
 const origin=String(page.origin||'').replace(/\/+$/,''),rev=share.rev,flow=!!share.flow,frame=share.frame||'',path=share.path||page.path||'/';
 const choices=[],seen=new Map();
 function add(url, host, access, current){
  const key=historyOriginKey(url);if(!url||!key)return null;
  const prev=seen.get(key);
  if(prev){
   if(current)prev.current=true;
   if(access&&access!=='explicit'&&prev.access==='explicit')prev.access=access;
   prev.loopback=prev.loopback||historyLoopbackHost(host);
   return prev;
  }
  const item={url:url,host:historyBareHost(host),access:access||'explicit',current:!!current,loopback:historyLoopbackHost(host)};
  seen.set(key,item);choices.push(item);return item;
 }
 let host='';try{if(origin)host=new URL(origin).hostname}catch(e){host=''}
 const rows=report&&Array.isArray(report.addresses)?report.addresses:[];
 const port=report&&report.port!=null&&report.port!==''?report.port:null;
 const protocol=historyProtocol(origin);
 if(port!=null)rows.forEach(row=>{
  if(!row||historyUnspecifiedHost(row.address))return;
  const bare=historyBareHost(row.address);if(!bare||historyUnspecifiedHost(bare))return;
  add(historyShareUrl({origin:historyOriginFor(protocol,bare,port),rev:rev,flow:flow,frame:frame,path:path}),bare,row.access||'explicit',false);
 });
 let currentItem=null;
 if(origin&&host&&!historyUnspecifiedHost(host))currentItem=add(historyShareUrl({origin:origin,rev:rev,flow:flow,frame:frame,path:path}),host,historyLoopbackHost(host)?'local-only':'explicit',true);
 if(currentItem){const i=choices.indexOf(currentItem);if(i>0){choices.splice(i,1);choices.unshift(currentItem)}}
 if(!choices.length&&origin){
  let fb='';try{fb=new URL(origin).hostname}catch(e){fb=''}
  add(historyShareUrl({origin:origin,rev:rev,flow:flow,frame:frame,path:path}),fb,historyLoopbackHost(fb)?'local-only':'explicit',true);
 }
 return {choices:choices,discoveryFailed:!!(report&&report.discovery==='failed'),empty:choices.length===0};
}
// </history-link>
// <comment-copy> Plain text for "Copy for AI" and each comment card's "Copy this comment" button.
// One comment or many: the same header and the same fields (frame, element, element id, feedback text).
// Status and replies stay on the card; they are not part of this payload. meta.rev is the revision the caller is showing
// (the history snapshot rev, or the revision the tab loaded). meta.url is the canvas address on screen; omit it to leave
// the Canvas line out. Pure (no DOM); node tests load this block verbatim.
function fmtRegionNum(n){n=Number(n);if(!Number.isFinite(n))return'0';return String(Math.round(n))}
function commentCanvasUrl(origin,pathname,historyRev){const base=String(origin||'').replace(/\/+$/,'')+(pathname||'/');return historyRev?base+'?rev='+encodeURIComponent(String(historyRev)):base}
function commentFeedbackText(meta, rows, tr){
 meta=meta||{};
 let head=tr('c.fbHead',{name:meta.name,id:meta.id,rev:meta.rev});
 const url=typeof meta.url==='string'?meta.url.trim():'';
 if(url){const line=tr('c.fbCanvas',{url}),nl=head.indexOf('\n');head=nl<0?head+'\n'+line+'\n':head.slice(0,nl+1)+line+'\n'+head.slice(nl+1)}
 return head+(rows||[]).map((c,i)=>{
  if(c&&c.kind==='region'){
   const r=c.region||{},lines=[i+1+'. '+c.frame+' / '+c.element,tr('c.fbRegion',{x:fmtRegionNum(r.x),y:fmtRegionNum(r.y),w:fmtRegionNum(r.w),h:fmtRegionNum(r.h)})];
   const hits=Array.isArray(c.targets)?c.targets:[];
   if(hits.length)lines.push(tr('c.fbRegionTargets',{list:hits.map(t=>tr('c.fbRegionTarget',{target:t.target,element:t.element})).join(tr('c.fbRegionJoin'))}));
   lines.push(tr('c.fbOpinion',{text:c.text}));
   return lines.join('\n');
  }
  return tr('c.fbRow',{i:i+1,frame:c.frame,element:c.element,target:c.target,text:c.text});
 }).join('\n\n');
}
// </comment-copy>
// <export-version> Which row the export dialog offers, and the request that confirms it. Pure (no DOM).
// Row 0 is always the live canvas (the latest version), even when a history snapshot is on screen.
// A snapshot row is exported only by its own rev. An empty current_revision is not a list: the caller must not export.
function exportVersionRows(data, liveName){
 data=data||{};
 const rev=typeof data.current_revision==='string'?data.current_revision:'';
 if(!rev)return null;
 const liveFrames=Array.isArray(data.frames)?data.frames.length:(typeof data.frame_count==='number'?data.frame_count:null);
 const rows=[{kind:'live',rev:rev,name:typeof liveName==='string'?liveName:'',created_at:null,frames:liveFrames}];
 const list=Array.isArray(data.snapshots)?data.snapshots:[];
 list.forEach(it=>{if(!it||it.valid===false||typeof it.rev!=='string'||!it.rev)return;rows.push({kind:'snapshot',rev:it.rev,name:typeof it.name==='string'?it.name:'',created_at:it.created_at||null,frames:typeof it.frames==='number'?it.frames:null})});
 return rows;
}
function exportRequestPath(row){if(!row||row.kind!=='snapshot')return'/api/export-ui';return'/api/export-ui?rev='+encodeURIComponent(row.rev)}
// </export-version>
// <device-class> Phone, tablet, or desktop. A narrow window is not a phone. iPadOS reports Macintosh with touch points; that is a tablet.
function uicDeviceClass(ua, touchPoints){
 ua=String(ua||'');touchPoints=touchPoints|0;
 if(/iPad/i.test(ua)||(/Macintosh/i.test(ua)&&touchPoints>1&&!/iPhone/i.test(ua)))return'tablet';
 if(/iPhone|iPod|Windows Phone|IEMobile|BlackBerry|Opera Mini|Opera Mobi/i.test(ua))return'phone';
 if(/Android/i.test(ua))return/Mobile/i.test(ua)?'phone':'tablet';
 if(/webOS|Kindle|Silk|PlayBook|Tablet/i.test(ua))return'tablet';
 return'desktop';
}
function uicIsPhone(ua, touchPoints){return uicDeviceClass(ua, touchPoints)==='phone'}
// The phone page of a static export, next to the canvas page. Only ?start= is carried; the package is already one version.
function exportMobileHref(pageHref, start){
 const here=new URL(pageHref),dest=new URL('m/index.html',here),s=start!=null&&String(start)?String(start):here.searchParams.get('start');
 dest.search='';if(s)dest.searchParams.set('start',s);return dest.href;
}
// </device-class>
// <export-caps> Controls the static export may keep. Anything else in the toolbar is removed before handlers run.
const EXPORT_KEEP_IDS=['view-tile','view-flow','zoom-out','zoom-trigger','zoom-in','zoom-value','theme','phone-preview','canvas-more','design-notes','flow-back','flow-home','flow-screen-title','flow-screen-sub','flow-title','flow-frame-id','flow-rev','pp-title','pp-close','pp-sub','pp-addr-label','pp-addr-name','pp-addr','pp-addr-value','pp-addr-menu','pp-qr','pp-url','pp-hint','pp-status','pp-copy','dn-title','dn-close','dn-sub','dn-body','brand-title','demo-toast','toast','viewport','space','board','minimap','minimap-world','minimap-viewport','flow-bar','zoom-menu','phone-preview-dialog','design-dialog','pill-tile','pill-flow','pill-theme','foot-fit','foot-preview'];
const EXPORT_DROP_IDS=['brand-rename','canvas-drawer-toggle','canvas-drawer','canvas-drawer-backdrop','canvas-drawer-title','canvas-drawer-all','canvas-drawer-close','canvas-drawer-note','drawer-canvases','history','export-ui','shortcuts','annotate','annotate-point','annotate-box','comment-tools','open-comments','comment-count','history-banner','history-banner-rev','history-banner-meta','history-copy','history-back','history-menu','flow-copy-ref','comments','panel-comment-count','close-comments','bulk-all','comment-filter','copy-feedback','export','comment-more','bulk-count','bulk-clear','bulk-status','bulk-apply','bulk-delete','bulk-error','comment-list','shortcuts-dialog','shortcuts-title','close-shortcuts','bulk-confirm','bulk-dialog-title','bulk-confirm-label','bulk-dialog-error','bulk-cancel-delete','bulk-confirm-delete','editor','comment-form','cancel','selection-label','copy-element-address','layer-picker','layer-parent','comment-text','save-error','cancel-bottom','save','export-dialog','export-title','export-close','export-sub','export-versions','export-error','export-cancel','export-confirm','hist-link-dialog','hist-link-title','hist-link-close','hist-link-sub','hist-link-list','hist-link-status','hist-handoff-dialog','hist-handoff-title','hist-handoff-x','hist-handoff-url','hist-handoff-copy-link','hist-handoff-text','hist-handoff-copy-instruction','hist-handoff-back','hist-handoff-close','hist-handoff-status','more-design-notes','more-rename','more-fit','shortcuts-close-bottom','dn-copy','dn-close-bottom','hist-link-close-bottom','rename-close','rename-cancel','rename-save','pp-cancel','pill-comment'];
// </export-caps>
// <m-page> The /m/ phone page: read-only, one frame at a time. Reads only GET endpoints (frames), never comments or snapshot writes.
const IS_M_PAGE=location.pathname==='/m'||location.pathname.startsWith('/m/')||/\/c\/[^/]+\/m\/?$/.test(location.pathname)||/\/c\/[^/]+\/m\//.test(location.pathname);
function mobileMain(){
 const $=id=>document.getElementById(id);
 const fail=msg=>{const p=document.createElement('p');p.className='m-error';p.setAttribute('role','alert');p.textContent=msg;document.body.append(p)};
 let boot;try{boot=JSON.parse($('m-boot').textContent)}catch(e){fail(tr('m.err.data'));return}
 const rev=boot.snapshot===false?null:boot.rev,dispRev=boot.rev,frames=boot.frames||[],ids=frames.map(f=>f.id),meta=new Map(frames.map(f=>[f.id,f])),cache=new Map();
 if(!frames.length){const empty=$('m-empty');if(empty)empty.hidden=false;else fail(tr('m.err.noFrames'));return}
 const frameEl=$('m-frame'),phone=$('m-phone'),probe=$('m-probe'),demo=createDemoToast($('m-toast'));
 // A full load, including refresh, opens the browse entry. The hash and history.state are the screen from before
 // the refresh (or a deep link); they are not the entry. A popstate that replays that history entry is ignored
 // until the user navigates again, so Back after this load still walks the stack.
 const restoredFrame=history.state&&typeof history.state.f==='string'?history.state.f:'';
 const queryStart=new URLSearchParams(location.search).get('start');const want=(typeof boot.start==='string'&&boot.start)?boot.start:queryStart;const start=mobileLoadFrame({ids,flowStart:boot.flow_start,want:want,hashFrame:mobileHashFrame(location.hash),historyFrame:restoredFrame});
 if(typeof boot.html==='string'&&boot.start===start)cache.set(start,boot.html);
 let cur=null,seq=0,replay=mobileReplayFrame(restoredFrame,start);
 document.title=(boot.name||tr('m.defaultName'))+' · '+tr('h.mobile_preview')+(dispRev?tr('m.titleRev',{rev:dispRev}):'');
 if(dispRev){$('m-rev').hidden=false;$('m-rev').textContent=tr('m.revLabel',{rev:dispRev})}
 async function load(id){if(cache.has(id))return cache.get(id);if(boot.pages&&typeof boot.pages[id]==='string'){cache.set(id,boot.pages[id]);return boot.pages[id]}const res=await fetch(flowFrameUrl(rev,meta.get(id).path),{cache:'no-store'});if(!res.ok)throw new Error(tr('m.err.page'));const text=await res.text();cache.set(id,text);return text}
 function insets(){const s=getComputedStyle(probe);return{t:parseFloat(s.paddingTop)||0,r:parseFloat(s.paddingRight)||0,b:parseFloat(s.paddingBottom)||0,l:parseFloat(s.paddingLeft)||0}}
 // Screens narrower than the design width (390) scale the frame down (frame box stays at design width). Phone-sized screens (up to M_FILL_MAX) get a frame as wide as the screen at 1x, so
 // the frame, its overlays and the page background always cover the same area (a 390 box centred on a 402/430 screen left strips that dimming scrims and bottom sheets did not reach).
 // Only wider screens (tablet / landscape, > M_FILL_MAX) keep the centred 390 box. Height always fills the screen.
 const M_FILL_MAX=560;
 function layout(){const f=meta.get(cur)||{width:390},i=insets(),desk=innerWidth>700,top=i.t+(desk?108:0),aw=Math.max(1,innerWidth-i.l-i.r),ah=Math.max(1,innerHeight-top-i.b-(desk?16:56)),s=Math.min(1,aw/f.width),w=aw<=M_FILL_MAX?Math.max(f.width,aw/s):f.width;
  frameEl.style.width=w+'px';frameEl.style.height=(ah/s)+'px';frameEl.style.transform='translate('+(i.l+(aw-w*s)/2)+'px,'+top+'px) scale('+s+')'}
 // A full-cover overlay (scrim) inside the frame is often a <button>; the page-wide button style gives it a 9px radius, which shows as rounded screen corners. Square it off on the phone page only.
 function squareCovers(){const pr=phone.getBoundingClientRect();if(!pr.width)return;phone.querySelectorAll('button,a,div,span,section').forEach(el=>{const r=el.getBoundingClientRect();if(r.width<pr.width-2||r.height<pr.height-2)return;const c=getComputedStyle(el);if((c.position==='absolute'||c.position==='fixed')&&parseFloat(c.borderTopLeftRadius)>0)el.style.borderRadius='0'})}
 function syncNav(){const nav=$('m-nav');if(!nav)return;nav.hidden=false;const i=ids.indexOf(cur),f=meta.get(cur);$('m-current').textContent=f?(f.title||f.id):'';$('m-count').textContent=(i+1)+' / '+ids.length;$('m-prev').disabled=i<=0;$('m-next').disabled=i<0||i>=ids.length-1;const name=$('m-name');if(name&&boot.name)name.textContent=boot.name}
 function show(id,html){const keep=keepScrollCapture(phone);cur=id;frameEl.dataset.frameId=id;phone.innerHTML=rewriteProjectUrls(html,canvasBasePath(location.pathname));phone.scrollTop=0;layout();squareCovers();keepScrollRestore(phone,keep);syncNav()}
 async function go(id,push){if(!ids.includes(id)||(push&&id===cur))return;const mine=++seq;let html;try{html=await load(id)}catch(e){demo(tr('m.err.page'));return}if(mine!==seq)return;show(id,html);if(push){replay='';history.pushState({f:id},'')}}
 frameEl.addEventListener('click',e=>{const a=flowClickAction(e.target,phone,ids);if(!a)return;e.preventDefault();e.stopPropagation();if(a.kind==='goto')go(a.id,true);else demo()},true);
 frameEl.addEventListener('submit',e=>e.preventDefault(),true);
 addEventListener('popstate',e=>{const next=mobilePopTarget(replay,e.state&&e.state.f,start,ids);if(next===null)return;replay='';go(next,false)});
 if($('m-prev'))$('m-prev').onclick=()=>{const i=ids.indexOf(cur);if(i>0)go(ids[i-1],true)};
 if($('m-next'))$('m-next').onclick=()=>{const i=ids.indexOf(cur);if(i>=0&&i<ids.length-1)go(ids[i+1],true)};
 if($('m-refresh'))$('m-refresh').onclick=()=>{if(cur){cache.delete(cur);go(cur,false)}};
 addEventListener('keydown',e=>{if(e.key==='ArrowLeft'&&$('m-prev')&&!$('m-prev').disabled)$('m-prev').click();if(e.key==='ArrowRight'&&$('m-next')&&!$('m-next').disabled)$('m-next').click()});
 addEventListener('resize',layout);addEventListener('orientationchange',layout);
 try{history.replaceState({f:start},'',location.pathname+location.search)}catch(e){history.replaceState({f:start},'')}
 go(start,false).then(()=>{if(cur)setTimeout(()=>ids.forEach(id=>load(id).catch(()=>{})),300);else fail(tr('m.err.start'))});
}
// </m-page>
(async () => {
if(IS_M_PAGE){mobileMain();return}
const UIC=(window.UIC_EXPORT&&typeof window.UIC_EXPORT==='object')?window.UIC_EXPORT:null;
if(uicIsPhone(navigator.userAgent,navigator.maxTouchPoints||0)){
 if(UIC){location.replace(exportMobileHref(location.href));return}
 if(location.pathname===canvasHomePath(location.pathname)||location.pathname===canvasBasePath(location.pathname)){location.replace(canvasHomePath(location.pathname)+'m/'+(location.search||''));return}
}
if(UIC){
 const keep=new Set(EXPORT_KEEP_IDS);
 EXPORT_DROP_IDS.forEach(id=>{const el=document.getElementById(id);if(el)el.remove()});
 document.querySelectorAll('.toolbar button').forEach(el=>{if(!keep.has(el.id))el.remove()});
 const hint=document.querySelector('#flow-bar .fb-hint');if(hint)hint.remove();
 const prevFetch=window.fetch.bind(window);
 window.fetch=function(input,init){
  const url=typeof input==='string'?input:(input&&input.url)||'';
  let path='';try{path=new URL(url,location.href).pathname}catch(e){path=url}
  if(/^\/(api|healthz|project|tool)(\/|$)/.test(path))return Promise.reject(new Error('export-blocked'));
  return prevFetch(input,init);
 };
}
let project,liveProject;
if(UIC){project=UIC.project;liveProject=project}
else{const response=await fetch(canvasApi('/api/project'));if(!response.ok)throw new Error(tr('c.err.project'));project=await response.json();liveProject=project}
document.title=project.name+' · '+tr('h.ui_exploration_canvas');document.querySelector('.brand h1').textContent=project.name;document.querySelector('.brand p').textContent=project.id+' / '+project.revision;
const bulkSelected=new Set();let copyingFeedback=false;let flowMode=false;
const host=document.getElementById('board');
// Positions every frame node from tileLayout(tileProject(proj)) (CSS variables --x/--y, used by canvas.css) and adds one title bar per grouped section (a comment target outside every frame: id from groupTitleIds). Returns the nodes in DOM order.
function placeFrames(proj,nodes){
 const L=tileLayout(tileProject(proj)),out=[],ids=groupTitleIds(L.sections),at=(el,x,y)=>{el.style.setProperty('--x',x+'px');el.style.setProperty('--y',y+'px')};
 for(const [si,sec] of L.sections.entries()){
  if(sec.bar){const bar=document.createElement('div'),label=document.createElement('span');bar.className='group-bar';bar.id=ids[si];bar.dataset.comment=tr('c.groupTitle',{title:sec.group});bar.dataset.group=sec.group;bar.title=sec.group;label.textContent=sec.group;bar.append(label);at(bar,sec.bar.x,sec.bar.y);bar.style.width=sec.bar.w+'px';bar.style.height=sec.bar.h+'px';out.push(bar)}
  for(let k=sec.start;k<sec.start+sec.count;k++){at(nodes[k],L.boxes[k].x,L.boxes[k].y);out.push(nodes[k])}
 }
 return out;
}
// Builds the notes of `proj` (project.notes): free-standing blocks outside every frame. Same element convention as inside a frame (data-ui-id), host ids start with '~note~'.
async function buildNotes(proj,urlFor){
 const L=tileLayout(tileProject(proj));
 return Promise.all(boardNotes(proj).map(async n=>{
  const el=document.createElement('div'),base='~note~'+n.id,o=noteOrigin(n,proj,L);el.className='board-note';el.dataset.noteId=n.id;el.id=base;el.style.width=n.width+'px';el.style.setProperty('--x',o.x+'px');el.style.setProperty('--y',o.y+'px');
  el.dataset.comment=tr('c.noteWhole',{title:n.title||n.id});
  try{el.innerHTML=await readProjectFile(n.path,urlFor(n.path))}
  catch(e){el.replaceChildren(framePlaceholder(tr('c.err.frame',{path:n.path})));el.classList.add('note-error');return el}
  el.querySelectorAll('[data-ui-id]').forEach(e=>{e.id=base+'~'+e.dataset.uiId;e.dataset.comment=e.dataset.uiLabel||e.textContent.trim().slice(0,80)||e.dataset.uiId});
  return el;
 }));
}
// Frames are lazy: buildBoard() lays out an empty shell per frame (title, subtitle and a phone box of the right size with a placeholder) at once; the HTML of a frame
// is fetched only when it comes near the visible area (tile view), when it is shown (Flow view) or when something needs it (locating a comment). Each frame article
// carries data-load="idle|loading|loaded|error". A loaded frame is never unloaded. "?load=all" (or window.uicLoadAllFrames()) loads every frame.
const FRAME_REF_ICON='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/></svg>';
const FRAME_PREVIEW_ICON='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="7" y="3" width="10" height="18" rx="2"/><circle cx="12" cy="17.5" r=".7" fill="currentColor" stroke="none"/></svg>';
function frameActionButton(cls,label,icon){const b=document.createElement('button');b.type='button';b.className=cls;b.title=label;b.setAttribute('aria-label',label);b.innerHTML=icon;return b}
function frameShell(f){const article=document.createElement('article');article.className='frame';article.dataset.frame=f.title;article.dataset.frameId=f.id;article.dataset.load='idle';article.style.width=f.width+'px';article._frame=f;const header=document.createElement('header');header.className='frame-title';const h=document.createElement('h2');h.textContent=f.title;h.id=f.id+'~title';h.dataset.comment=tr('c.frameTitle',{title:f.title});const sub=document.createElement('p');sub.textContent=[f.group,f.state].filter(Boolean).join(' / ');if(sub.textContent){sub.id=f.id+'~subtitle';sub.dataset.comment=tr('c.frameSubtitle',{text:sub.textContent})}const actions=document.createElement('div');actions.className='frame-actions';if(!UIC)actions.append(frameActionButton('frame-ref',tr('h.copy_reference_name'),FRAME_REF_ICON));const preview=frameActionButton('frame-preview',tr('h.mobile_preview'),FRAME_PREVIEW_ICON);preview.setAttribute('aria-haspopup','dialog');actions.append(preview);header.append(h,actions,sub);const phone=document.createElement('div');phone.className='phone';phone.style.width=f.width+'px';phone.style.height=f.height+'px';phone.id=f.id+'--screen';phone.dataset.comment=tr('c.wholeLayout',{title:f.title});phone.append(framePlaceholder(tr('c.loading')));article.append(header,phone);return article}
function framePlaceholder(label){const ph=document.createElement('div');ph.className='frame-placeholder';ph.setAttribute('aria-hidden','true');ph.dataset.label=label;return ph}
function fillFrame(article,fragment){const f=article._frame,phone=article.querySelector('.phone');phone.innerHTML=rewriteProjectUrls(fragment,canvasBasePath(location.pathname));phone.querySelectorAll('[data-ui-id]').forEach(el=>{el.id=f.id+'--'+el.dataset.uiId;el.dataset.comment=el.dataset.uiLabel||el.textContent.trim().slice(0,80)||el.dataset.uiId})}
// Lays out the shells of `proj` (no frame HTML is fetched here) plus its notes. Returns {nodes, frames: [article per frame], urlFor}.
async function buildBoard(proj,urlFor){const frames=proj.frames.map(frameShell);return{nodes:placeFrames(proj,frames).concat(await buildNotes(proj,urlFor)),frames,urlFor}}
const loader={gen:0,active:0,queue:new Map(),waiters:new Map(),frames:[],urlFor:null,boxes:[],hold:false};
// Measured title-bar heights for the project on screen. Null until the tile view can measure the shells; Flow view hides the titles, and the next return to the tile view measures them.
let tileTitleHeights=null;
// Reads each title's content height (CSS min-height keeps a one-line bar at TILE.titleH) and places frames, group bars and notes from tileLayout so a wrapped title grows its whole row.
function syncTileHeights(proj){
 if(document.body.classList.contains('flow-mode')||!(loader.frames&&loader.frames.length))return false;
 const measured=loader.frames.map(article=>{
  const header=article.querySelector(':scope>.frame-title');if(!header)return TILE.titleH;
  const prev=header.style.height;header.style.height='auto';const h=header.offsetHeight;header.style.height=prev;return h>0?h:TILE.titleH;
 });
 tileTitleHeights=measured;
 const L=tileLayout(tileProject(proj),measured),at=(el,x,y)=>{el.style.setProperty('--x',x+'px');el.style.setProperty('--y',y+'px')};
 const bars=[...host.querySelectorAll(':scope>.group-bar')];let bi=0;
 L.sections.forEach(sec=>{
  if(sec.bar){const bar=bars[bi++];if(bar){at(bar,sec.bar.x,sec.bar.y);bar.style.width=sec.bar.w+'px';bar.style.height=sec.bar.h+'px'}}
  for(let k=sec.start;k<sec.start+sec.count;k++){
   const el=loader.frames[k],b=L.boxes[k],f=proj.frames[k];if(!el||!b||!f)continue;
   at(el,b.x,b.y);const header=el.querySelector(':scope>.frame-title');
   if(header&&typeof f.height==='number')header.style.height=(b.h-f.height)+'px';
  }
 });
 const notes=boardNotes(proj);
 host.querySelectorAll(':scope>.board-note').forEach(el=>{const n=notes.find(x=>x.id===el.dataset.noteId);if(!n)return;const o=noteOrigin(n,proj,L);at(el,o.x,o.y)});
 loader.boxes=L.boxes;return true;
}
function useBoard(built,proj){loader.gen++;loader.queue.clear();for(const list of loader.waiters.values())list.forEach(done=>done(false));loader.waiters.clear();loader.frames=built.frames;loader.urlFor=built.urlFor;host.replaceChildren(...built.nodes);tileTitleHeights=null;if(!syncTileHeights(proj))loader.boxes=tileLayout(tileProject(proj)).boxes}
function frameArticleById(id){return loader.frames.find(a=>a.dataset.frameId===id)||null}
function loaderPump(){
 while(loader.active<LAZY.concurrency&&loader.queue.size){let best=null,pri=Infinity;for(const [a,q] of loader.queue)if(q.pri<pri){pri=q.pri;best=a}loader.queue.delete(best);loadFrame(best)}
}
async function loadFrame(article){
 const gen=loader.gen,f=article._frame;article.dataset.load='loading';loader.active++;let ok=false;
 try{const fragment=await readProjectFile(f.path,loader.urlFor(f.path));if(gen===loader.gen){fillFrame(article,fragment);ok=true}}
 catch(e){if(gen===loader.gen)console.warn(tr('c.err.frame',{path:f.path}),e)}
 finally{
  loader.active--;
  if(gen===loader.gen){article.dataset.load=ok?'loaded':'error';if(!ok){const phone=article.querySelector('.phone');phone.replaceChildren(framePlaceholder(tr('c.err.frame',{path:f.path})))}
   const list=loader.waiters.get(article);loader.waiters.delete(article);if(list)list.forEach(done=>done(ok));frameLoaded(article)}
  loaderPump();
 }
}
// Queue one frame. kind 'urgent' (shown or located now) goes first and also retries a failed frame; 'background' (Flow prefetch, load all) goes last. Resolves to true once filled.
function ensureFrame(article,kind){
 if(!article)return Promise.resolve(false);const st=article.dataset.load;
 if(st==='loaded')return Promise.resolve(true);
 if(st==='error'){if(kind!=='urgent')return Promise.resolve(false);article.dataset.load='idle'}
 return new Promise(done=>{const list=loader.waiters.get(article)||[];list.push(done);loader.waiters.set(article,list);
  if(article.dataset.load==='idle'){const pri=kind==='urgent'?-1e9-loader.waiters.size:1e9+loader.frames.indexOf(article),old=loader.queue.get(article);if(!old||pri<old.pri)loader.queue.set(article,{pri,kind})}
  loaderPump()});
}
function uicLoadAllFrames(){return Promise.all(loader.frames.map(a=>ensureFrame(a,'background')))}
window.uicLoadAllFrames=uicLoadAllFrames;
let visibleRaf=0;function scheduleVisible(){if(visibleRaf)return;visibleRaf=requestAnimationFrame(()=>{visibleRaf=0;queueVisible()})}
// Tile view: queue the idle frames near the visible area, nearest to its centre first; frames queued earlier for the view that are now far away are dropped (not cancelled once started).
function queueVisible(){
 if(flowMode||loader.hold||!loader.frames.length)return;
 for(const [a,q] of loader.queue)if(q.kind==='view')loader.queue.delete(a);
 framesInView(loader.boxes,{panX,panY,scale},availableWidth(),vp.clientHeight,LAZY.margin).forEach((i,rank)=>{const a=loader.frames[i];if(!a||a.dataset.load!=='idle')return;const old=loader.queue.get(a);if(!old||rank<old.pri)loader.queue.set(a,{pri:old?Math.min(old.pri,rank):rank,kind:old?old.kind:'view'})});
 loaderPump();
}
let loadedTimer=0;function frameLoaded(){clearTimeout(loadedTimer);loadedTimer=setTimeout(()=>{if(typeof refreshMissingLabels==='function')refreshMissingLabels()},120)}
useBoard(await buildBoard(project,path=>canvasApi('/project/'+path)),project);
function exportStub(){const node=document.createElement('div');node.hidden=true;return new Proxy(node,{get(target,prop){if(prop==='hidden')return true;if(prop==='open')return false;if(prop==='value')return'';if(prop==='disabled')return true;if(prop==='style')return target.style;if(prop==='classList')return target.classList;if(prop==='dataset')return target.dataset;if(prop==='textContent')return target.textContent;const value=target[prop];if(typeof value==='function')return value.bind(target);if(value!==undefined)return value;if(prop==='then')return undefined;return()=>exportStub()},set(target,prop,value){if(prop==='onclick'||prop==='onsubmit'||prop==='onchange')return true;try{target[prop]=value}catch(e){}return true}})}
async function readProjectFile(path,url){if(UIC){const html=UIC.pages&&UIC.pages[path];if(typeof html==='string')return html;throw new Error(path)}const res=await fetch(url||canvasApi('/project/'+path),{cache:'no-store'});if(!res.ok)throw new Error(String(res.status));return res.text()}
const $=id=>{const el=document.getElementById(id);if(el)return el;return UIC?exportStub():el},board=$('board'),vp=$('viewport');let panX=0,panY=0;let scale=.65,commentMode=false,commentSubMode='point',lastCommentSubMode='point',selected=null,regionDraft=null,marquee=null,locateRegionTimer=0,comments=[],liveCommentCount=0,historyRev=null,historyIsLive=false,savedCamera=null;const revision=project.revision;let toastTimer;function toast(msg){$('toast').textContent=msg;$('toast').style.display='block';clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').style.display='none',3200)}function dimensions(){const L=tileLayout(tileProject(project),tileTitleHeights),notes=[];let w=L.w,h=L.h;board.querySelectorAll(':scope>.board-note').forEach(n=>{if(!n.offsetWidth)return;const b={x:n.offsetLeft,y:n.offsetTop,w:n.offsetWidth,h:n.offsetHeight};notes.push(b);w=Math.max(w,b.x+b.w+TILE.pad);h=Math.max(h,b.y+b.h+TILE.pad)});board.style.width=w+'px';board.style.setProperty('--board-h',h+'px');return{...L,w,h,notes}}
function availableWidth(){return vp.clientWidth-(document.body.classList.contains('panel-open')&&innerWidth>1000?340:0)}
function apply(){board.style.transform=`translate(${panX}px,${panY}px) scale(${scale})`;$('zoom-value').textContent=Math.round(scale*100)+'%';updateMinimapViewport();scheduleVisible()}
// Start-up camera (also after switching versions): see initialCamera. "Fit window" in the zoom menu still fits the whole board at any scale.
function initView(){const d=dimensions(),c=initialCamera(d.w,d.h,availableWidth(),vp.clientHeight);scale=c.scale;panX=c.panX;panY=c.panY;apply()}
function fit(){const d=dimensions(),w=availableWidth(),h=vp.clientHeight;scale=Math.max(.1,Math.min(1,(w-56)/d.w,(h-56)/d.h));panX=(w-d.w*scale)/2;panY=(h-d.h*scale)/2;apply()}
function zoomAt(next,x,y){next=Math.max(.1,Math.min(3,next));const wx=(x-panX)/scale,wy=(y-panY)/scale;panX=x-wx*next;panY=y-wy*next;scale=next;apply()}
function centerZoom(next){zoomAt(next,availableWidth()/2,vp.clientHeight/2)}
const exportDialog=$('export-dialog');
let exportTicket=0,exportRows=[],exportIndex=0;
function renderExportRows(){
 const box=$('export-versions');box.replaceChildren();
 exportRows.forEach((row,i)=>{
  const b=document.createElement('button');b.type='button';b.className='pp-opt';b.setAttribute('role','option');b.setAttribute('aria-selected',String(i===exportIndex));
  const text=document.createElement('span');text.className='pp-opt-text';
  const rev=document.createElement('span');rev.className='ex-rev';rev.textContent=row.rev||'';text.append(rev);
  if(row.kind==='live'){const tag=document.createElement('span');tag.className='ex-tag';tag.textContent=tr('h.export_latest');text.append(tag)}
  const meta=document.createElement('span');meta.className='ex-meta';
  const bits=[];if(row.name)bits.push(row.name);if(row.created_at)bits.push(fmtTime(row.created_at));
  meta.textContent=bits.join(' · ');if(bits.length)text.append(meta);
  const radio=document.createElement('span');radio.className='ex-radio';radio.setAttribute('aria-hidden','true');
  const mark=document.createElement('span');mark.className='pp-opt-mark';mark.setAttribute('aria-hidden','true');
  const frames=document.createElement('span');frames.className='ex-frames';frames.textContent=row.frames!=null?tr('h.export_frames',{n:row.frames}):'';
  b.append(radio,text,frames,mark);b.onclick=()=>{exportIndex=i;renderExportRows()};box.append(b);
 });
}
function closeExportDialog(){exportTicket++;if(exportDialog.open)exportDialog.close()}
async function openExportDialog(){
 if($('export-ui').disabled)return;
 endWheelRound();
 const ticket=++exportTicket;
 exportRows=[];exportIndex=0;
 $('export-versions').textContent=tr('c.loading');
 $('export-error').hidden=true;$('export-error').textContent='';
 $('export-confirm').disabled=true;
 if(!exportDialog.open)exportDialog.showModal();
 try{
  const res=await fetch(canvasApi('/api/snapshots'),{cache:'no-store'});
  if(!res.ok)throw new Error(tr('c.err.histList'));
  const data=await res.json();
  if(ticket!==exportTicket||!exportDialog.open)return;
  const rows=exportVersionRows(data,(liveProject&&liveProject.name)||'');
  if(!rows)throw new Error(tr('c.exportVersionsFailed'));
  exportRows=rows;exportIndex=0;renderExportRows();
  $('export-confirm').disabled=false;
 }catch(e){
  if(ticket!==exportTicket||!exportDialog.open)return;
  exportRows=[];$('export-versions').replaceChildren();
  $('export-error').hidden=false;$('export-error').textContent=e.message||tr('c.exportVersionsFailed');
  $('export-confirm').disabled=true;
 }
}
async function confirmExport(){
 const row=exportRows[exportIndex];if(!row||$('export-confirm').disabled)return;
 const button=$('export-ui');
 $('export-confirm').disabled=true;button.disabled=true;const exportLabel=button.querySelector('span');if(exportLabel)exportLabel.textContent=tr('c.exporting');else button.textContent=tr('c.exporting');
 try{
  const res=await fetch(canvasApi(exportRequestPath(row)));
  if(!res.ok){let msg='';try{msg=(await res.json()).error}catch{}throw new Error(msg||tr('c.exportFailed'))}
  const disposition=res.headers.get('Content-Disposition')||'';
  const filename=disposition.match(/filename="([^"\r\n]+)"/)?.[1]||'ui-handoff.zip';
  download(await res.blob(),filename);toast(tr('c.exported',{n:res.headers.get('X-UI-Frame-Count')||project.frames.length}));
  closeExportDialog();
 }catch(e){toast(e.message);if(exportDialog.open)$('export-confirm').disabled=false}
 finally{button.disabled=false;const exportLabel=button.querySelector('span');if(exportLabel)exportLabel.textContent=tr('h.export_short');else button.textContent=tr('h.export_short')}
}
$('export-ui').onclick=()=>{const menu=$('canvas-more-menu'),more=$('canvas-more');if(menu)menu.hidden=true;if(more)more.setAttribute('aria-expanded','false');openExportDialog()};
$('export-confirm').onclick=confirmExport;
$('export-cancel').onclick=closeExportDialog;
$('export-close').onclick=closeExportDialog;
exportDialog.addEventListener('cancel',()=>{exportTicket++});
exportDialog.addEventListener('click',e=>{if(e.target!==exportDialog)return;const r=exportDialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeExportDialog()});
let listPort=4042,remoteWriteEnabled=false;const refInfo={canvasId:'',rev:''};const loadListPort=()=>fetch(canvasApi('/healthz'),{cache:'no-store'}).then(r=>r.json()).then(h=>{if(h&&h.list_port)listPort=h.list_port;if(h&&typeof h.display_id==='string'&&h.display_id)refInfo.canvasId=h.display_id;else if(h&&typeof h.id==='string')refInfo.canvasId=h.id;remoteWriteEnabled=!!(h&&h.remote_write_enabled)}).catch(()=>{});loadListPort();
function drawerLabel(c){if(c&&c.display_id)return c.display_id;const id=String((c&&c.id)||'');return /^[1-9]\d*$/.test(id)&&id.length!==6?'#'+id:id}
function currentListId(){const m=String(location.pathname||'').match(/^\/c\/([^/?#]+)/);if(m)return decodeURIComponent(m[1]);return String((project&&project.id)||'')}
function drawerOpen(){const drawer=document.getElementById('canvas-drawer');return !!(drawer&&!drawer.hidden)}
function closeCanvasDrawer(){const drawer=document.getElementById('canvas-drawer'),back=document.getElementById('canvas-drawer-backdrop'),toggle=document.getElementById('canvas-drawer-toggle');if(drawer)drawer.hidden=true;if(back)back.hidden=true;if(toggle)toggle.setAttribute('aria-expanded','false')}
function renderDrawerRows(items,currentId){const box=document.getElementById('drawer-canvases');if(!box)return;box.textContent='';items.forEach(c=>{const row=document.createElement('a');row.className='drawer-row';row.href=c.path||('/c/'+encodeURIComponent(c.id)+'/');if(String(c.id)===String(currentId)){row.classList.add('active');row.setAttribute('aria-current','page')}const id=document.createElement('span');id.className='drawer-id';id.textContent=drawerLabel(c);const name=document.createElement('span');name.className='drawer-name';name.textContent=c.name||c.id||'';row.append(id,name);if(c.locked){const lock=document.createElementNS('http://www.w3.org/2000/svg','svg');lock.setAttribute('class','drawer-lock');lock.setAttribute('viewBox','0 0 24 24');lock.setAttribute('fill','none');lock.setAttribute('stroke','currentColor');lock.setAttribute('stroke-width','1.75');lock.setAttribute('aria-label',tr('h.drawer_locked'));const rect=document.createElementNS('http://www.w3.org/2000/svg','rect');rect.setAttribute('width','18');rect.setAttribute('height','11');rect.setAttribute('x','3');rect.setAttribute('y','11');rect.setAttribute('rx','2');const path=document.createElementNS('http://www.w3.org/2000/svg','path');path.setAttribute('d','M7 11V7a5 5 0 0 1 10 0v4');lock.append(rect,path);row.append(lock)}row.addEventListener('click',e=>{if(String(c.id)===String(currentId)){e.preventDefault();closeCanvasDrawer()}});box.append(row)})}
function showDrawerFallback(note,all,currentId){if(all)all.hidden=true;if(note){note.hidden=false;note.textContent=tr('h.drawer_unavailable')}renderDrawerRows([{id:currentId||((project&&project.id)||''),display_id:refInfo.canvasId||'',name:(project&&project.name)||'',path:canvasHomePath(location.pathname),locked:false}],currentId)}
async function loadDrawerCanvases(){const note=document.getElementById('canvas-drawer-note'),all=document.getElementById('canvas-drawer-all'),currentId=currentListId();if(!canvasBasePath(location.pathname)){showDrawerFallback(note,all,currentId);return}try{const res=await fetch('/api/canvases',{cache:'no-store'});if(!res.ok)throw new Error(String(res.status));const data=await res.json();const items=Array.isArray(data.canvases)?data.canvases:[];if(note){note.hidden=true;note.textContent=''}if(all)all.hidden=false;if(!items.length){if(note){note.hidden=false;note.textContent=tr('h.drawer_empty')}renderDrawerRows([],currentId);return}renderDrawerRows(items,currentId)}catch(e){showDrawerFallback(note,all,currentId)}}
function openCanvasDrawer(){const drawer=document.getElementById('canvas-drawer'),back=document.getElementById('canvas-drawer-backdrop'),toggle=document.getElementById('canvas-drawer-toggle');if(!drawer)return;drawer.hidden=false;if(back)back.hidden=false;if(toggle)toggle.setAttribute('aria-expanded','true');loadDrawerCanvases()}
(function bindCanvasDrawer(){const toggle=document.getElementById('canvas-drawer-toggle'),close=document.getElementById('canvas-drawer-close'),back=document.getElementById('canvas-drawer-backdrop');if(!toggle)return;toggle.onclick=()=>{if(drawerOpen())closeCanvasDrawer();else openCanvasDrawer()};if(close)close.onclick=()=>closeCanvasDrawer();if(back)back.onclick=()=>closeCanvasDrawer();document.addEventListener('keydown',e=>{if(e.key==='Escape'&&drawerOpen()&&!document.querySelector('dialog[open]')){closeCanvasDrawer();toggle.focus()}})})();
$('shortcuts').onclick=()=>{const menu=$('canvas-more-menu'),more=$('canvas-more');if(menu)menu.hidden=true;if(more)more.setAttribute('aria-expanded','false');$('shortcuts-dialog').showModal()};$('close-shortcuts').onclick=()=>{$('shortcuts-dialog').close()};
$('zoom-out').onclick=()=>centerZoom(scale/1.2);$('zoom-in').onclick=()=>centerZoom(scale*1.2);
// Zoom dropdown: the same fit / centerZoom functions the old buttons used; the button label follows the scale (apply()).
const zoomBtn=$('zoom-trigger'),zoomMenu=$('zoom-menu');
function closeZoomMenu(){zoomMenu.hidden=true;zoomBtn.setAttribute('aria-expanded','false')}
function openZoomMenu(){closeHistoryMenu();const r=zoomBtn.getBoundingClientRect();zoomMenu.style.top=(r.bottom+4)+'px';zoomMenu.style.left=Math.max(8,Math.min(r.left,innerWidth-158))+'px';zoomMenu.hidden=false;zoomBtn.setAttribute('aria-expanded','true')}
zoomBtn.onclick=e=>{e.stopPropagation();if(zoomMenu.hidden)openZoomMenu();else closeZoomMenu()};
function markZoomMenu(){const pct=Math.round(scale*100);zoomMenu.querySelectorAll('[data-zoom]').forEach(b=>{const a=b.dataset.zoom;const on=a==='half'?pct===50:a==='actual'?pct===100:a==='plus'?pct===150:false;b.setAttribute('aria-current',on?'true':'false');b.textContent=(on?'✓ ':'')+(a==='fit'?tr('h.fit_canvas'):a==='half'?tr('h.zoom_50'):a==='actual'?'100%':tr('h.zoom_150'))})}
zoomMenu.addEventListener('click',e=>{const b=e.target.closest('[data-zoom]');if(!b)return;closeZoomMenu();const a=b.dataset.zoom;if(a==='fit')fit();else if(a==='actual')centerZoom(1);else if(a==='half')centerZoom(.5);else if(a==='plus')centerZoom(1.5);else if(a==='in')centerZoom(scale*1.2);else if(a==='out')centerZoom(scale/1.2)});
document.addEventListener('click',e=>{if(!zoomMenu.hidden&&!e.target.closest('#zoom-menu')&&!e.target.closest('#zoom-trigger'))closeZoomMenu()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!zoomMenu.hidden){closeZoomMenu();zoomBtn.focus()}});
function syncThemeButton(){const dark=document.body.classList.contains('dark');const btn=$('theme');if(!btn)return;btn.setAttribute('aria-label',dark?tr('h.light'):tr('h.dark'));btn.title=btn.getAttribute('aria-label');const moon=btn.querySelector('.theme-moon'),sun=btn.querySelector('.theme-sun');if(moon)moon.hidden=dark;if(sun)sun.hidden=!dark}function toggleTheme(){document.body.classList.toggle('dark');syncThemeButton()}$('theme').onclick=toggleTheme;syncThemeButton();function boxSelectActive(){return commentMode&&commentSubMode==='box'&&!flowMode}function syncCommentChrome(){const pointOn=commentMode&&commentSubMode==='point',boxOn=commentMode&&commentSubMode==='box';$('annotate').setAttribute('aria-pressed',String(commentMode));if($('annotate-point'))$('annotate-point').setAttribute('aria-pressed',String(pointOn));if($('annotate-box')){$('annotate-box').setAttribute('aria-pressed',String(boxOn));$('annotate-box').disabled=!!historyRev||flowMode}document.body.classList.toggle('comment-mode',commentMode);document.body.classList.toggle('box-select',boxOn)}function canvasIsArchived(){return !UIC&&!!(liveProject&&liveProject.archived===true)}
function setMode(on,sub){if(UIC)return;if(on&&historyRev){toast(tr('c.hist.noComment'));return}if(on&&canvasIsArchived()){toast(tr('c.archived.noComment'));return}if(on){let next=sub||lastCommentSubMode||'point';if(flowMode||next!=='box')next='point';commentSubMode=next;lastCommentSubMode=next}commentMode=!!on;if(!commentMode){hideMarquee();regionDraft=null}syncCommentChrome()}function enterCommentSubMode(sub){if(commentMode&&commentSubMode===sub){setMode(false);return}setMode(true,sub)}$('annotate').onclick=()=>{if(commentMode)setMode(false);else setMode(true,lastCommentSubMode)};if($('annotate-point'))$('annotate-point').onclick=()=>enterCommentSubMode('point');if($('annotate-box'))$('annotate-box').onclick=()=>{if(flowMode)return;enterCommentSubMode('box')};function openPanel(){document.body.classList.add('panel-open');$('comments').hidden=false;$('open-comments').setAttribute('aria-expanded','true');renderComments();if(typeof refitAfterPanel==='function')refitAfterPanel()}function closePanel(){document.body.classList.remove('panel-open');$('comments').hidden=true;$('open-comments').setAttribute('aria-expanded','false');if(typeof refitAfterPanel==='function')refitAfterPanel()}function togglePanel(){if(UIC)return;if($('comments').hidden)openPanel();else closePanel()}$('open-comments').onclick=togglePanel;$('close-comments').onclick=closePanel;function hideMarquee(){const el=$('region-marquee');if(el)el.hidden=true}function showBoardRect(id,rect,cls){let el=$(id);if(!el){el=document.createElement('div');el.id=id;board.append(el)}el.className=cls;el.hidden=false;el.style.left=rect.x+'px';el.style.top=rect.y+'px';el.style.width=rect.w+'px';el.style.height=rect.h+'px';return el}function clearSelection(){document.querySelectorAll('.comment-selected').forEach(e=>e.classList.remove('comment-selected'));selected=null;regionDraft=null;hideMarquee();const loc=$('region-locate');if(loc)loc.hidden=true;clearTimeout(locateRegionTimer)}function cancel(){$('editor').close();clearSelection();syncEditorChrome(false)}function syncEditorChrome(region){const title=$('editor').querySelector('h2');if(title)title.textContent=region?tr('c.regionEmpty'):tr('h.comment_on_this_element');const layers=document.querySelector('.layer-controls');if(layers)layers.hidden=!!region;if($('copy-element-address'))$('copy-element-address').hidden=!!region}$('cancel').onclick=cancel;$('cancel-bottom').onclick=cancel;$('editor').addEventListener('cancel',clearSelection);board.addEventListener('click',e=>{let el=e.target.closest('[data-comment]');const plan=commentClickPlan({history:!!historyRev||canvasIsArchived(),editorOpen:$('editor').open,flow:flowMode,commentMode,boxSelect:boxSelectActive(),hasTarget:!!el,onButton:!!e.target.closest('button')});if(plan==='close-editor'){$('editor').close();return}if(plan==='block'){e.preventDefault();if(flowMode)e.stopImmediatePropagation();return}if(plan==='hint'){toast(tr('c.demoHint'));return}if(plan!=='select')return;if(e.target.closest('svg'))el=e.target.closest('svg').parentElement.closest('[data-comment]')||el;e.preventDefault();e.stopPropagation();e.stopImmediatePropagation();selectLayer(el);syncEditorChrome(false);$('comment-text').value='';$('comment-form').dataset.clientId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);$('save-error').textContent='';$('editor').show();$('comment-text').focus()},true);async function fetchComments(rev){const res=await fetch(canvasApi('/api/comments?revision='+encodeURIComponent(rev)));if(!res.ok)throw new Error(tr('c.err.comments'));return (await res.json()).comments}async function loadComments(){try{const res=await fetch(canvasApi('/api/comments?revision='+encodeURIComponent(revision)));if(!res.ok)throw new Error(tr('c.err.comments'));comments=(await res.json()).comments;liveCommentCount=comments.length;renderComments()}catch(e){toast(e.message)}}function commentWhen(v){const d=new Date(v);if(isNaN(d.getTime()))return '';return d.getFullYear()+'/'+String(d.getMonth()+1).padStart(2,'0')+'/'+String(d.getDate()).padStart(2,'0')+' '+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')}
function renderComments(){if(!historyRev)liveCommentCount=comments.length;$('comment-count').textContent=comments.length;$('panel-comment-count').textContent=comments.length;const list=$('comment-list');list.replaceChildren();if(!comments.length){const box=document.createElement('div');box.className='empty-comments';const icon=document.createElement('span');icon.className='empty-icon';icon.setAttribute('aria-hidden','true');icon.innerHTML='<svg viewBox="0 0 16 16" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2.5 3.5h11v7.5H7l-3 2.5v-2.5H2.5z"/></svg>';box.append(icon);const title=document.createElement('b');title.textContent=historyRev?tr('c.empty.hist'):tr('c.empty.none');box.append(title);if(!historyRev){const help=document.createElement('p');help.textContent=tr('c.empty.help');box.append(help);if(!canvasIsArchived()){const add=document.createElement('button');add.type='button';add.className='primary';add.textContent=tr('c.empty.add');add.onclick=()=>{openPanel();setMode(true,'point')};box.append(add)}}list.append(box)}comments.forEach((c,i)=>{const item=document.createElement('div');item.className='comment-card';const context=document.createElement('div');context.className='context';const num=document.createElement('span');num.className='comment-num';paintCommentBadge(num,i+1);const label=document.createTextNode('');label._base=`${c.frame} · ${c.element}`;label.data=label._base+missingLabel(c);context.append(num,label);item.dataset.cid=c.id;item._label=label;const p=document.createElement('p');p.textContent=c.text;const replies=document.createElement('div');replies.className='comment-replies';if(c.replies&&c.replies.length){c.replies.forEach(r=>{const head=document.createElement('div');head.className='reply-head';const who=document.createElement('b');who.textContent=tr('c.reply');const when=document.createElement('span');when.textContent=r.created_at?commentWhen(r.created_at):'';head.append(who,when);const body=document.createElement('p');body.textContent=r.text||'';replies.append(head,body)})}else replies.hidden=true;const time=document.createElement('time');time.textContent=commentWhen(c.created_at);const locate=document.createElement('button');locate.className='locate';locate.textContent=tr('c.locate');locate.onclick=()=>{document.querySelectorAll('.comment-card.is-located').forEach(n=>n.classList.remove('is-located'));item.classList.add('is-located');locateComment(c)};item.append(context,p,replies,time);if(historyRev||canvasIsArchived()){const actions=document.createElement('div');actions.className='comment-actions';actions.append(commentCopyButton(c),locate);item.append(actions)}else addCommentManagement(item,c,p,locate);list.append(item)});refreshBulk();const pt=document.querySelector('#comments .panel-top h2');if(pt)pt.firstChild.textContent=historyRev?tr('c.histComments'):tr('h.design_comments');if(typeof paintCommentPins==='function')paintCommentPins()}// The frame a comment belongs to (its frame_id, or the "<frame id>--" prefix of the target), or null for targets outside frames.
function commentArticle(c){const id=c.frame_id||(String(c.target||'').includes('--')?String(c.target).split('--')[0]:'');return id?frameArticleById(id):null}
// '' when the target is on the board, or when its frame is not loaded yet (we cannot know yet); otherwise the "removed" label.
function missingLabel(c){if(c&&c.kind==='region')return '';if($(c.target))return '';const a=commentArticle(c);if(a&&a.dataset.load!=='loaded')return '';return historyRev?tr('c.missingInVersion'):tr('c.elementRemoved')}
function refreshMissingLabels(){const by=new Map(comments.map(c=>[c.id,c]));document.querySelectorAll('#comment-list .comment-card[data-cid]').forEach(item=>{const c=by.get(item.dataset.cid),label=item._label;if(c&&label)label.data=label._base+missingLabel(c)})}
async function locateComment(c){if(c&&c.kind==='region'){if(flowMode){toast(tr('c.flow.noLocate'));return}const r=c.region||{};if(![r.x,r.y,r.w,r.h].every(n=>typeof n==='number'&&Number.isFinite(n))){toast(tr('c.err.elementGone'));return}const v=vp.getBoundingClientRect(),br=board.getBoundingClientRect();const cx=br.left+(r.x+r.w/2)*scale,cy=br.top+(r.y+r.h/2)*scale;panX+=availableWidth()/2-(cx-v.left);panY+=vp.clientHeight/2-(cy-v.top);apply();showBoardRect('region-locate',r,'region-locate');clearTimeout(locateRegionTimer);locateRegionTimer=setTimeout(()=>{const el=$('region-locate');if(el)el.hidden=true},3000);return}let el=$(c.target);if(!el){const a=commentArticle(c);if(a&&a.dataset.load!=='loaded'){await ensureFrame(a,'urgent');el=$(c.target)}}
if(!el){toast(tr('c.err.elementGone'));return}let k=scale;if(flowMode){const art=el.closest('.frame');if(art&&art.dataset.frameId!==flow.cur)await flowGo(art.dataset.frameId);if(!el.getClientRects().length){toast(tr('c.flow.noLocate'));return}k=parseFloat(document.documentElement.style.getPropertyValue('--flow-scale'))||1}const scroll=el.closest('.screen-scroll')||el.closest('.phone');if(scroll){const r=el.getBoundingClientRect(),sr=scroll.getBoundingClientRect();scroll.scrollTop+=(r.top+r.height/2-sr.top-sr.height/2)/k}if(!flowMode){const r=el.getBoundingClientRect(),v=vp.getBoundingClientRect();panX+=availableWidth()/2-(r.left+r.width/2-v.left);panY+=vp.clientHeight/2-(r.top+r.height/2-v.top);apply()}el.classList.add('comment-selected');setTimeout(()=>el.classList.remove('comment-selected'),3000)}
// Comment management never changes the annotation mode or the camera.
document.addEventListener('click',e=>{if(!e.target.closest('#comment-more'))$('comment-more').open=false});
document.addEventListener('keydown',e=>{if(e.key==='Escape')$('comment-more').open=false});
async function updateComment(c,changes,deleting=false){
 if(historyRev)throw new Error(tr('c.err.histReadonly'));
 if(canvasIsArchived())throw new Error(tr('s.archivedReadonly'));
 const response=await fetch(canvasApi('/api/comments/'+encodeURIComponent(c.id)),{method:deleting?'DELETE':'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({project_id:project.id,revision,...changes})});
 const data=await response.json();if(!response.ok)throw new Error(data.error||tr('c.err.save'));
 if(deleting)comments=comments.filter(item=>item.id!==c.id);
 else comments=comments.map(item=>item.id===c.id?data.comment:item);
 renderComments();
}
function addCommentManagement(item,c,body,locate){
 const checkbox=document.createElement('input');checkbox.type='checkbox';checkbox.className='comment-check';checkbox.checked=bulkSelected.has(c.id);checkbox.setAttribute('aria-label',tr('c.pickComment',{text:c.text.slice(0,60)}));checkbox.onchange=()=>{if(checkbox.checked)bulkSelected.add(c.id);else bulkSelected.delete(c.id);closeBulkConfirmation();refreshBulk()};item.querySelector('.context').prepend(checkbox);
 const actions=document.createElement('div');actions.className='comment-actions';
 const edit=document.createElement('button');edit.textContent=tr('c.edit');edit.type='button';
 const remove=document.createElement('button');remove.textContent=tr('c.delete');remove.type='button';remove.className='delete-comment';
 const error=document.createElement('p');error.className='comment-error';error.setAttribute('role','alert');
 const editor=document.createElement('div');editor.hidden=true;editor.className='comment-inline-editor';
 const textarea=document.createElement('textarea');textarea.maxLength=4000;textarea.rows=4;textarea.setAttribute('aria-label',tr('c.editText'));textarea.placeholder=tr('h.enter_to_save_shift_enter_for');
 const save=document.createElement('button');save.textContent=tr('c.save');save.type='button';
 const cancel=document.createElement('button');cancel.textContent=tr('h.cancel');cancel.type='button';
 editor.append(textarea,save,cancel);
 let busy=false;
 async function commit(changes,deleting=false){if(busy)return;busy=true;error.textContent='';[edit,remove,save,cancel].forEach(el=>el.disabled=true);try{await updateComment(c,changes,deleting)}catch(e){error.textContent=tr('c.retry',{msg:e.message})}finally{busy=false;[edit,remove,save,cancel].forEach(el=>el.disabled=false)}}
 edit.onclick=()=>{textarea.value=c.text;editor.hidden=false;body.hidden=true;actions.hidden=true;error.textContent='';textarea.focus()};
 cancel.onclick=()=>{editor.hidden=true;body.hidden=false;actions.hidden=false;error.textContent=''};
 save.onclick=()=>{const text=textarea.value.trim();if(!text){error.textContent=tr('c.needText');return}void commit({text})};
 bindCommentInput(textarea,()=>{if(!busy)save.click()});
 remove.onclick=()=>commit({},true);
 actions.append(commentCopyButton(c),locate,edit,remove);item.append(actions,editor,error);
}
function selectedComments(){return comments.filter(c=>bulkSelected.has(c.id))}
function visibleComments(){return comments}
function refreshBulk(){
 if(historyRev||canvasIsArchived()){['copy-feedback','export','bulk-all','bulk-clear','bulk-delete'].forEach(id=>$(id).disabled=true);$('comments').querySelector('.bulk-tools').hidden=true;return}
 $('bulk-all').disabled=false;
 const visible=visibleComments();const valid=new Set(comments.map(c=>c.id));for(const id of bulkSelected)if(!valid.has(id))bulkSelected.delete(id);
 $('copy-feedback').disabled=!bulkSelected.size||copyingFeedback;$('export').disabled=!bulkSelected.size;$('bulk-count').textContent=tr('c.selected',{n:bulkSelected.size});$('comments').querySelector('.bulk-tools').hidden=!bulkSelected.size;
 $('bulk-all').checked=visible.length>0&&visible.every(c=>bulkSelected.has(c.id));
 $('bulk-all').indeterminate=visible.some(c=>bulkSelected.has(c.id))&&!$('bulk-all').checked;
 $('bulk-all').disabled=!visible.length;
 ['bulk-clear','bulk-delete'].forEach(id=>$(id).disabled=!bulkSelected.size);
}
$('bulk-all').onchange=()=>{visibleComments().forEach(c=>{if($('bulk-all').checked)bulkSelected.add(c.id);else bulkSelected.delete(c.id)});closeBulkConfirmation();renderComments()};
$('bulk-clear').onclick=()=>{bulkSelected.clear();closeBulkConfirmation();renderComments()};
let bulkBusy=false;
async function manageBulk(deleting){
 if(historyRev||bulkBusy||!bulkSelected.size)return;
 const ids=[...bulkSelected];bulkBusy=true;$('bulk-error').textContent='';$('bulk-dialog-error').textContent='';
 const controls=[...$('comments').querySelectorAll('button,input,select,textarea'),...$('bulk-confirm').querySelectorAll('button')];controls.forEach(el=>el.disabled=true);
 try{
  const res=await fetch(canvasApi('/api/comments/batch'),{method:deleting?'DELETE':'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({project_id:project.id,revision,ids})});
  const data=await res.json();if(!res.ok)throw new Error(data.error||tr('c.err.bulk'));
  const updates=new Map(data.comments.map(c=>[c.id,c]));
  comments=deleting?comments.filter(c=>!updates.has(c.id)):comments.map(c=>updates.get(c.id)||c);
  bulkSelected.clear();closeBulkConfirmation();renderComments();toast(tr('c.bulkDeleted',{n:ids.length}));
 }catch(e){($('bulk-confirm').open?$('bulk-dialog-error'):$('bulk-error')).textContent=tr('c.selectionKept',{msg:e.message})}
 finally{bulkBusy=false;controls.forEach(el=>el.disabled=false);refreshBulk()}
}
function closeBulkConfirmation(){if($('bulk-confirm').open)$('bulk-confirm').close()}
$('bulk-confirm').addEventListener('cancel',e=>{if(bulkBusy)e.preventDefault()});
$('bulk-delete').onclick=()=>{$('bulk-confirm-label').textContent=tr('c.bulkConfirm',{n:bulkSelected.size});$('bulk-dialog-error').textContent='';$('bulk-confirm').showModal()};
$('bulk-cancel-delete').onclick=()=>{closeBulkConfirmation()};
$('bulk-confirm-delete').onclick=()=>manageBulk(true);
// The editor exposes the whole rendered frame tree, including SVG children.
function selectLayer(el){
 clearSelection();selected=el;el.classList.add('comment-selected');
 const frameOfEl=el.closest('.frame');$('selection-label').textContent=(frameOfEl?frameOfEl.dataset.frame:tr('c.canvas'))+' / '+el.dataset.comment;
 const phone=el.closest('.phone'),picker=$('layer-picker');picker.replaceChildren();
 const addOption=(node,depth)=>{const option=document.createElement('option');option.value=node.id;option.textContent='\u3000'.repeat(depth)+node.dataset.comment;picker.append(option)};
 if(phone){
  [phone,...phone.querySelectorAll('[data-comment]')].forEach(node=>{
   if(!node.getClientRects().length)return;
   let depth=0;for(let p=node;p!==phone;p=p.parentElement)depth++;
   addOption(node,depth);
  });
 }else{
  // Outside every phone: a "Canvas" top layer (a label, not a target) over the group title bars, the frame titles and the notes with their elements.
  const top=document.createElement('option');top.disabled=true;top.value='';top.textContent=tr('c.canvas');picker.append(top);
  board.querySelectorAll(':scope>.group-bar,:scope>.frame>.frame-title [data-comment],:scope>.board-note,:scope>.board-note [data-comment]').forEach(node=>{
   if(!node.getClientRects().length)return;
   const box=node.closest('.board-note,.frame-title,.group-bar');let depth=1;if(box.classList.contains('board-note'))for(let p=node;p!==box;p=p.parentElement)depth++;
   addOption(node,depth);
  });
 }
 picker.value=el.id;
 $('layer-parent').disabled=!el.parentElement.closest('[data-comment]');
}
$('layer-picker').onchange=e=>{const el=$(e.target.value);if(el)selectLayer(el)};
$('layer-parent').onclick=()=>{const parent=selected?.parentElement.closest('[data-comment]');if(parent)selectLayer(parent)};
function boardPoint(clientX,clientY){const r=board.getBoundingClientRect();return{x:(clientX-r.left)/scale,y:(clientY-r.top)/scale}}
function normRegion(a,b){const x=Math.min(a.x,b.x),y=Math.min(a.y,b.y);return{x:x,y:y,w:Math.abs(a.x-b.x),h:Math.abs(a.y-b.y)}}
function clientBox(rect){return{left:rect.left,top:rect.top,right:rect.right,bottom:rect.bottom}}
function boxesIntersect(a,b){return a.left<b.right&&a.right>b.left&&a.top<b.bottom&&a.bottom>b.top}
function visibleCommentRect(el){const r=el.getBoundingClientRect();if(!(r.width||r.height)||!el.getClientRects().length)return null;const phone=el.closest('.phone');if(!phone)return clientBox(r);const p=phone.getBoundingClientRect();const left=Math.max(r.left,p.left),top=Math.max(r.top,p.top),right=Math.min(r.right,p.right),bottom=Math.min(r.bottom,p.bottom);if(right<=left||bottom<=top)return null;return{left,top,right,bottom}}
function boardBoxOf(el){const br=board.getBoundingClientRect(),r=el.getBoundingClientRect();return{x:(r.left-br.left)/scale,y:(r.top-br.top)/scale,w:r.width/scale,h:r.height/scale}}
function regionHits(rect){
 const br=board.getBoundingClientRect(),box={left:br.left+rect.x*scale,top:br.top+rect.y*scale,right:br.left+(rect.x+rect.w)*scale,bottom:br.top+(rect.y+rect.h)*scale};
 const hits=[];
 board.querySelectorAll('[data-comment]').forEach(el=>{
  if(!el.id||el.id.endsWith('--screen'))return;
  const vis=visibleCommentRect(el);if(!vis||!boxesIntersect(vis,box))return;
  hits.push({el,vis});
 });
 const leaves=hits.filter(item=>!hits.some(other=>other.el!==item.el&&item.el.contains(other.el)));
 leaves.sort((a,b)=>a.vis.top-b.vis.top||a.vis.left-b.vis.left||a.el.id.localeCompare(b.el.id));
 return leaves.slice(0,50).map(item=>{
  const frame=item.el.closest('.frame');
  return{target:item.el.id,frame_id:frame?frame.dataset.frameId:'',frame:frame?frame.dataset.frame:tr('c.canvas'),element:item.el.dataset.comment||item.el.id};
 });
}
function regionFrame(rect){
 const frames=[...board.querySelectorAll(':scope>.frame')].map(el=>({el,box:boardBoxOf(el)}));
 const inside=frames.filter(f=>rect.x>=f.box.x-0.5&&rect.y>=f.box.y-0.5&&rect.x+rect.w<=f.box.x+f.box.w+0.5&&rect.y+rect.h<=f.box.y+f.box.h+0.5);
 if(inside.length===1)return{frame_id:inside[0].el.dataset.frameId,frame:inside[0].el.dataset.frame};
 return{frame_id:'',frame:tr('c.canvasArea')};
}
function openRegionEditor(rect){
 clearSelection();
 regionDraft={region:rect,targets:regionHits(rect),...regionFrame(rect)};
 regionDraft.element=regionDraft.targets.length?tr('c.regionN',{n:regionDraft.targets.length}):tr('c.regionEmpty');
 selected={id:'~board~region'};
 showBoardRect('region-marquee',rect,'region-marquee');
 $('selection-label').textContent=regionDraft.frame+' / '+regionDraft.element;
 syncEditorChrome(true);
 $('comment-text').value='';$('comment-form').dataset.clientId=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);$('save-error').textContent='';
 $('editor').show();$('comment-text').focus();
}
function finishMarquee(){
 if(!marquee)return;
 const rect=normRegion({x:marquee.x0,y:marquee.y0},{x:marquee.x1,y:marquee.y1});
 const id=marquee.id;marquee=null;
 if(vp.hasPointerCapture(id))vp.releasePointerCapture(id);
 if(rect.w<8&&rect.h<8){hideMarquee();return}
 openRegionEditor(rect);
}
// Both comment inputs use Enter to save and Shift+Enter for a native newline.
function bindCommentInput(input,save){
 let composing=false;
 input.addEventListener('compositionstart',()=>{composing=true});
 input.addEventListener('compositionend',()=>{composing=false});
 input.addEventListener('keydown',e=>{
  if(e.key!=='Enter'||e.isComposing||composing||e.keyCode===229)return;
  if(e.shiftKey)return;
  e.preventDefault();if(!e.repeat)save();
 });
}
bindCommentInput($('comment-text'),()=>{if(!$('save').disabled)$('comment-form').requestSubmit($('save'))});
$('comment-form').onsubmit=async e=>{e.preventDefault();if(historyRev||canvasIsArchived()||$('save').disabled)return;const text=$('comment-text').value.trim();if((!selected&&!regionDraft)||!text){$('save-error').textContent=tr('c.needFeedback');return}let payload;if(regionDraft){payload={client_id:$('comment-form').dataset.clientId,excerpt:regionDraft.element,project_id:project.id,revision,kind:'region',target:'~board~region',frame_id:regionDraft.frame_id,frame:regionDraft.frame,element:regionDraft.element,region:regionDraft.region,targets:regionDraft.targets,text}}else{const el=selected,frame=el.closest('.frame');const rect=el.getBoundingClientRect(),pr=(el.closest('.phone')||(frame?frame:board)).getBoundingClientRect();payload={client_id:$('comment-form').dataset.clientId,excerpt:el.textContent.trim().slice(0,500),project_id:project.id,revision,target:el.id,frame_id:frame?frame.dataset.frameId:'',frame:frame?frame.dataset.frame:tr('c.canvas'),element:el.dataset.comment,text,...(flowMode?{}:{position:{x:(rect.left-pr.left)/pr.width,y:(rect.top-pr.top)/pr.height}})}};$('save').disabled=true;$('save-error').textContent='';try{const res=await fetch(canvasApi('/api/comments'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await res.json();if(!res.ok)throw new Error(data.error||tr('c.err.save'));comments.push(data.comment);cancel();renderComments();toast(tr('c.saved'))}catch(err){$('save-error').textContent=tr('c.textKept',{msg:err.message})}finally{$('save').disabled=false}};function feedback(rows){return commentFeedbackText({name:project.name,id:project.id,rev:historyRev||revision,url:commentCanvasUrl(location.origin,location.pathname,historyRev)},rows,tr)}
function commentCopyButton(c){
 const b=document.createElement('button');b.type='button';b.className='copy-comment';b.textContent=tr('c.copyComment');b.title=tr('c.copyComment');
 b.onclick=e=>{e.preventDefault();e.stopPropagation();copyFeedbackRows([c])};return b;
}
async function copyFeedbackRows(rows){
 if(!rows||!rows.length||copyingFeedback)return;
 const text=feedback(rows);copyingFeedback=true;refreshBulk();let copied=false;
 try{
  copied=await copyText(text);
  if(copied)toast(tr('c.copied',{n:rows.length}));
  else{download(new Blob([text],{type:'text/plain;charset=utf-8'}),'ui-feedback.txt');toast(tr('c.downloaded',{n:rows.length}))}
 }catch(e){toast(tr('c.copyFailed'))}finally{copyingFeedback=false;refreshBulk()}
}
$('copy-feedback').onclick=()=>{$('comment-more').open=false;copyFeedbackRows(selectedComments())};
function download(blob,name){const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}
$('export').onclick=()=>{
 $('comment-more').open=false;const rows=selectedComments();if(!rows.length)return;
 download(new Blob([JSON.stringify({project_id:project.id,revision,comments:rows},null,2)],{type:'application/json'}),'ui-comments.json');
 toast(tr('c.exportedComments',{n:rows.length}))
};
window.addEventListener('resize',()=>{if(syncTileHeights(project))dimensions();rebuildMinimap();apply()});  // the camera is kept; newly uncovered frames load


// Minimap chrome: one camera (panX/panY/scale). Thumbnail only when the frame set changes (resize, history switch).
const mm=$('minimap'),mmWorld=$('minimap-world'),mmView=$('minimap-viewport');
const MM_PAD=8,MM_MIN=20;let mmMap={scale:1,ox:0,oy:0,bw:1,bh:1};
function frameBoxes(){const L=dimensions();return{boxes:L.boxes,sections:L.sections,notes:L.notes,w:L.w,h:L.h}}
function rebuildMinimap(){if(!mm)return;const {boxes,sections,notes,w,h}=frameBoxes();const iw=mm.clientWidth-MM_PAD*2,ih=mm.clientHeight-MM_PAD*2;const s=Math.min(iw/Math.max(w,1),ih/Math.max(h,1));const ox=MM_PAD+(iw-w*s)/2,oy=MM_PAD+(ih-h*s)/2;mmMap={scale:s,ox,oy,bw:w,bh:h};mmWorld.replaceChildren();sections.forEach(b=>{if(!b.bar)return;const el=document.createElement('div');el.className='mm-bar';el.style.left=(ox+b.bar.x*s)+'px';el.style.top=(oy+b.bar.y*s)+'px';el.style.width=Math.max(2,b.bar.w*s)+'px';el.style.height=Math.max(2,b.bar.h*s)+'px';mmWorld.append(el)});boxes.forEach(b=>{const el=document.createElement('div');el.className='mm-frame';el.style.left=(ox+b.x*s)+'px';el.style.top=(oy+b.y*s)+'px';el.style.width=Math.max(2,b.w*s)+'px';el.style.height=Math.max(2,b.h*s)+'px';mmWorld.append(el)});notes.forEach(b=>{const el=document.createElement('div');el.className='mm-note';el.style.left=(ox+b.x*s)+'px';el.style.top=(oy+b.y*s)+'px';el.style.width=Math.max(2,b.w*s)+'px';el.style.height=Math.max(2,b.h*s)+'px';mmWorld.append(el)});updateMinimapViewport()}
function updateMinimapViewport(){if(!mm||!mmMap.scale)return;const s=mmMap.scale;const br=board.getBoundingClientRect(),vr=vp.getBoundingClientRect();const aw=availableWidth(),ah=vp.clientHeight;let left=mmMap.ox+((vr.left-br.left)/scale)*s;let top=mmMap.oy+((vr.top-br.top)/scale)*s;let width=(aw/scale)*s;let height=(ah/scale)*s;const cx=left+width/2,cy=top+height/2;if(width<MM_MIN){left=cx-MM_MIN/2;width=MM_MIN}if(height<MM_MIN){top=cy-MM_MIN/2;height=MM_MIN}const maxW=mm.clientWidth,maxH=mm.clientHeight;if(left<2){width-=2-left;left=2}if(top<2){height-=2-top;top=2}if(left+width>maxW-2)width=Math.max(MM_MIN,maxW-2-left);if(top+height>maxH-2)height=Math.max(MM_MIN,maxH-2-top);mmView.style.left=left+'px';mmView.style.top=top+'px';mmView.style.width=width+'px';mmView.style.height=height+'px'}
function mmToPan(mx,my){const bx=(mx-mmMap.ox)/mmMap.scale,by=(my-mmMap.oy)/mmMap.scale;panX=availableWidth()/2-bx*scale;panY=vp.clientHeight/2-by*scale;apply()}
let mmDrag=null;
mmView.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();e.stopPropagation();mmDrag={id:e.pointerId,x:e.clientX,y:e.clientY,px:panX,py:panY};mmView.setPointerCapture(e.pointerId);mmView.classList.add('mm-dragging')});
mmView.addEventListener('pointermove',e=>{if(!mmDrag||mmDrag.id!==e.pointerId)return;const dx=e.clientX-mmDrag.x,dy=e.clientY-mmDrag.y;panX=mmDrag.px-dx/mmMap.scale*scale;panY=mmDrag.py-dy/mmMap.scale*scale;apply()});
function endMmDrag(e){if(!mmDrag||(e&&mmDrag.id!==e.pointerId))return;mmDrag=null;mmView.classList.remove('mm-dragging')}
mmView.addEventListener('pointerup',endMmDrag);mmView.addEventListener('pointercancel',endMmDrag);
mm.addEventListener('pointerdown',e=>{if(e.target===mmView||mmView.contains(e.target))return;if(e.button!==0)return;e.preventDefault();const r=mm.getBoundingClientRect();mmToPan(e.clientX-r.left,e.clientY-r.top)});

// Camera gestures stay outside the app preview and preserve annotation clicks.
let spaceHeld=false,drag=null,scrollDrag=null,suppressClickUntil=0;
function editingTarget(el){return !!el?.closest?.('input,textarea,select,[contenteditable="true"],dialog[open]')}
// Shift+C selects every current-revision comment and reuses the copy action.
document.addEventListener('keydown',e=>{
 if(e.code!=='KeyC'||!e.shiftKey||e.metaKey||e.ctrlKey||e.altKey||e.repeat||e.isComposing||e.keyCode===229||e.defaultPrevented)return;
 if(historyRev||canvasIsArchived()||$('comments').hidden||editingTarget(e.target)||document.querySelector('dialog[open]')||copyingFeedback)return;
 e.preventDefault();
 if(!comments.length){toast(tr('c.nothingToCopy'));return}
 bulkSelected.clear();comments.forEach(c=>bulkSelected.add(c.id));
 closeBulkConfirmation();renderComments();$('copy-feedback').click();
});
// C toggles annotation; D toggles the comments panel outside editing/dialogs.
document.addEventListener('keydown',e=>{
 if(UIC||!['KeyC','KeyD','KeyV'].includes(e.code)||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey||e.repeat||e.isComposing||e.keyCode===229||e.defaultPrevented)return;
 if(editingTarget(e.target)||document.querySelector('dialog[open]'))return;
 e.preventDefault();if(e.code==='KeyD')togglePanel();else if(canvasIsArchived())return;else if(e.code==='KeyV'){if(!flowMode)enterCommentSubMode('box')}else enterCommentSubMode('point');
});
function stopDrag(){if(drag&&vp.hasPointerCapture(drag.id))vp.releasePointerCapture(drag.id);if(scrollDrag&&vp.hasPointerCapture(scrollDrag.id))vp.releasePointerCapture(scrollDrag.id);if(marquee&&vp.hasPointerCapture(marquee.id))vp.releasePointerCapture(marquee.id);drag=null;scrollDrag=null;if(marquee){marquee=null;if(!regionDraft)hideMarquee()}document.body.classList.remove('canvas-dragging')}
 document.addEventListener('keydown',e=>{
  if(e.key==='Escape'&&$('editor').open&&!document.querySelector('dialog[open]:not(#editor)')){e.preventDefault();cancel();return}
  if(flowMode||e.code!=='Space'||e.isComposing||e.keyCode===229||document.querySelector('dialog[open]:not(#editor)'))return;
  if(editingTarget(e.target))return;
  e.preventDefault();spaceHeld=true;document.body.classList.add('canvas-hand');
 });
document.addEventListener('keyup',e=>{if(e.code==='Space'){spaceHeld=false;document.body.classList.remove('canvas-hand')}});
window.addEventListener('blur',()=>{spaceHeld=false;document.body.classList.remove('canvas-hand');stopDrag()});
// Route browser zoom gestures to the canvas, including over chrome and dialogs.
// Always cancel the browser page zoom so the toolbar stays at 1x. Flow view has no canvas zoom, but the page still must not scale.
document.addEventListener('wheel',e=>{
 if(!e.ctrlKey&&!e.metaKey)return;
 e.preventDefault();e.stopPropagation();
 if(flowMode)return;
 const k=e.deltaMode===1?16:e.deltaMode===2?vp.clientHeight:1;
 const next=scale*Math.exp(-Math.max(-300,Math.min(300,e.deltaY*k))*.006);
 if(e.target.closest&&e.target.closest('#viewport')){const r=vp.getBoundingClientRect();zoomAt(next,e.clientX-r.left,e.clientY-r.top)}else centerZoom(next);
},{passive:false,capture:true});
let gestureScale0=1;
function blockBrowserGesture(e){e.preventDefault()}
document.addEventListener('gesturestart',e=>{blockBrowserGesture(e);gestureScale0=scale},{passive:false});
document.addEventListener('gesturechange',e=>{
 blockBrowserGesture(e);
 if(flowMode||!(e.scale>0))return;
 const next=gestureScale0*e.scale;
 if(e.target&&e.target.closest&&e.target.closest('#viewport')){const r=vp.getBoundingClientRect();zoomAt(next,(e.clientX||r.left+r.width/2)-r.left,(e.clientY||r.top+r.height/2)-r.top)}
 else centerZoom(next);
},{passive:false});
document.addEventListener('gestureend',blockBrowserGesture,{passive:false});
document.addEventListener('keydown',e=>{
 if(!(e.ctrlKey||e.metaKey)||e.altKey||e.isComposing||e.keyCode===229)return;
 const plus=['+','='].includes(e.key)||e.code==='NumpadAdd';
 const minus=['-','_'].includes(e.key)||e.code==='NumpadSubtract';
 const reset=e.key==='0';if(!plus&&!minus&&!reset)return;
 e.preventDefault();e.stopPropagation();
 if(flowMode)return;
 centerZoom(reset?1:plus?scale*1.2:scale/1.2);
},true);
function wheelScroller(node,dy,dx){
 let el=node instanceof Element?node:null;
 if(!el||!el.closest('.phone'))return null;
 while(el&&!el.classList.contains('phone')){
  const s=getComputedStyle(el);
  const canY=(s.overflowY==='auto'||s.overflowY==='scroll')&&el.scrollHeight-el.clientHeight>1;
  const canX=(s.overflowX==='auto'||s.overflowX==='scroll')&&el.scrollWidth-el.clientWidth>1;
  if(dy&&canY)return el;
  if(dx&&canX)return el;
  el=el.parentElement;
 }
 return null;
}
// Wheel rounds: the first event of a round (quiet for >180ms before it) picks frame-scroll or canvas-pan; see <scroll-lock>.
const wheelRouter=createWheelRouter({gap:180,isFrame:el=>el.classList.contains('phone'),styleOf:el=>getComputedStyle(el)});
let lockedFrame=null,wheelEndTimer=0;
function setLockedFrame(f){if(lockedFrame===f)return;if(lockedFrame)lockedFrame.classList.remove('scroll-locked');lockedFrame=f;if(f)f.classList.add('scroll-locked')}
function endWheelRound(){clearTimeout(wheelEndTimer);wheelRouter.reset();setLockedFrame(null)}
vp.addEventListener('wheel',e=>{
 if(flowMode||e.altKey||e.ctrlKey||e.metaKey)return;
 const k=e.deltaMode===1?16:e.deltaMode===2?vp.clientHeight:1;
 const shift=e.shiftKey&&!e.deltaX;
 const dy=shift?0:e.deltaY*k,dx=(shift?e.deltaY:e.deltaX)*k;
 e.preventDefault();
 // Space + wheel over a screen forces the canvas for the whole round (decided at round start, like everything else).
 const r=wheelRouter.route({t:e.timeStamp||performance.now(),target:e.target instanceof Element?e.target:null,dx,dy,ctrl:false,space:spaceHeld});
 if(r.action==='scroll'){if(r.scroller){r.scroller.scrollTop+=dy;r.scroller.scrollLeft+=dx}}
 else if(r.action==='pan'){panX-=dx;panY-=dy;apply()}
 if(r.action!=='noop'){setLockedFrame(r.action==='scroll'?r.frame:null);clearTimeout(wheelEndTimer);wheelEndTimer=setTimeout(endWheelRound,180)}
},{passive:false});
window.addEventListener('blur',endWheelRound);
vp.addEventListener('pointerdown',e=>{
 if(flowMode||e.target.closest('#minimap')||e.pointerType==='touch'||!(e.button===0||e.button===1))return;
 e.preventDefault();suppressClickUntil=0;
 if(boxSelectActive()&&e.button===0&&!spaceHeld&&!$('editor').open&&!historyRev&&!canvasIsArchived()){
  const p=boardPoint(e.clientX,e.clientY);marquee={id:e.pointerId,x0:p.x,y0:p.y,x1:p.x,y1:p.y};showBoardRect('region-marquee',{x:p.x,y:p.y,w:0,h:0},'region-marquee');
  return;
 }
 // A scrollable demo screen scrolls on drag too; only other areas pan the canvas.
 const scroller=e.button===0&&!spaceHeld?wheelScroller(e.target,1,1):null;
 if(scroller)scrollDrag={id:e.pointerId,x:e.clientX,y:e.clientY,top:scroller.scrollTop,left:scroller.scrollLeft,el:scroller,moved:false};
 else drag={id:e.pointerId,x:e.clientX,y:e.clientY,px:panX,py:panY,moved:false};
 // Capture only after movement, so a stationary click keeps its original target.
},true);
window.addEventListener('pointermove',e=>{
 if(marquee&&marquee.id===e.pointerId){
  const p=boardPoint(e.clientX,e.clientY);marquee.x1=p.x;marquee.y1=p.y;
  const rect=normRegion({x:marquee.x0,y:marquee.y0},p);
  if(rect.w>3||rect.h>3){if(!vp.hasPointerCapture(e.pointerId))vp.setPointerCapture(e.pointerId);document.body.classList.add('canvas-dragging')}
  showBoardRect('region-marquee',rect,'region-marquee');
  return;
 }
 if(scrollDrag&&scrollDrag.id===e.pointerId){
  const sdx=e.clientX-scrollDrag.x,sdy=e.clientY-scrollDrag.y;
  if(!scrollDrag.moved){if(Math.hypot(sdx,sdy)<=3)return;scrollDrag.moved=true;vp.setPointerCapture(e.pointerId);document.body.classList.add('canvas-dragging')}
  scrollDrag.el.scrollTop=scrollDrag.top-sdy;scrollDrag.el.scrollLeft=scrollDrag.left-sdx;
  return;
 }
 if(!drag||drag.id!==e.pointerId)return;
 const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
 if(!drag.moved){if(Math.hypot(dx,dy)<=3)return;drag.moved=true;vp.setPointerCapture(e.pointerId);document.body.classList.add('canvas-dragging')}
 panX=drag.px+dx;panY=drag.py+dy;apply();
});
window.addEventListener('pointerup',e=>{
 if(marquee&&marquee.id===e.pointerId){finishMarquee();document.body.classList.remove('canvas-dragging');return}
 if(scrollDrag&&scrollDrag.id===e.pointerId){
  if(scrollDrag.moved)suppressClickUntil=performance.now()+400;
  stopDrag();
  return;
 }
 if(!drag||drag.id!==e.pointerId)return;
 if(drag.moved||spaceHeld||e.button===1)suppressClickUntil=performance.now()+400;
 stopDrag();
});
vp.addEventListener('dragstart',e=>e.preventDefault());
vp.addEventListener('pointercancel',()=>{if(marquee){marquee=null;hideMarquee()}stopDrag()});vp.addEventListener('lostpointercapture',stopDrag);
vp.addEventListener('click',e=>{if(spaceHeld||performance.now()<suppressClickUntil){e.preventDefault();e.stopImmediatePropagation()}},true);
vp.addEventListener('auxclick',e=>{if(e.button===1)e.preventDefault()});

const toolbar=document.querySelector('.toolbar'),banner=document.getElementById('history-banner');function syncToolbarHeight(){document.documentElement.style.setProperty('--toolbar-height',(toolbar.getBoundingClientRect().height+(banner&&!banner.hidden?banner.getBoundingClientRect().height:0))+'px')}syncToolbarHeight();new ResizeObserver(syncToolbarHeight).observe(toolbar);if(banner)new ResizeObserver(syncToolbarHeight).observe(banner);
// History: read-only viewing of snapshots/<rev>/ through GET /api/snapshots*. Nothing here writes; write controls are disabled while historyRev is set.
const histBtn=$('history'),histMenu=$('history-menu');
// Design notes: the read-only DESIGN.md of the canvas (or of the snapshot being viewed). GET /api/design or /api/snapshots/<rev>/design; {markdown:null} (no DESIGN.md) hides the button.
const dnBtn=$('design-notes'),dnDialog=$('design-dialog');
async function fetchDesign(rev){
 if(UIC)return typeof UIC.design==='string'?UIC.design:null;
 const res=await fetch(canvasApi(rev?'/api/snapshots/'+encodeURIComponent(rev)+'/design':'/api/design'),{cache:'no-store'});
 if(!res.ok){let msg='';try{msg=(await res.json()).error}catch{}throw new Error(msg||tr('c.err.design'))}
 const data=await res.json();return typeof data.markdown==='string'?data.markdown:null;
}
async function syncDesignButton(){
 dnBtn.hidden=false;
 const moreNotes=$('more-design-notes');if(moreNotes)moreNotes.hidden=false;
 syncToolbarHeight();
}
dnBtn.onclick=async()=>{
 if(UIC){
  endWheelRound();
  const md=await fetchDesign(null);
  if(md===null){toast(tr('c.designNone'));return}
  $('dn-sub').textContent=tr('c.designSubExport',{rev:project.revision||''});
  const body=$('dn-body');
  if(!String(md).trim())body.textContent=tr('c.designEmpty');
  else body.innerHTML=renderDesignMd(md);
  body.scrollTop=0;dnDialog.showModal();return;
 }
 const rev=historyIsLive?null:historyRev;
 try{
  const md=await fetchDesign(rev);if(md===null){toast(tr('c.designNone'));return}
  endWheelRound();
  $('dn-sub').textContent=historyRev?tr('c.designSubHist',{rev:historyRev}):tr('c.designSubLive');
  const body=$('dn-body');if(md.trim())body.innerHTML=renderDesignMd(md);else{body.textContent=tr('c.designEmpty')}
  body.scrollTop=0;dnDialog.showModal();
 }catch(e){toast(e.message)}
};
$('dn-close').onclick=()=>dnDialog.close();
dnDialog.addEventListener('click',e=>{if(e.target!==dnDialog)return;const r=dnDialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dnDialog.close()});
dnDialog.addEventListener('close',()=>{$('dn-body').replaceChildren()});
function closeHistoryMenu(){histMenu.hidden=true;histBtn.setAttribute('aria-expanded','false')}
function fmtTime(iso){if(!iso)return tr('c.timeUnknown');const d=new Date(iso);return isNaN(d)?tr('c.timeUnknown'):d.toLocaleString(tr.lang==='zh'?'zh-CN':'en-US',{hour12:false})}
function setBrand(){const h=document.querySelector('.brand h1'),p=document.querySelector('.brand p');if(h&&!h.hidden)h.textContent=project.name;if(p)p.textContent=project.id+' / '+(historyRev?tr('c.revHist',{rev:historyRev}):project.revision);document.title=project.name+' · '+(historyRev?tr('c.histTitle',{rev:historyRev}):tr('h.ui_exploration_canvas'))}
function applyHistoryChrome(){
 const archived=canvasIsArchived(),on=!!historyRev;document.body.classList.toggle('history-mode',on);document.body.classList.toggle('archived-mode',archived);if(banner)banner.hidden=!(on||archived);
 const hb=banner&&banner.querySelector('.hb-text'),copy=$('history-copy'),back=$('history-back');
 if(archived&&on){if(hb)hb.textContent=tr('c.archivedHistBanner',{rev:historyRev});if(back){back.hidden=false;back.textContent=tr('c.backToArchived')}if(copy)copy.hidden=false}
 else if(archived){if(hb)hb.textContent=tr('c.archivedBanner');if($('history-banner-meta'))$('history-banner-meta').textContent='';if(copy)copy.hidden=true;if(back)back.hidden=true}
 else if(on){if(hb&&!hb.querySelector('#history-banner-rev'))hb.innerHTML='<span data-i18n="h.viewing_history_version">'+tr('h.viewing_history_version')+'</span><strong id="history-banner-rev"></strong><span data-i18n="h.read_only">'+tr('h.read_only')+'</span>';if($('history-banner-rev'))$('history-banner-rev').textContent=historyRev;if(back){back.hidden=false;back.textContent=tr('h.back_to_current_version')}if(copy)copy.hidden=false}
 $('annotate').disabled=on||archived;$('annotate').title=on?tr('c.annHist'):(archived?tr('c.archived.noComment'):tr('h.toggle_add_comment_mode_shortcut_c'));
 if($('annotate-point')){$('annotate-point').disabled=on||archived;$('annotate-point').title=on?tr('c.annHist'):tr('h.point_select')}
 if($('annotate-box')){$('annotate-box').disabled=on||archived||flowMode;$('annotate-box').title=on?tr('c.annHist'):tr('h.box_select')}
 $('export-ui').title=tr('h.export_all_pages_of_the_current');
 const pencil=$('brand-rename'),title=$('brand-title');if(pencil){pencil.disabled=true;pencil.hidden=true}if(title){title.classList.toggle('brand-locked',on||archived);if(archived){title.removeAttribute('title');title.removeAttribute('data-i18n-title')}}
 const revLabel=$('history-rev');if(revLabel)revLabel.textContent=historyRev||((liveProject&&liveProject.revision)||revision||'');syncDesignButton();syncToolbarHeight();syncCommentChrome();if(typeof syncCanvasChrome==='function')syncCanvasChrome();
}
// Display name. 100 matches NAME_MAX in canvas.py. History keeps the snapshot name and does not edit it.
const DISPLAY_NAME_MAX=100;let renamingBrand=false;
function startBrandRename(){
 if(renamingBrand||historyRev||canvasIsArchived())return;
 const dlg=$('rename-dialog'),input=$('rename-input'),err=$('rename-error');
 if(!dlg||!input)return;
 renamingBrand=true;
 if(err)err.textContent='';
 input.value=project.name||'';
 if(!dlg.open)dlg.showModal();
 input.focus();input.select();
}
async function saveBrandRename(){
 const dlg=$('rename-dialog'),input=$('rename-input'),err=$('rename-error');
 if(!dlg||!input)return;
 const name=String(input.value||'').trim();
 if(!name){if(err)err.textContent=tr('l.renameEmpty');input.classList.add('error');return}
 if(name.length>DISPLAY_NAME_MAX){if(err)err.textContent=tr('s.nameLen');input.classList.add('error');return}
 input.disabled=true;
 try{
  const res=await fetch(canvasApi('/api/rename'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});
  const data=await res.json().catch(()=>({}));
  if(!res.ok)throw new Error(data.error||tr('c.err.save'));
  const saved=typeof data.name==='string'?data.name:name;
  project.name=saved;if(liveProject)liveProject.name=saved;
  renamingBrand=false;dlg.close();setBrand();
 }catch(e){if(err)err.textContent=e.message;input.focus()}
 finally{input.disabled=false}
}
function closeBrandRename(){const dlg=$('rename-dialog');renamingBrand=false;if(dlg&&dlg.open)dlg.close()}
if(!UIC){
 $('brand-title').addEventListener('click',startBrandRename);
 if($('brand-rename')){$('brand-rename').addEventListener('mousedown',e=>{if(renamingBrand)e.preventDefault()});$('brand-rename').addEventListener('click',e=>{e.preventDefault();startBrandRename()})}
 if($('rename-save'))$('rename-save').onclick=()=>saveBrandRename();
 if($('rename-cancel'))$('rename-cancel').onclick=()=>closeBrandRename();
 if($('rename-close'))$('rename-close').onclick=()=>closeBrandRename();
 if($('rename-input')){$('rename-input').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();saveBrandRename()}});$('rename-input').addEventListener('input',()=>{const err=$('rename-error');if(err)err.textContent='';$('rename-input').classList.remove('error')})}
 if($('rename-dialog'))$('rename-dialog').addEventListener('close',()=>{renamingBrand=false});
}
async function refreshLiveName(){
 if(UIC||renamingBrand||document.hidden)return;
 try{
  const res=await fetch(canvasApi('/api/project'),{cache:'no-store'});if(!res.ok)return;
  const data=await res.json();
  if(!data||typeof data.name!=='string'||!liveProject||data.name===liveProject.name)return;
  liveProject.name=data.name;
  if(!historyRev){if(project!==liveProject)project.name=data.name;setBrand()}
 }catch(e){}
}
setInterval(refreshLiveName,2000);
addEventListener('focus',refreshLiveName);
document.addEventListener('visibilitychange',refreshLiveName);
// First row of the History menu: the editable live canvas. Snapshot rows stay below it, including one whose directory name matches the live revision.
const HIST_LINK_ICON='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>';
const HIST_CHECK_ICON='<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>';
let histLinkTicket=0,histLinkRev='',histLinkBtn=null,histLinkLive=false,histHandoffUrl='';
function historyCopyIsLive(rev){
 if(canvasIsArchived())return false;
 const liveRev=(liveProject&&typeof liveProject.revision==='string'&&liveProject.revision)||revision||'';
 return historyRevOk(rev)&&rev===liveRev;
}
function historyHandoffText(url){
 if(histLinkLive){
  const agent=String(location.origin||'').replace(/\/+$/,'')+'/agent.md';
  let text=tr('c.handoffLive',{agent:agent,url:url});
  if(remoteWriteEnabled)text+=' '+tr('c.handoffUic',{url:url});
  return text;
 }
 return tr('c.handoffSnap',{url:url});
}
function histHandoffSay(text){const status=$('hist-handoff-status');status.hidden=!text;status.textContent=text||''}
function closeHistoryHandoffDialog(){const dlg=$('hist-handoff-dialog');if(dlg&&dlg.open)dlg.close()}
async function openHistoryHandoff(url){
 histHandoffUrl=String(url||'');
 $('hist-handoff-url').textContent=histHandoffUrl;
 try{
  const health=await fetch(canvasApi('/healthz'),{cache:'no-store'}).then(r=>r.json());
  remoteWriteEnabled=!!(health&&health.remote_write_enabled);
 }catch(e){}
 $('hist-handoff-text').value=historyHandoffText(histHandoffUrl);
 histHandoffSay('');
 const dlg=$('hist-handoff-dialog');if(!dlg.open)dlg.showModal();
 $('hist-handoff-text').focus();
}
async function copyHistoryHandoff(text, toastText){
 const ok=await copyText(text);
 if(!ok){toast(tr('c.copyFailed'));histHandoffSay(tr('c.copyFailed'));return}
 toast(toastText);
 histHandoffSay('');
 const copyBtn=toastText===tr('l.agentCopied')?$('hist-handoff-copy-instruction'):$('hist-handoff-copy-link');
 if(copyBtn){const restore=copyBtn.textContent;copyBtn.textContent=tr('c.copied1');clearTimeout(copyBtn._copiedTimer);copyBtn._copiedTimer=setTimeout(()=>{copyBtn.textContent=restore},1500)}
 const src=histLinkBtn;
 if(src){src.classList.add('copied');src.innerHTML=HIST_CHECK_ICON;clearTimeout(src._copyTimer);src._copyTimer=setTimeout(()=>{src.classList.remove('copied');src.innerHTML=HIST_LINK_ICON},1500)}
}
function historyLinkLabels(){return {current:tr('c.ppThisPage'),'local-only':tr('c.ppLocal'),lan:tr('c.ppLan'),tailscale:tr('c.ppTailscale'),explicit:tr('c.ppBound')}}
function renderHistoryLinks(model, focusFirst, ready){
 const box=$('hist-link-list');box.replaceChildren();
 const labels=historyLinkLabels();
 (model.choices||[]).forEach(choice=>{
  const view=historyChoiceLabel(choice, labels);
  const row=document.createElement('div');row.className='hl-row';
  const b=document.createElement('button');b.type='button';b.className='pp-opt hl-opt';b.setAttribute('role','option');b.dataset.url=choice.url;
  const text=document.createElement('span');text.className='pp-opt-text';
  const kind=document.createElement('span');kind.className='hl-kind';kind.textContent=view.kind;
  const url=document.createElement('span');url.className='hl-url';url.textContent=view.url;
  text.append(kind,url);b.append(text);
  b.onclick=e=>{
   e.preventDefault();e.stopPropagation();
   closeHistoryLinkDialog();
   openHistoryHandoff(choice.url);
  };
  const copy=document.createElement('button');copy.type='button';copy.className='hl-copy';copy.dataset.url=choice.url;
  copy.innerHTML=HIST_LINK_ICON+'<span>'+tr('h.copyLink')+'</span>';
  copy.onclick=async e=>{
   e.preventDefault();e.stopPropagation();
   const ok=await copyText(choice.url);
   toast(ok?tr('c.histLinkCopied',{rev:histLinkRev}):tr('c.copyFailed'));
  };
  row.append(b,copy);box.append(row);
 });
 const status=$('hist-link-status');
 if(!(model.choices||[]).length){status.hidden=false;status.textContent=tr('c.histLinkEmpty')}
 else if(model.discoveryFailed){status.hidden=false;status.textContent=tr('c.ppDiscoveryFailed')}
 else{status.hidden=true;status.textContent=''}
 box.dataset.ready=ready?'1':'0';
 if(focusFirst){const first=box.querySelector('button');if(first)first.focus()}
}
function closeHistoryLinkDialog(){const dlg=$('hist-link-dialog');if(dlg.open)dlg.close()}
function openHistoryLinkDialog(rev, btn){
 if(!historyRevOk(rev))return;
 const ticket=++histLinkTicket;histLinkRev=rev;histLinkBtn=btn||null;histLinkLive=historyCopyIsLive(rev);
 const shareRev=histLinkLive?'':rev;
 const share={rev:shareRev,flow:histLinkLive?false:flowMode,frame:(!histLinkLive&&flowMode)?flow.cur:'',path:canvasHomePath(location.pathname)},page={origin:location.origin,path:canvasHomePath(location.pathname)};
 $('hist-link-title').textContent=tr('c.histCopyLink',{rev:rev});
 $('hist-link-sub').textContent=tr('c.histLinkSub',{rev:rev});
 renderHistoryLinks(historyLinkChoices(page, null, share), true, false);
 const dlg=$('hist-link-dialog');if(!dlg.open)dlg.showModal();
 fetch(canvasApi('/api/preview-hosts'),{cache:'no-store'}).then(res=>{if(!res.ok)throw new Error('preview-hosts');return res.json()}).then(data=>{
  if(ticket!==histLinkTicket||!dlg.open)return;
  renderHistoryLinks(historyLinkChoices(page, data, share), false, true);
 }).catch(()=>{
  if(ticket!==histLinkTicket||!dlg.open)return;
  renderHistoryLinks(historyLinkChoices(page, {discovery:'failed',addresses:[]}, share), false, true);
 });
}
function historyCopyButton(rev,disabled){
 const btn=document.createElement('button');btn.type='button';btn.className='hm-copy';
 const label=tr('c.histCopyLink',{rev:rev||''});
 btn.title=label;btn.setAttribute('aria-label',label);btn.innerHTML=HIST_LINK_ICON+'<span>'+tr('h.copyLink')+'</span>';
 btn.disabled=!!disabled||!historyRevOk(rev);
 btn.onclick=e=>{e.stopPropagation();if(btn.disabled)return;openHistoryLinkDialog(rev, btn)};
 return btn;
}
function historyMenuRow(btn,rev,disabled){
 const row=document.createElement('div');row.className='hm-row';
 row.append(btn,historyCopyButton(rev,disabled));
 return row;
}
function historyLiveItem(liveRev){
 const targetRev=(typeof liveRev==='string'&&liveRev)?liveRev:(revision||'');
 const outdated=!historyRev&&!!targetRev&&targetRev!==revision;
 const b=document.createElement('button');b.type='button';b.id='history-live';b.className='hm-live';b.setAttribute('role','menuitem');
 if(!historyRev&&!outdated)b.setAttribute('aria-current','true');
 const check=document.createElement('span');check.className='hm-check';check.textContent=(!historyRev&&!outdated)?'✓':'';b.append(check);
 const label=document.createElement('span');label.className='hm-rev';label.textContent=tr('h.hist_current');b.append(label);
 if(outdated){const tag=document.createElement('span');tag.className='hm-tag hm-tag-new';tag.textContent=tr('c.histNewer');b.append(tag)}
 const meta=document.createElement('span');meta.className='hm-meta';meta.textContent=tr('h.hist_editable',{rev:targetRev});b.append(meta);
 b.onclick=()=>{
  closeHistoryMenu();
  if(historyRev)backToCurrent();
  else if(outdated){syncHistoryQuery();location.reload()}
  else if(historyQueryRev(location.search))syncHistoryQuery();
 };
 return b;
}
let snapCache=null,snapFetch=null,histOpenSeq=0;
function fetchSnapshots(force){
 if(!force&&snapFetch)return snapFetch;
 const p=fetch(canvasApi('/api/snapshots'),{cache:'no-store'}).then(async r=>{
  if(!r.ok)throw new Error(tr('c.err.histList'));
  const d=await r.json();snapCache=d;refInfo.rev=latestSnapshotRev(d.snapshots);return d;
 }).finally(()=>{if(snapFetch===p)snapFetch=null});
 snapFetch=p;return p;
}
function renderHistoryMenu(data){
 const list=(data&&data.snapshots)||[],curRev=(data&&data.current_revision)||'';
 const hasCurSnap=!!curRev&&list.some(it=>it&&it.rev===curRev);
 histMenu.replaceChildren(historyMenuRow(historyLiveItem(curRev),curRev,false));
 if(!list.length&&!(curRev&&!hasCurSnap)){const p=document.createElement('p');p.className='hm-empty';p.textContent=tr('c.histEmpty');histMenu.append(p)}
 if(curRev&&!hasCurSnap){
  const b=document.createElement('button');b.type='button';b.className='hm-item';b.setAttribute('role','menuitem');if(curRev===historyRev)b.setAttribute('aria-current','true');
  const check=document.createElement('span');check.className='hm-check';check.textContent=curRev===historyRev?'✓':'';b.append(check);
  const rev=document.createElement('span');rev.className='hm-rev';rev.textContent=curRev;b.append(rev);
  const meta=document.createElement('span');meta.className='hm-meta';
  meta.textContent=(curRev===revision&&liveProject)?tr('h.hist_readonly_frames',{n:liveProject.frames.length}):tr('c.histLiveRowMetaOther');
  b.append(meta);
  b.onclick=()=>{closeHistoryMenu();openHistory(curRev)};
  histMenu.append(historyMenuRow(b,curRev,false));
 }
 list.forEach(it=>{
  const b=document.createElement('button');b.type='button';b.className='hm-item';b.setAttribute('role','menuitem');if(it.rev===historyRev)b.setAttribute('aria-current','true');
  const check=document.createElement('span');check.className='hm-check';check.textContent=it.rev===historyRev?'✓':'';b.append(check);
  const rev=document.createElement('span');rev.className='hm-rev';rev.textContent=it.rev;b.append(rev);
  if(it.current){const t=document.createElement('span');t.className='hm-tag';t.textContent=tr('c.sameRev');b.append(t)}
  const meta=document.createElement('span');meta.className='hm-meta';meta.textContent=it.valid?tr('h.hist_readonly_frames',{n:it.frames}):tr('c.snapBad');b.append(meta);
  b.disabled=!it.valid;b.onclick=()=>{closeHistoryMenu();openHistory(it.rev)};histMenu.append(historyMenuRow(b,it.rev,!it.valid))
 });
}
async function openHistoryMenu(){
 closeZoomMenu();
 const seq=++histOpenSeq;
 const r=histBtn.getBoundingClientRect();histMenu.style.top=(r.bottom+4)+'px';histMenu.style.left=Math.max(8,Math.min(r.left,innerWidth-Math.min(360,innerWidth-16)-8))+'px';
 histMenu.hidden=false;histBtn.setAttribute('aria-expanded','true');
 if(snapCache){
  const prev=JSON.stringify(snapCache);
  renderHistoryMenu(snapCache);
  fetchSnapshots(true).then(fresh=>{if(!histMenu.hidden&&seq===histOpenSeq&&JSON.stringify(fresh)!==prev)renderHistoryMenu(fresh)}).catch(()=>{});
  return;
 }
 histMenu.replaceChildren(Object.assign(document.createElement('p'),{className:'hm-empty',textContent:tr('c.loading')}));
 try{
  const data=await fetchSnapshots(false);
  if(!histMenu.hidden&&seq===histOpenSeq)renderHistoryMenu(data);
 }catch(e){if(!histMenu.hidden&&seq===histOpenSeq){const liveRev=(liveProject&&liveProject.revision)||revision||'';histMenu.replaceChildren(historyMenuRow(historyLiveItem(liveRev),liveRev,false));histMenu.append(Object.assign(document.createElement('p'),{className:'hm-empty',textContent:e.message}))}}
}
histBtn.onclick=e=>{e.stopPropagation();if(histMenu.hidden)openHistoryMenu();else closeHistoryMenu()};
document.addEventListener('click',e=>{if(histMenu.hidden||e.target.closest('#history-menu')||e.target.closest('#history')||e.target.closest('#hist-link-dialog')||e.target.closest('#hist-handoff-dialog')||$('hist-link-dialog').open||($('hist-handoff-dialog')&&$('hist-handoff-dialog').open))return;closeHistoryMenu()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!histMenu.hidden&&!$('hist-link-dialog').open&&!($('hist-handoff-dialog')&&$('hist-handoff-dialog').open)){closeHistoryMenu();histBtn.focus()}});
$('hist-link-close').onclick=()=>closeHistoryLinkDialog();
if($('hist-link-close-bottom'))$('hist-link-close-bottom').onclick=()=>closeHistoryLinkDialog();
$('hist-link-dialog').addEventListener('close',()=>{histLinkTicket++});
$('hist-link-dialog').addEventListener('click',e=>{
 const dlg=$('hist-link-dialog');if(e.target!==dlg)return;
 const r=dlg.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeHistoryLinkDialog();
});
$('hist-handoff-copy-link').onclick=()=>copyHistoryHandoff(histHandoffUrl,tr('c.histLinkCopied',{rev:histLinkRev}));
$('hist-handoff-copy-instruction').onclick=()=>copyHistoryHandoff($('hist-handoff-text').value,tr('l.agentCopied'));
$('hist-handoff-back').onclick=()=>{closeHistoryHandoffDialog();openHistoryLinkDialog(histLinkRev, histLinkBtn)};
if($('hist-handoff-close'))$('hist-handoff-close').onclick=()=>closeHistoryHandoffDialog();
if($('hist-handoff-x'))$('hist-handoff-x').onclick=()=>closeHistoryHandoffDialog();
$('hist-handoff-dialog').addEventListener('click',e=>{
 const dlg=$('hist-handoff-dialog');if(e.target!==dlg)return;
 const r=dlg.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeHistoryHandoffDialog();
});
async function openHistory(rev){
 const base=canvasApi('/api/snapshots/'+encodeURIComponent(rev));
 try{
  const sd=await fetchSnapshots(true).catch(()=>null);
  let useLive=false;
  if(sd){
   const list=sd.snapshots||[];
   const hasSnap=list.some(it=>it&&it.rev===rev);
   if(!hasSnap){
    if(sd.current_revision===rev)useLive=true;
    else throw new Error(tr('c.err.histRead',{rev}));
   }
  }
  let snap,snapComments,urlFor;
  if(useLive){
   const [pr,loaded]=await Promise.all([fetch(canvasApi('/api/project'),{cache:'no-store'}),fetchComments(rev).catch(()=>[])]);
   if(!pr.ok)throw new Error(tr('c.err.histRead',{rev}));
   snap=await pr.json();if(!Array.isArray(snap.frames)||!snap.frames.length)throw new Error(tr('c.err.snapFrames'));
   snapComments=loaded;
   urlFor=path=>canvasApi('/project/'+path);
  }else{
   const [pr,cr]=await Promise.all([fetch(base+'/project',{cache:'no-store'}),fetch(base+'/comments',{cache:'no-store'})]);
   if(!pr.ok)throw new Error(tr('c.err.histRead',{rev}));
   snap=await pr.json();if(!Array.isArray(snap.frames)||!snap.frames.length)throw new Error(tr('c.err.snapFrames'));
   snapComments=cr.ok?((await cr.json()).comments||[]):[];
   urlFor=path=>base+'/'+path.split('/').map(encodeURIComponent).join('/');
  }
  const built=await buildBoard(snap,urlFor);
  if($('editor').open)$('editor').close();clearSelection();setMode(false);closeBulkConfirmation();bulkSelected.clear();
  if(!historyRev)savedCamera={panX,panY,scale};
  useBoard(built,snap);project=snap;historyRev=rev;historyIsLive=useLive;comments=snapComments;syncHistoryQuery();if(flowMode)flowReset();
  if($('history-banner-rev'))$('history-banner-rev').textContent=rev;$('history-banner-meta').textContent=(snap.name?snap.name+' · ':'')+tr('c.histMeta',{frames:snap.frames.length,comments:snapComments.length});
  setBrand();applyHistoryChrome();renderComments();initView();rebuildMinimap();
  return 'snapshot';
 }catch(e){toast(e.message);syncHistoryQuery();return 'error'}
}
function syncHistoryQuery(){const next=historySearch(location.search,historyRev||'');if(location.search===next)return;try{history.replaceState(history.state,'',location.pathname+next+location.hash)}catch(e){}}
async function backToCurrent(){
 if(!historyRev)return;
 try{
  const res=await fetch(canvasApi('/api/project'),{cache:'no-store'});if(!res.ok)throw new Error(tr('c.err.current'));const fresh=await res.json();
  if(fresh.revision!==revision){historyRev=null;historyIsLive=false;syncHistoryQuery();location.reload();return}
  const built=await buildBoard(fresh,path=>canvasApi('/project/'+path));
  useBoard(built,fresh);liveProject=fresh;project=fresh;historyRev=null;historyIsLive=false;syncHistoryQuery();if(flowMode)flowReset();
  setBrand();applyHistoryChrome();await loadComments();rebuildMinimap();
  if(savedCamera){panX=savedCamera.panX;panY=savedCamera.panY;scale=savedCamera.scale;apply()}else initView();
  savedCamera=null;
 }catch(e){toast(e.message)}
}
$('history-back').onclick=backToCurrent;

// Flow view: the same frames as the tile view, one at a time in a 390 phone (CSS only, see body.flow-mode). data-goto jumps. Comment mode works here too: the comment click handler (registered earlier on the board, capture phase) stops the event before the jump handler below, so a click selects instead of jumping.
const flowBar=$('flow-bar'),demoToast=createDemoToast($('demo-toast')),flow={stack:[],cur:null};
function flowIds(){return project.frames.map(f=>f.id)}
function flowArticle(id){return [...host.children].find(a=>a.dataset.frameId===id)||null}
function updateFlowBar(){
 const ids=flowIds(),i=ids.indexOf(flow.cur),f=project.frames[i];
 if($('flow-back'))$('flow-back').disabled=flow.stack.length<2;
 if($('flow-title'))$('flow-title').textContent=f?tr('c.flowPage',{i:i+1,n:ids.length}):'';
 if($('flow-frame-id'))$('flow-frame-id').textContent=f?f.id:'';
 if($('flow-screen-title'))$('flow-screen-title').textContent=f?f.title:'';
 if($('flow-screen-sub'))$('flow-screen-sub').textContent=f?[f.group,f.state].filter(Boolean).join(' / '):'';
 const rv=$('flow-rev');if(!rv)return;rv.replaceChildren();
 if(historyRev){const b=document.createElement('span');b.className='fb-rev-hist';b.textContent=tr('c.flowHist',{rev:historyRev});rv.append(b);rv.append(document.createTextNode(tr('c.flowLive',{rev:liveProject.revision||''})))}
 else rv.textContent=tr('c.flowCurrent',{rev:project.revision||''});
}
// Flow layout: scale the phone so its height never exceeds the visible canvas height and its width never exceeds the left column
// (wide: phone left / panel right; narrow canvas < 760: phone on top at <= 70% of the visible height, panel below, canvas scrolls). Never scales above 1.
const FLOW_PANEL_W=300,FLOW_GAP=32,FLOW_NARROW=760,FLOW_NARROW_H=.7;
function flowLayout(){
 const root=document.documentElement;
 if(!flowMode){['--flow-scale','--flow-w','--flow-h'].forEach(k=>root.style.removeProperty(k));if(document.body.classList.contains('flow-narrow'))document.body.classList.remove('flow-narrow');return}
 const f=project.frames.find(x=>x.id===flow.cur);if(!f)return;
 const panelOpen=document.body.classList.contains('panel-open');
 const narrow=(vp.clientWidth-(panelOpen?340:0))<FLOW_NARROW;if(document.body.classList.contains('flow-narrow')!==narrow)document.body.classList.toggle('flow-narrow',narrow);
 const cs=getComputedStyle(vp),pad=k=>parseFloat(cs[k])||0;
 const cw=vp.clientWidth-pad('paddingLeft')-pad('paddingRight'),ch=vp.clientHeight-pad('paddingTop')-pad('paddingBottom');
 const availW=narrow?cw:cw-FLOW_PANEL_W-FLOW_GAP,availH=narrow?vp.clientHeight*FLOW_NARROW_H:ch;
 let s=Math.min(1,availW/f.width,availH/f.height);if(!(s>0.02))s=0.02;s=Math.floor(s*1000)/1000;
 root.style.setProperty('--flow-scale',String(s));root.style.setProperty('--flow-w',(f.width*s)+'px');root.style.setProperty('--flow-h',(f.height*s)+'px');
}
let flowLayoutRaf=0;function flowLayoutSoon(){if(!flowMode||flowLayoutRaf)return;flowLayoutRaf=requestAnimationFrame(()=>{flowLayoutRaf=0;flowLayout()})}
addEventListener('resize',flowLayout);addEventListener('orientationchange',flowLayout);
new ResizeObserver(flowLayoutSoon).observe(vp);new MutationObserver(flowLayoutSoon).observe(document.body,{attributes:true,attributeFilter:['class']});
// The Flow view lives in the URL hash (#view=flow&frame=<id>&rev=<rN>) so a refresh stays in the flow view, on the same page, on the same (history) version.
// The hash is only written while in the flow view; tile view never leaves a hash. The history pin for either view is ?rev= (see <history-link>): opening history writes it, "Back to latest" (banner or the History menu) removes it.
// Unknown view / frame / rev values fall back to the current version.
function parseViewHash(){
 try{const p=new URLSearchParams(location.hash.replace(/^#/,''));if(p.get('view')!=='flow')return null;return{frame:p.get('frame')||'',rev:p.get('rev')||''}}catch{return null}
}
function syncViewHash(){
 let want='';
 if(flowMode){const p=new URLSearchParams();p.set('view','flow');if(flow.cur)p.set('frame',flow.cur);if(historyRev)p.set('rev',historyRev);want='#'+p.toString()}
 if(!flowMode&&!/(^|[#&])view=/.test(location.hash))return;
 if(location.hash===want||(!want&&!location.hash))return;
 try{history.replaceState(history.state,'',location.pathname+location.search+want)}catch{}
}
function flowShow(id,push,fresh){const art=flowArticle(id);if(!art)return;const prev=fresh?null:flowArticle(flow.cur),keep=keepScrollCapture(prev&&prev.querySelector('.phone'));host.querySelectorAll('.flow-current').forEach(a=>a.classList.remove('flow-current'));art.classList.add('flow-current');if(push)flow.stack.push(id);flow.cur=id;vp.scrollTop=0;vp.scrollLeft=0;const ph=art.querySelector('.phone');if(ph)ph.scrollTop=0;updateFlowBar();flowLayout();keepScrollRestore(ph,keep);syncViewHash()}
// Flow view loads the screen it shows first: a jump keeps the old screen until the new one is loaded (so the scroll carry-over sees real content); the first screen
// (fresh) is shown at once with its placeholder. After a screen is shown, the frames its data-goto buttons lead to are fetched when the browser is idle.
let flowSeq=0;
async function flowOpen(id,push,fresh,before){
 const mine=++flowSeq,art=flowArticle(id);if(!art)return;
 if(fresh){flowShow(id,push,fresh);await ensureFrame(art,'urgent');if(mine===flowSeq&&flowMode&&flow.cur===id){flowLayout();flowPrefetch(art)}return}
 if(art.dataset.load!=='loaded')await ensureFrame(art,'urgent');
 if(mine!==flowSeq||!flowMode)return;
 if(before)before();flowShow(id,push,fresh);flowPrefetch(art);
}
const idle=window.requestIdleCallback?f=>requestIdleCallback(f,{timeout:1500}):f=>setTimeout(f,200);
function flowPrefetch(art){idle(()=>{if(!flowMode||art.dataset.load!=='loaded')return;const ids=flowIds();new Set([...art.querySelectorAll('[data-goto]')].map(el=>(el.getAttribute('data-goto')||'').trim()).filter(v=>ids.includes(v))).forEach(v=>ensureFrame(flowArticle(v),'background'))})}
function flowReset(want){flow.stack=[];flow.cur=null;const ids=flowIds();return flowOpen(flowBootFrame(ids,project.flow_start,want),true,true)}
function flowGo(id){return id!==flow.cur?flowOpen(id,true):Promise.resolve()}
function flowBack(){if(flow.stack.length<2)return;return flowOpen(flow.stack[flow.stack.length-2],false,false,()=>flow.stack.pop())}
// Once, when leaving Flow: centre the frame Flow was showing (flow.cur, the same id as the hash). Zoom stays.
// Called only from setView. Flow jumps do not touch panX/panY, and nothing here repeats after the user pans in Tile.
function focusTileOnFlowFrame(){
 const id=flow.cur;if(typeof id!=='string'||!id)return;
 const i=project.frames.findIndex(f=>f.id===id);
 const cam=focusFrameCamera(i<0?null:loader.boxes[i],scale,availableWidth(),vp.clientHeight);
 if(!cam)return;
 panX=cam.panX;panY=cam.panY;
}
function setView(mode,start){
 const on=mode==='flow';if(on===flowMode)return;
 if($('editor').open)$('editor').close();clearSelection();setMode(false);if(on)endWheelRound();
 flowMode=on;document.body.classList.toggle('flow-mode',on);if(flowBar)flowBar.hidden=!on;syncCommentChrome();
 $('view-tile').setAttribute('aria-pressed',String(!on));$('view-flow').setAttribute('aria-pressed',String(on));
 ['zoom-out','zoom-in','zoom-trigger'].forEach(id=>{const el=$(id);if(el)el.disabled=on});if(on)closeZoomMenu();applyHistoryChrome();
 if(on)flowReset(start);else{flowSeq++;host.querySelectorAll('.flow-current').forEach(a=>a.classList.remove('flow-current'));vp.scrollTop=0;vp.scrollLeft=0;flowLayout();syncViewHash();if(syncTileHeights(project)){dimensions();rebuildMinimap()}focusTileOnFlowFrame();apply()}
 syncToolbarHeight();if(on)flowLayout();if(typeof syncCanvasChrome==='function')syncCanvasChrome();
}
$('view-tile').onclick=()=>setView('tile');$('view-flow').onclick=()=>setView('flow');
if($('flow-back'))$('flow-back').onclick=()=>flowBack();if($('flow-home'))$('flow-home').onclick=()=>flowReset();
board.addEventListener('click',e=>{
 if(!flowMode)return;const art=flowArticle(flow.cur),phone=art&&art.querySelector('.phone'),a=flowClickAction(e.target,phone,flowIds());
 if(!a)return;e.preventDefault();e.stopPropagation();if(a.kind==='goto')flowGo(a.id);else demoToast();
},true);
board.addEventListener('submit',e=>{if(flowMode)e.preventDefault()},true);

// Phone preview dialog lives in /tool/preview.js so the list page can reuse the same QR modal.
let phonePreview=null;
function phonePreviewApi(){
 if(!phonePreview)phonePreview=bindPhonePreviewDialog();
 return phonePreview;
}
function openPreview(frame){
 endWheelRound();
 const start=frame&&frame.id?String(frame.id):'';
 const title=frame?(String(frame.title||'').trim()||start):'';
 if(UIC){
  const url=exportMobileHref(location.href, start);
  if(location.protocol==='file:'){location.assign(url);return}
  const host=(()=>{try{return new URL(url).hostname}catch(e){return ''}})(),loop=loopbackHost(host);
  phonePreviewApi().openChoices([{url:url,host:host,access:loop?'local-only':'explicit',current:true,loopback:loop}], title?tr('c.ppSubFrame',{title:title}):tr('h.scan_with_a_phone_to_open'));
  return;
 }
 const rev=historyRev||'';
 phonePreviewApi().open({
  hostsUrl:canvasApi('/api/preview-hosts'),
  page:{origin:location.origin,base:canvasBasePath(location.pathname)},
  rev:rev,start:start,
  subtitle:title?(rev?tr('c.ppSubHistFrame',{rev:rev,title:title}):tr('c.ppSubFrame',{title:title})):(rev?tr('c.ppSubHist',{rev:rev}):tr('h.scan_with_a_phone_to_open'))
 });
}
$('phone-preview').onclick=()=>openPreview();

// Clipboard helpers live in preview.js (copyText / copyTextFallback): secure context uses navigator.clipboard,
// otherwise a textarea is focused and selected inside the open modal dialog, or document.body when none is open.
// Copy frame reference (text from <frame-ref>): the frame title bar button (tile view) and the button next to the frame id (Flow view). The snapshot rev is the version
// being viewed: the history rev, else the newest snapshot (GET /api/snapshots, fetched at start and refreshed on focus, when the history menu loads, when the pointer
// reaches a copy button and after each copy), so the copy itself never waits for the network. No snapshot yet: no rev line. The link has &rev only in a history version.
let refRevAt=0;
function refreshRefRev(force){if(UIC)return;if(!force&&Date.now()-refRevAt<5000)return;refRevAt=Date.now();fetchSnapshots(!!force).catch(()=>{})}
function frameRefFor(f){return frameRefText({origin:location.origin,canvasId:refInfo.canvasId,rev:historyRev||refInfo.rev,history:!!historyRev,frame:f,path:canvasHomePath(location.pathname)},tr)}
async function copyFrameRef(f){if(UIC||!f)return;const ok=await copyText(frameRefFor(f));toast(ok?tr('c.ref.copied'):tr('c.copyFailed'));refreshRefRev(true)}
// Copy element address (text from <element-address>) from the add-comment box. Revision is the one on screen: the history snapshot, else the revision this tab loaded.
function elementAddressFor(el){
 if(!el)return'';
 const frame=el.closest('.frame'),meta=frame&&frame._frame,title=meta&&meta.title!=null?meta.title:(frame?frame.dataset.frame||'':'');
 return elementAddressText({origin:location.origin,canvasId:refInfo.canvasId,rev:historyRev||revision,frameId:frame?frame.dataset.frameId||'':'',frameTitle:title,element:el.dataset.comment||'',target:el.id,path:canvasHomePath(location.pathname)},tr);
}
let addrCopyTimer=0;
$('copy-element-address').onclick=async e=>{
 e.preventDefault();if(!selected)return;
 const text=elementAddressFor(selected),ok=await copyText(text),btn=$('copy-element-address');
 toast(ok?tr('c.addr.copied'):tr('c.copyFailed'));
 btn.textContent=ok?tr('c.copied1'):tr('c.copyFailed');
 clearTimeout(addrCopyTimer);addrCopyTimer=setTimeout(()=>{btn.textContent=tr('h.copy_element_address')},1500);
};
board.addEventListener('click',e=>{
 const copy=e.target.closest('.frame-ref'),preview=!copy&&e.target.closest('.frame-preview'),b=copy||preview;
 if(!b||!board.contains(b))return;
 e.preventDefault();e.stopPropagation();
 const art=b.closest('.frame'),f=art&&art._frame;if(!f)return;
 if(copy)copyFrameRef(f);else openPreview(f);
});
board.addEventListener('pointerover',e=>{if(e.target.closest&&e.target.closest('.frame-ref'))refreshRefRev()});
if($('flow-copy-ref'))$('flow-copy-ref').onclick=()=>copyFrameRef(project.frames.find(f=>f.id===flow.cur));
let histCopyTimer=0;
$('history-copy').onclick=async()=>{
 if(!historyRev)return;
 const url=historyShareUrl({origin:location.origin,rev:historyRev,flow:flowMode,frame:flowMode?flow.cur:'',path:canvasHomePath(location.pathname)});
 const ok=await copyText(url),btn=$('history-copy');
 btn.textContent=ok?tr('c.copied1'):tr('c.copyFailed');
 clearTimeout(histCopyTimer);histCopyTimer=setTimeout(()=>{btn.textContent=tr('h.copy_history_link')},1500);
};
if($('flow-copy-ref'))$('flow-copy-ref').addEventListener('pointerenter',()=>refreshRefRev());
addEventListener('focus',()=>refreshRefRev(true));
refreshRefRev(true);

const bootView=parseViewHash();
const bootRev=UIC?null:historyBootRev(location.search,location.hash);
loader.hold=!!(bootView||bootRev);  // a Flow deep link or ?rev= must not fetch the live board before the pinned snapshot
initView();rebuildMinimap();syncDesignButton();applyHistoryChrome();
if(new URLSearchParams(location.search).get('load')==='all')uicLoadAllFrames();
if(UIC){loader.hold=false;if(bootView)setView('flow',bootView.frame);else scheduleVisible()}
else if(bootRev||bootView||historyQueryRejected(location.search)){
 await loadComments();
 let revState=null;
 if(bootRev)revState=await openHistory(bootRev);
 if(!historyRev&&revState!=='live'&&new URLSearchParams(location.search).has('rev')){
  const raw=new URLSearchParams(location.search).get('rev')||'';
  if(raw)toast(tr('c.err.histRead',{rev:raw}));
  syncHistoryQuery();
 }
 if(bootView){loader.hold=false;setView('flow',bootView.frame)}  // the deep-linked screen is the first one loaded
 else{loader.hold=false;scheduleVisible()}  // tile history (or a rejected rev): load the board now on screen
}else loadComments();
function minimapClearance(){
 const mm=$('minimap');
 if(!mm||getComputedStyle(mm).display==='none')return 0;
 return mm.offsetHeight+28;
}
function clearMinimapOverlap(){
 const mm=$('minimap');if(!mm||getComputedStyle(mm).display==='none')return;
 const mr=mm.getBoundingClientRect();let shift=0;
 board.querySelectorAll(':scope>.frame .phone').forEach(ph=>{
  const r=ph.getBoundingClientRect();
  if(r.right>mr.left&&r.left<mr.right&&r.bottom>mr.top&&r.top<mr.bottom)shift=Math.max(shift,r.bottom-mr.top+10);
 });
 if(shift>0){panY-=shift;apply()}
}
function refitAfterPanel(){
 if(flowMode)return;
 const d=dimensions(),w=availableWidth(),full=vp.clientHeight;
 const fitted=Math.abs(scale-Math.max(.1,Math.min(1,(w-56)/d.w,(full-56)/d.h)))<0.02;
 if(fitted){
  const h=Math.max(160,full-minimapClearance());
  scale=Math.max(.1,Math.min(1,(w-56)/d.w,(h-56)/d.h));
  panX=(w-d.w*scale)/2;panY=(h-d.h*scale)/2;apply();
 }else apply();
 clearMinimapOverlap();
}
const COMMENT_BADGE_COLORS=['#1373c5','#c92a2a','#0e845b','#6f42c1','#c05616','#0b7a8a','#be185d','#3b4cca','#2f7d32','#a21caf','#9a3412','#335c81','#9a6700','#7e22ce','#115e59','#b91c1c','#1d4ed8','#4d7c0f','#9d174d','#6b4226'];
function commentBadgeColor(n){return COMMENT_BADGE_COLORS[(Math.max(1,n)-1)%COMMENT_BADGE_COLORS.length]}
function paintCommentBadge(el,n){el.textContent=String(n);el.style.background=commentBadgeColor(n);el.style.color='#ffffff';el.dataset.badge=String(n)}
function paintCommentPins(){
 board.querySelectorAll('.comment-pin').forEach(n=>n.remove());
 comments.forEach((c,i)=>{
  const pin=document.createElement('button');pin.type='button';pin.className='comment-pin';paintCommentBadge(pin,i+1);
  pin.onclick=e=>{e.preventDefault();e.stopPropagation();openPanel();locateComment(c)};
  const target=c.target&&$(c.target);
  if(target&&target.closest('.phone')){const hostEl=target;hostEl.style.position=hostEl.style.position||'relative';pin.style.right='4px';pin.style.top='4px';hostEl.append(pin);return}
  const art=commentArticle(c);const title=art&&art.querySelector('.frame-title h2');
  if(title){title.append(pin);return}
 });
}
function syncCanvasChrome(){
 const narrow=innerWidth<=700;
 const pill=$('canvas-pill'),foot=$('canvas-foot');
 if(pill)pill.hidden=!narrow;if(foot)foot.hidden=!narrow;
 if($('pill-tile'))$('pill-tile').setAttribute('aria-pressed',String(!flowMode));
 if($('pill-flow'))$('pill-flow').setAttribute('aria-pressed',String(flowMode));
 const meta=$('canvas-foot-meta');if(meta)meta.textContent=(flowMode?tr('h.flow'):tr('h.tile'))+' · '+tr('c.framesN',{n:(project&&project.frames||[]).length});
 const rename=$('more-rename');if(rename){rename.hidden=!!canvasIsArchived();rename.disabled=!!historyRev||!!canvasIsArchived()}
}
function bindCanvasChrome(){
 const more=$('canvas-more'),menu=$('canvas-more-menu');
 if(more&&menu){
  more.onclick=e=>{e.stopPropagation();const open=menu.hidden;menu.hidden=!open;more.setAttribute('aria-expanded',String(open));if(open){const r=more.getBoundingClientRect();menu.style.top=(r.bottom+4)+'px';menu.style.left=Math.max(8,r.right-menu.offsetWidth)+'px'}};
  document.addEventListener('click',e=>{if(!menu.hidden&&!e.target.closest('#canvas-more-menu')&&!e.target.closest('#canvas-more')){menu.hidden=true;more.setAttribute('aria-expanded','false')}});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!menu.hidden){menu.hidden=true;more.setAttribute('aria-expanded','false')}});
 }
 if($('more-rename'))$('more-rename').onclick=()=>{menu.hidden=true;startBrandRename()};
 if($('more-design-notes'))$('more-design-notes').onclick=()=>{menu.hidden=true;if(more)more.setAttribute('aria-expanded','false');dnBtn.click()};
 if($('more-fit'))$('more-fit').onclick=()=>{menu.hidden=true;fit()};
 if($('pill-tile'))$('pill-tile').onclick=()=>setView('tile');
 if($('pill-flow'))$('pill-flow').onclick=()=>setView('flow');
 if($('pill-comment'))$('pill-comment').onclick=()=>setMode(!commentMode,'point');
 if($('pill-theme'))$('pill-theme').onclick=toggleTheme;
 if($('foot-fit'))$('foot-fit').onclick=()=>fit();
 if($('foot-preview'))$('foot-preview').onclick=()=>openPreview();
 if($('shortcuts-close-bottom'))$('shortcuts-close-bottom').onclick=()=>$('shortcuts-dialog').close();
 if($('dn-close-bottom'))$('dn-close-bottom').onclick=()=>$('design-dialog').close();
 if($('dn-copy'))$('dn-copy').onclick=async()=>{const md=await fetchDesign(historyIsLive?null:historyRev);if(typeof md==='string'){await copyText(md);toast(tr('c.copied1'))}};
 addEventListener('resize',syncCanvasChrome);
 board.addEventListener('mouseover',e=>{
  if(!commentMode||commentSubMode!=='point')return;
  const el=e.target.closest('[data-comment]');let lab=$('comment-hover-label');
  if(!el){if(lab)lab.hidden=true;return}
  if(!lab){lab=document.createElement('div');lab.id='comment-hover-label';lab.className='comment-label';board.append(lab)}
  const name=el.dataset.comment||el.id||'';lab.textContent=name;lab.hidden=false;
  const r=el.getBoundingClientRect(),b=board.getBoundingClientRect();
  lab.style.left=((r.left-b.left)/scale)+'px';lab.style.top=((r.top-b.top)/scale-18)+'px';
 });
 syncCanvasChrome();paintCommentPins();
 const rev=$('history-rev');if(rev)rev.textContent=(historyRev||revision||'');
}

bindCanvasChrome();
})().catch(error=>{const message=document.createElement('p');message.className='canvas-error';message.setAttribute('role','alert');message.textContent=tr('c.err.start',{msg:error.message});document.body.append(message);console.error(error)});
