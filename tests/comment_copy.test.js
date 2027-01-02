// SPDX-License-Identifier: Apache-2.0
// node tests for the <comment-copy> block of assets/canvas.js: the text behind "Copy this comment" and "Copy for AI"
// (run: node tests/comment_copy.test.js)
const fs=require('fs'),assert=require('assert'),path=require('path');
const src=fs.readFileSync(path.join(__dirname,'..','assets','canvas.js'),'utf8');
const block=src.match(/\/\/ <comment-copy>[\s\S]*?\/\/ <\/comment-copy>/);assert(block,'block missing');
const {commentFeedbackText,commentCanvasUrl}=new Function(block[0]+'\n;return{commentFeedbackText,commentCanvasUrl}')();
const dict=JSON.parse(fs.readFileSync(path.join(__dirname,'..','assets','i18n.json'),'utf8'));
const trFor=lang=>(key,params)=>{let text=dict[lang][key];assert(typeof text==='string','missing key '+key);return params?text.replace(/\{(\w+)\}/g,(m,n)=>(n in params?params[n]:m)):text};
const zh=trFor('zh'),en=trFor('en');
let n=0,fail=0;const t=(name,fn)=>{try{fn();n++;console.log('PASS',name)}catch(e){fail++;console.log('FAIL',name,e.message)}};
const meta={name:'Board',id:'proj',rev:'r2'};
const one={frame:'Canvas',element:'Note heading',target:'~note~intro~heading',text:'panel copy locate',status:'changed',replies:[{text:'agent reply'}]};

t('one comment uses the Copy for AI header and a single numbered row, in English',()=>{
 assert.strictEqual(commentFeedbackText(meta,[one],en),[
  'Board design comments (proj / r2)',
  'Please update the canvas at these elements:',
  '',
  '1. Canvas / Note heading',
  'Element ID: ~note~intro~heading',
  'Feedback: panel copy locate'].join('\n'));
});
t('the same comment in Chinese uses the Chinese header and row labels',()=>{
 assert.strictEqual(commentFeedbackText(meta,[one],zh),[
  'Board \u8bbe\u8ba1\u8bc4\u8bba\uff08proj / r2\uff09',
  '\u8bf7\u6309\u4ee5\u4e0b\u5143\u7d20\u4f4d\u7f6e\u4fee\u6539\u753b\u5e03\uff1a',
  '',
  '1. Canvas / Note heading',
  '\u5143\u7d20 ID\uff1a~note~intro~heading',
  '\u610f\u89c1\uff1apanel copy locate'].join('\n'));
});
t('status and replies are not part of the payload (they stay on the card)',()=>{
 const text=commentFeedbackText(meta,[one],en);
 assert(!/changed|Pending|agent reply|replies/.test(text),text);
});
t('several comments are numbered in order and separated by a blank line, same as Copy for AI',()=>{
 const second={frame:'Screen 1',element:'Button',target:'f01--b',text:'older comment'};
 const text=commentFeedbackText(meta,[one,second],en);
 assert(text.includes('1. Canvas / Note heading\nElement ID: ~note~intro~heading\nFeedback: panel copy locate\n\n2. Screen 1 / Button\nElement ID: f01--b\nFeedback: older comment'),text);
 assert.strictEqual(commentFeedbackText({name:'Board',id:'proj',rev:'r9'},[one],en).split('\n')[0],'Board design comments (proj / r9)');
});
t('feedback text is copied as stored, including a newline',()=>{
 const text=commentFeedbackText(meta,[{frame:'Canvas',element:'tip',target:'~note~intro~tip',text:'line one\nline two'}],en);
 assert(text.endsWith('Feedback: line one\nline two'),text);
});
t('the page wires each card button to this text, and history uses the snapshot rev',()=>{
 assert(src.includes('function feedback(rows){return commentFeedbackText({name:project.name,id:project.id,rev:historyRev||revision,url:commentCanvasUrl(location.origin,location.pathname,historyRev)},rows,tr)}'),'feedback() must pass the snapshot rev and canvas url');
 assert(src.includes("b.className='copy-comment'"),'per-card button missing');
 assert(src.includes('copyFeedbackRows([c])'),'button must copy that one comment');
 assert(src.includes('actions.append(commentCopyButton(c),locate)'),'history cards must offer copy');
 assert(src.includes('actions.append(commentCopyButton(c),locate,edit,remove)'),'live cards must offer copy');
 assert(!src.includes("$('comment-filter')"),'status filter must be gone');
 assert(src.includes("toast(tr('c.copied',{n:rows.length}))"),'successful copy must toast');
});
const region={kind:'region',frame:'\u767b\u5f55\u9875',element:'\u6846\u9009\u533a\u57df\uff08\u542b 2 \u4e2a\u5143\u7d20\uff09',target:'~board~region',region:{x:120,y:340,w:260,h:140},targets:[{target:'login--title',element:'\u6807\u9898'},{target:'login--submit-btn',element:'\u63d0\u4ea4\u6309\u94ae'}],text:'\u8fd9\u4e24\u4e2a\u5143\u7d20\u95f4\u8ddd\u592a\u6324\u4e86'};
t('a region comment with targets uses the region Copy-for-AI lines in Chinese',()=>{
 const text=commentFeedbackText(meta,[region],zh);
 assert(text.includes(['1. \u767b\u5f55\u9875 / \u6846\u9009\u533a\u57df\uff08\u542b 2 \u4e2a\u5143\u7d20\uff09','\u533a\u57df\uff1aboard (x=120, y=340, w=260, h=140)','\u6d89\u53ca\u5143\u7d20\uff1alogin--title\uff08\u6807\u9898\uff09\u3001login--submit-btn\uff08\u63d0\u4ea4\u6309\u94ae\uff09','\u610f\u89c1\uff1a\u8fd9\u4e24\u4e2a\u5143\u7d20\u95f4\u8ddd\u592a\u6324\u4e86'].join('\n')),text);
 assert(!text.includes('\u5143\u7d20 ID\uff1a~board~region'),text);
});
t('a region comment with targets uses the region Copy-for-AI lines in English',()=>{
 const row={kind:'region',frame:'Login',element:'Selection (2 elements)',target:'~board~region',region:{x:120,y:340,w:260,h:140},targets:[{target:'login--title',element:'Title'},{target:'login--submit-btn',element:'Submit button'}],text:'too tight'};
 const text=commentFeedbackText(meta,[row],en);
 assert(text.includes(['1. Login / Selection (2 elements)','Region: board (x=120, y=340, w=260, h=140)','Elements: login--title (Title), login--submit-btn (Submit button)','Feedback: too tight'].join('\n')),text);
});
t('Copy for AI includes the canvas URL under the header in both languages',()=>{
 const withUrl={...meta,url:'http://192.168.2.13:4199/'};
 assert.strictEqual(commentFeedbackText(withUrl,[one],zh).split('\n').slice(0,3).join('\n'),[
  'Board \u8bbe\u8ba1\u8bc4\u8bba\uff08proj / r2\uff09',
  '\u753b\u5e03\uff1ahttp://192.168.2.13:4199/',
  '\u8bf7\u6309\u4ee5\u4e0b\u5143\u7d20\u4f4d\u7f6e\u4fee\u6539\u753b\u5e03\uff1a'].join('\n'));
 assert.strictEqual(commentFeedbackText(withUrl,[one],en).split('\n').slice(0,3).join('\n'),[
  'Board design comments (proj / r2)',
  'Canvas: http://192.168.2.13:4199/',
  'Please update the canvas at these elements:'].join('\n'));
 assert(!commentFeedbackText(meta,[one],en).split('\n').some(l=>l.startsWith('Canvas:')),'omitted url must drop the Canvas line');
 assert(!commentFeedbackText({...meta,url:''},[one],zh).split('\n').some(l=>l.startsWith('\u753b\u5e03\uff1a')),'empty url must drop the canvas line');
 assert.strictEqual(commentCanvasUrl('http://192.168.2.13:4199','/'),'http://192.168.2.13:4199/');
 assert.strictEqual(commentCanvasUrl('http://192.168.2.13:4199/','/','v1'),'http://192.168.2.13:4199/?rev=v1');
 assert.strictEqual(commentCanvasUrl('http://h:1','/board','r 2'),'http://h:1/board?rev=r%202');
});
t('region coordinates in Copy for AI are rounded to integers',()=>{
 const row={kind:'region',frame:'Login',element:'Selection',target:'~board~region',region:{x:470.647,y:267.4,w:195.6,h:58.2},targets:[],text:'tight'};
 const text=commentFeedbackText(meta,[row],en);
 assert(text.includes('Region: board (x=471, y=267, w=196, h=58)'),text);
 assert(!/470\.647|267\.4|195\.6|58\.2/.test(text),text);
});
t('a region comment with no targets omits the elements line',()=>{
 const row={kind:'region',frame:'Canvas area',element:'Selection',target:'~board~region',region:{x:10,y:20,w:30,h:40},targets:[],text:'empty'};
 const text=commentFeedbackText(meta,[row],en);
 assert(text.includes('1. Canvas area / Selection\nRegion: board (x=10, y=20, w=30, h=40)\nFeedback: empty'),text);
 assert(!/Elements:/.test(text),text);
 const zhText=commentFeedbackText(meta,[{...row,frame:'\u753b\u5e03\u533a\u57df',element:'\u6846\u9009\u533a\u57df'}],zh);
 assert(zhText.includes('1. \u753b\u5e03\u533a\u57df / \u6846\u9009\u533a\u57df\n\u533a\u57df\uff1aboard (x=10, y=20, w=30, h=40)\n\u610f\u89c1\uff1aempty'),zhText);
 assert(!/\u6d89\u53ca\u5143\u7d20/.test(zhText),zhText);
});
t('EXPORT_DROP_IDS contains the new comment icon button ids',()=>{
 const caps=src.match(/\/\/ <export-caps>[\s\S]*?\/\/ <\/export-caps>/);assert(caps,'export-caps missing');
 const {EXPORT_DROP_IDS}=new Function(caps[0]+'\n;return{EXPORT_DROP_IDS}')();
 assert(EXPORT_DROP_IDS.includes('annotate-point'),'annotate-point');
 assert(EXPORT_DROP_IDS.includes('annotate-box'),'annotate-box');
});
console.log(n+' passed, '+fail+' failed');process.exit(fail?1:0);
