"use strict";
const $=id=>document.getElementById(id), D=JSON.parse($("payload").textContent), board=$("board"),layer=$("layer"),aside=$("aside");
const words={
 brand:["证据地图","Proof Atlas"],title:["项目脑图","Project map"],archive:["版本档案 ↗","Archive ↗"],
 term:["搜索编号、标题、算法或文件","Search ID, title, algorithm or file"],find:["搜索","Find"],close:["关闭","Close"],
 modules:["个模块","modules"],items:["个条目","entries"],links:["条关系","links"],local:["本地索引","Local index"],offline:["离线快照","Offline"],
 issues:["待处理","Open"],home:["定位主结论","Main claim"],overview:["模块全景","Overview"],module:["模块内部","Module"],focus:["依赖路径","Dependencies"],
 back:["← 返回","← Back"],out:["缩小一层","Zoom out"],in:["放大一层","Zoom in"],level:["层级","Level"],packs:["模块分区","Module ranges"],
 recorded:["已登记","Recorded"],solid:["前提 / 检查","Premise / check"],soft:["引用 / 关联","Reference / link"],
 note:["箭头从依据指向使用者。图中关联用于追溯，验收结论以原始证据为准。","Arrows run from evidence to consumers. Follow links for context and review the original evidence before acceptance."],
 imported:["接管档案 · 只展示登记的关系，没有运行验证程序或 Lean 内核。","Imported snapshot · Links reflect the catalog. No verification program or Lean kernel was run."],
 choose:["选中模块查看关系，双击或滚轮放大","Select a module, double-click or scroll to zoom"],
 choosePack:["选择分区逐层放大","Select a range to zoom in"],sample:["圆点为比例抽样","Dots show proportions"],
 range:["分区","Range"],group:["模块","Module"],open:["展开模块 →","Explore module →"],drill:["展开分区 →","Explore range →"],
 ahead:["直接上游","Inputs"],after:["直接下游","Consumers"],unlinked:["本层没有跨组连线","No links across these groups"],
 all:["查看全部","Show all"],list:["条目目录","Entry list"],hint:["只画本页条目之间的关系，选择条目可跨模块追溯","Only links on this page are drawn. Select an entry to trace across modules."],
 prev:["上一页","Previous"],next:["下一页","Next"],direct:["直接前提","Direct inputs"],children:["直接使用者","Direct consumers"],
 up:["全部上游","All upstream"],down:["下游影响","All downstream"],parents:["直接前提","Direct inputs"],current:["当前条目","Selected entry"],
 follow:["选择相邻条目继续追溯","Select a neighbor to continue tracing"],none:["没有已登记项","None recorded"],
 inspect:["打开详情 ↗","Open details ↗"],return:["← 回到地图","← Map"],source:["原始材料","Source"],preview:["查看材料","Preview"],report:["功能报告 ↗","Feature report ↗"],
 provenance:["关系追踪","Trace links"],blueprint:["新蓝图尚未导入复验回执。","No verification receipt loaded for this blueprint."],
 reuse:["依据指定回执核对复用资格。","Reuse was evaluated against the selected receipt."],
 search:["搜索结果","Search results"],empty:["没有匹配条目","No matches"],reset:["回到选中项","Selection"],waiting:["读取中…","Loading…"],
 short:["最短关联路径","Shortest link path"],steps:["步","steps"],noIndex:["本页只含全景。运行 python atlas.py serve <地图目录>，用终端给出的本机地址打开完整索引。","Overview only. Run python atlas.py serve <map directory> and open the local URL printed in the terminal."],
 error:["无法读取这条记录，请检查索引版本或链接。","Could not load this record. Check the index version or link."],
 adopted:["沿用前提","Adopted"],historical:["历史资料","Historical"],reused:["证据复用","Reused"],computed:["计算材料","Computed"],
 assumption:["模型假设","Assumption"],given:["既定条件","Given"],derived:["推导","Derived"],measured:["样本实测","Measured"],failed:["存在反例","Refuted"],
 blocked:["前提未满足","Blocked"],unverified:["未验证","Unverified"],pending:["待处理","Pending"],uses:["引用","Uses"],checks:["验收项","Checks"],
 needs:["前提","Premise"],implements:["实现","Implements"],calls:["调用","Calls"],input:["输入","Input"],environment:["环境","Environment"],candidate:["待核实","Tentative"],
 first:["主结论","Main claim"],view:["浏览条目","Browse entries"],page:["页","Page"],missing:["未收录材料正文。","Source text was not included."],
 limit:["显示主要关系与选中项连线","Strongest and selected links"],relations:["条跨组关系","cross-group links"]
};
const make=(p,t,x,c="")=>{const n=document.createElement(t);n.textContent=x;n.className=c;p.append(n);return n};
const btn=(p,x,fn,c="btn")=>{const n=make(p,"button",x,c);n.onclick=fn;return n};
const svg=(p,t,o)=>{const n=document.createElementNS("http://www.w3.org/2000/svg",t);for(const [k,v] of Object.entries(o))n.setAttribute(k,v);p.append(n);return n};
const sum=rows=>rows.reduce((n,r)=>n+r[2],0), count=n=>n.toLocaleString("en-US"), issue=s=>["failed","blocked","pending","unverified"].includes(s);
const offline=D.indexed&&location.protocol==="file:", db=new Map(),up=new Map(),down=new Map(),catalog=new Map(),tr=new Map();
function add(m,k,item){if(!m.has(k))m.set(k,[]);m.get(k).push(item)}
if(!D.indexed){
 for(const row of D.nodes)db.set(row[0],row);
 for(const [a,b,k] of D.edges){add(up,b,[a,k]);add(down,a,[b,k])}
 for(const [id,l,t,s] of D.labels)tr.set(id+l,[t,s]);
 for(const x of [D.top,...Object.values(D.tiles)])if(x.step===1)for(const g of x.groups)catalog.set(g[0],g[3])
}
let lang="zh", S, epoch=0, draw=null;
const colors=["#138574","#cd8528","#4968d8","#92a1b9"];
const T=k=>Object.hasOwn(words,k)?words[k][Number(lang==="en")]:k;
const groupName=g=>D.groupNames[g]?.[lang]||g;
const label=g=>S.step>1?"#"+count(g[3]+1)+" – "+count(g[3]+g[4]):groupName(g[0]);
function localized(r){
 const v=tr.get(r[0]+lang);
 if(!v)return r;
 const n=[...r];n[2]=v[0];n[4]=v[1];return n
}
function tag(p,s){return make(p,"span",T(s),"tag "+(s==="failed"?"bad":issue(s)?"wait":["measured","reused"].includes(s)?"good":["adopted","historical"].includes(s)?"old":""))}
async function ask(op,key="",offset=0,group="",issues=0){
 if(D.indexed){
   if(offline)throw Error(T("noIndex"));
   const r=await fetch("/query?"+new URLSearchParams({op,key,offset,group,issues,lang,compact:1}));
   if(!r.ok)throw Error(T("error"));return r.json()
 }
 if(op==="tile")return D.tiles[key+"/"+offset];
 if(op==="position")return D.nodes.filter(r=>r[1]===key&&r[0]<group).length;
 if(op==="locate")return [catalog.get(key)];
 if(op==="source")return Object.hasOwn(D.sources,key)?D.sources[key]:null;
 if(op==="get")return db.has(key)?localized(db.get(key)):null;
 if(op==="window"){
   const rows=D.nodes.filter(x=>x[1]===key).slice(offset,offset+D.window+1).map(localized);
   const ids=new Set(rows.slice(0,D.window).map(x=>x[0]));
   return {rows,edges:D.edges.filter(([a,b])=>ids.has(a)&&ids.has(b))}
 }
 if(op==="route"){
   const from=new Map([[group,null]]),queue=[group];
   for(const k of queue){
     if(from.has(key))break;
     for(const [p] of up.get(k)||[])if(!from.has(p)){from.set(p,k);queue.push(p)}
   }
   const ids=[];if(!from.has(key))return null;
   for(let k=key;k!==null;k=from.get(k))ids.push(k);
   return {ids:ids.slice(0,20),length:ids.length}
 }
 let rows=[];
 if(op==="search"){
   const text=key.toLowerCase();
   for(const [id,r] of db){
     if((group&&group!==r[1])||(issues&&!issue(r[3])))continue;
     if(db.has(key)?id===key:[...r,...(tr.get(id+"zh")||[]),...(tr.get(id+"en")||[])].join(" ").toLowerCase().includes(text))rows.push(r);
   }
 }else{
   const side=["up","parents"].includes(op)?up:down;
   if(op==="parents"||op==="children")rows=(side.get(key)||[]).map(([id,t])=>[...db.get(id),t]);
   else{const seen=new Set([key]),queue=[key];for(const id of queue)for(const [k] of side.get(id)||[])if(!seen.has(k)){seen.add(k);queue.push(k);rows.push(db.get(k))}}
 }
 return rows.slice(offset,offset+D.page+1).map(localized)
}
function fail(e){$("notice").textContent=e.message||T("error");$("notice").hidden=false}
window.addEventListener("unhandledrejection",e=>fail(e.reason));
function url(state){
 const fields={lang,view:state.view,id:state.id,at:state.at,step:state.step,offset:state.offset};
 if(state.group)fields.group=state.group;
 if(state.path?.length>1){fields.start=state.path.ids[0];fields.end=state.end}
 return "#"+new URLSearchParams(fields)
}
function decode(){
 const p=new URLSearchParams(location.hash.slice(1));
 lang=p.get("lang")==="en"?"en":"zh";
 const at=Number(p.get("at")??D.home),step=Number(p.get("step")||D.top.step);
 return {view:["module","focus","entry"].includes(p.get("view"))?p.get("view"):"overview",
         id:p.get("id")||D.key,at:Number.isInteger(at)&&at>=0&&at<D.groupCount?at:D.home,
         step:Number.isInteger(step)&&step>0&&step<=D.top.step?step:D.top.step,offset:Math.max(0,Number.parseInt(p.get("offset"))||0),
         group:p.get("group")||"",start:p.get("start"),end:p.get("end")}
}
let depth=history.state?.ek||0;
function go(change,replace=false){
 if(offline)return;
 const state={...S,path:null,start:null,end:null,filters:null,...change};
 if(!replace)depth++;
 history[replace?"replaceState":"pushState"]({ek:depth},"",url(state));
 render(state)
}
function link(p,text,change,cls="btn"){
 const el=make(p,"a",text,cls);el.href=url({...S,path:null,...change});
 el.onclick=e=>{if(!e.ctrlKey&&!e.metaKey&&!e.shiftKey){e.preventDefault();go(change)}};
 return el
}
function select(id,path=null,end=null){go({view:"focus",id,path,end,offset:0})}
function back(){
 if(depth>0)history.back();
 else if(S.view==="entry")select(S.id);
 else zoom(-1)
}
function overview(){go({view:"overview",step:D.top.step,offset:0})}
async function enterModule(at,group){
 const token=epoch, id=S.id;
 const node=await ask("get",id);
 if(token!==epoch)return;
 const index=node?.[1]===group?await ask("position",group,0,id):0;
 if(token===epoch)go({view:"module",at,group,offset:Math.floor(index/D.window)*D.window})
}
function zoom(delta,at=S.at){
 if(delta<0){
   if(S.view==="entry")return select(S.id);
   if(S.view==="focus")return enterModule(S.at,S.group);
   return go({view:"overview",step:S.view==="module"?1:Math.min(D.top.step,S.step*D.fan)})
 }
 if(S.view==="overview"&&S.step>1)return go({step:S.step/D.fan,at});
 if(S.view==="overview")return enterModule(at,S.tile.groups.find(g=>g[3]===at)[0]);
 if(S.view==="module")return select(S.id);
 if(S.view==="focus")go({view:"entry"})
}
function bar(){
 document.documentElement.lang=lang==="zh"?"zh-CN":"en";
 document.querySelectorAll("[data-t]").forEach(n=>n.textContent=T(n.dataset.t));
 $("title").textContent=D.title[lang]||T("title");document.title=$("title").textContent+" · EngKit";
 $("term").placeholder=T("term");$("term").setAttribute("aria-label",T("term"));
 $("lang").textContent=lang==="zh"?"EN":"中文";
 $("archive").hidden=D.imported||D.indexed||!D.archive;
 $("stats").textContent=[[D.groupCount,"modules"],[D.total,"items"],[D.count,"links"]].map(([n,k])=>count(n)+" "+T(k)).join("　·　")+"　/　"+T(D.indexed?"local":"offline");
 $("issues").textContent=T("issues")+" "+count(D.issues);
 $("note").textContent=T(D.imported?"imported":"note");
 for(const k of ["overview","module","focus"])$(k).setAttribute("aria-pressed",String(S.view===k));
 for(const k of ["in","out"]){$(k).setAttribute("aria-label",T(k));$(k).title=T(k)}
 const far=S.view==="overview"&&S.step===D.top.step;
 $("focus").disabled=$("module").disabled=false;$("out").disabled=far;$("back").disabled=far&&!depth;
 const max=Math.round(Math.log(D.top.step)/Math.log(D.fan))+3;
 const current=S.view==="overview"?max-2-Math.round(Math.log(S.step)/Math.log(D.fan)):max-(S.view==="module"?1:0);
 $("level").textContent=current+" / "+max;
 $("workspace").hidden=$("hero").hidden=S.view==="entry";$("reader").hidden=S.view!=="entry";
 $("legend").replaceChildren();
 $("issues").hidden=!D.issues;
 if(D.legend?.length&&S.view==="overview"){
   D.legend.forEach((names,i)=>{
     const line=make($("legend"),"span","","line");
     make(line,"i","","dot").style.background=colors[i];
     make(line,"span",names[Number(lang==="en")])
   });
   make($("legend"),"span",T("soft"));return
 }
 for(const [k,c] of [["recorded","dot"],["issues","dot issue"],["solid","wire"],["soft","wire soft"]]){
   const line=make($("legend"),"span","","line");make(line,"i","",c);make(line,"span",T(k))
 }
}
function page(p,offset,n,more,fn){
 if(!more&&!offset)return;
 const box=make(p,"div","","actions");
 btn(box,"‹ "+T("prev"),()=>fn(offset-n)).disabled=!offset;
 make(box,"small",Math.floor(offset/n)+1);
 btn(box,T("next")+" ›",()=>fn(offset+n)).disabled=!more
}

function result(p,r,fn){
 const b=btn(p,"",fn,"entry"),head=make(b,"div","","bar");
 make(head,"span",r[0],"mono");tag(head,r[3]);make(b,"b",r[2]);make(b,"small",groupName(r[1])+(r[6]?" · "+T(r[6]):""))
}
async function list(op,key="",offset=0,group="",issues=0){
 if(S.view==="entry"){go({view:"focus",list:[op,key,offset,group,issues]});return}
 const filters=[op,key,offset,group,issues];
 const token=++epoch;
 const rows=await ask(op,key,offset,group,issues);if(token!==epoch)return;
 S.filters=filters;
 aside.replaceChildren();aside.scrollTop=0;
 const p=make(aside,"div","","pad"),top=make(p,"div","","bar");
 make(top,"b",issues?T("issues"):group?groupName(group):T(op));
 btn(top,T("reset"),()=>{S.filters=null;render(S)},"pill");
 if(key)make(p,"p",key,"mono");
 if(!rows.length)make(p,"p",T("empty"));
 page(p,offset,D.page,rows.length>D.page,i=>list(op,key,i,group,issues));
 for(const r of rows.slice(0,D.page))result(aside,r,async()=>{
   let path=null,end=null;
   if(op==="up"||op==="down"){
     end=op==="up"?key:r[0];
     path=await ask("route",op==="up"?r[0]:key,0,end);
     if(token!==epoch)return
   }
   select(r[0],path,end)
 });
 if(innerWidth<=1020)aside.scrollIntoView({block:"nearest"})
}
function connect(pairs,parts,chosen,round){
 const view=$("wires"),bounds=$("scene").getBoundingClientRect();
 view.replaceChildren();
 const thin=round&&bounds.width<480;
 const dense=pairs.length>32;
 const strongPairs=new Set([...pairs].sort((x,y)=>y[2]-x[2]).slice(0,thin?6:14).map(r=>JSON.stringify(r.slice(0,2))));
 for(const [a,b,n,strong] of [...pairs].sort((x,y)=>Number(x.slice(0,2).includes(chosen))-Number(y.slice(0,2).includes(chosen)))){
   const hot=a===chosen||b===chosen,left=parts.get(a),right=parts.get(b);
   if(!left||!right||a===b||(!hot&&(thin||dense)&&!strongPairs.has(JSON.stringify([a,b]))))continue;
   const u=left.getBoundingClientRect(),v=right.getBoundingClientRect();
   let x=u.left+u.width/2-bounds.x,y=u.top+u.height/2-bounds.y,X=v.left+v.width/2-bounds.x,Y=v.top+v.height/2-bounds.y;
   const len=Math.hypot(X-x,Y-y);if(!len)continue;
   const dx=(X-x)/len,dy=(Y-y)/len;
   const gap=r=>round?r.width/2+4:Math.min(r.width/(2*Math.abs(dx)),r.height/(2*Math.abs(dy)))+3;
   let bend=(len>bounds.width*.42?.16:.055)*len;
   if(Math.abs(dx)<.1)bend=Math.min(round?119:70,len*.38)*(x<bounds.width/2?1:-1)*dy;
   else if(Math.abs(dy)<.1&&len>bounds.width*.38)bend=Math.min(round?122:80,len*.33)*(y<bounds.height/2?-1:1)*dx;
   else if(!round)bend=0;
   const a1=gap(u),a2=gap(v);x+=a1*dx;y+=a1*dy;X-=a2*dx;Y-=a2*dy;
   const m=(x+X)/2-dy*bend,h=(y+Y)/2+dx*bend,color=hot?"#3e60cf":"#a5b5ce";
   svg(view,"path",{d:"M"+x+" "+y+" Q"+m+" "+h+" "+X+" "+Y,stroke:color,fill:"none",
        "stroke-width":(hot?2:1.2)+Math.min(1.2,Math.log10(n)*.35),"stroke-dasharray":strong?"none":"5 4",opacity:hot?1:dense?.64:1});
   svg(view,"path",{d:"M-7 -4 L1 0 L-7 4 Z",fill:color,transform:"translate("+X+" "+Y+") rotate("+Math.atan2(Y-h,X-m)*180/Math.PI+")"})
 }
}
function positions(keys,pairs,round){
 const width=layer.clientWidth, tiny=width<440;
 const ids=new Set(keys), order=[];
 // Peel acyclic layers. Cyclic imports use stable catalog order for the unresolved remainder.
 while(ids.size){
   const found=[...ids].filter(k=>!pairs.some(([a,b])=>b===k&&ids.has(a)&&a!==b));
   if(!found.length){order.push(...ids);break}
   for(const k of found){ids.delete(k);order.push(k)}
 }
 const cols=Math.min(keys.length,Math.max(2,Math.min(width<620?3:width<1040?4:5,Math.ceil(keys.length/3)+Number(keys.length<=6))));
 const cell=width/cols, rows=Math.ceil(keys.length/cols);
 const height=Math.max(width<620?330:410,rows*(round?(tiny?117:148):110));
 layer.style.height=height+"px";
 const out=new Map();
 for(let i=0;i<cols;i++){
   const first=Math.round(i*keys.length/cols),last=Math.round((i+1)*keys.length/cols);
   for(let j=first;j<last;j++){
     const pos=(j-first+.5)/(last-first);
     out.set(order[j],{x:(i+.5)*cell,y:pos*height,w:cell,h:height/(last-first)})
   }
 }
 return out
}
function move(b,p,max){
 b.style.left=p.x+"px";b.style.top=p.y+"px";b.style.maxWidth=max+"px"
}
function overviewGraph(){
 const {groups,pairs}=S.tile;
 layer.replaceChildren();
 const loc=positions(groups.map(g=>g[3]),pairs,true),parts=new Map();
 const width=layer.clientWidth, free=width>720&&S.step===1&&groups.every(g=>Array.isArray(D.layout?.[g[0]]));
 if(free)layer.style.height="488px";
 for(const g of groups){
   const [,n,bad,i]=g,on=i===S.chosen,p=loc.get(i);
   if(free){
     const [x,y]=D.layout[g[0]];
     Object.assign(p,{x:x*width,y:y*488,w:width*.2,h:165})
   }
   const name=label(g),b=btn(layer,"",()=>{
     if(i!==S.chosen)go({at:i},true)
   },"cluster");
   b.dataset.at=i;b.ondblclick=()=>zoom(1,i);
   b.onkeydown=e=>{if(e.key==="Enter"&&on)zoom(1,i)};
   move(b,p,p.w-9);
   b.setAttribute("aria-pressed",String(on));b.title=name+" · "+count(n)+" "+T("items");
   const w=Math.floor(free?Math.min(156,width*.177,38+Math.sqrt(n)*10):Math.min(p.w*.65,p.h-51,142,58+Math.log2(n+1)*11)),c=w/2;
   const dotCount=Math.min(180,n),radius=Math.min(6,(c-7)/Math.sqrt(dotCount)*.66);
   const icon=svg(b,"svg",{width:w,height:w,"aria-hidden":"true"});
   parts.set(i,icon);
   svg(icon,"circle",{cx:c,cy:c,r:c-1,fill:on?"#edf2ff":"#fff",stroke:on?"#3458ce":"#c1cfe6","stroke-width":on?2.3:1.3});
   if(on)svg(icon,"circle",{cx:c,cy:c,r:c+3,fill:"none",stroke:"#dae4ff","stroke-width":3});
   const warn=bad?Math.max(1,Math.round(bad*dotCount/n)):0;
   const samples=D.kinds&&S.step===1&&n===dotCount?D.nodes.filter(r=>r[1]===g[0]):[];
   for(let j=0;j<dotCount;j++){
     const a=j*2.399963,d=(c-radius-7)*Math.sqrt(j/dotCount);
     const item=samples[j],color=colors[D.kinds?.[item?.[0]]]||(j<warn?"#df872d":on?"#324fcc":"#5676d9");
     const dot=svg(icon,"circle",{cx:c+Math.cos(a)*d,cy:c+Math.sin(a)*d,r:radius,fill:color});
     if(item){
       svg(dot,"title",{}).textContent=localized(item)[2];
       dot.onclick=e=>{if(e.pointerType==="touch")return;e.stopPropagation();select(item[0])}
     }
   }
   if(n===1)svg(icon,"circle",{cx:c,cy:c,r:12,fill:"none",stroke:warn?"#f4ca92":"#bbcbee","stroke-width":1.4});
   const title=make(b,"span",name);make(title,"em",count(n))
 }
 connect(pairs,parts,S.chosen,true)
}
function clusterPanel(){
 const {groups,pairs}=S.tile, g=groups.find(x=>x[3]===S.chosen),pack=S.step>1;
 const p=make(aside,"div","","pad"),top=make(p,"div","","bar");
 make(top,"span",T(pack?"range":"group")+"  /  "+(g[3]+1),"mono");
 if(g[2])make(top,"span",T("issues")+" "+count(g[2]),"tag wait");
 make(p,"h2",label(g));const info=make(p,"div","","info");
 const related=pairs.filter(([a,b])=>a===S.chosen||b===S.chosen);
 for(const [v,k] of [[g[1],"items"],pack?[g[4],"modules"]:[sum(related),"relations"]]){
   const cell=make(info,"div","");make(cell,"strong",count(v));make(cell,"small",T(k))
 }
 btn(p,T(pack?"drill":"open"),()=>zoom(1),"btn main wide");
 if(!pack)btn(p,T("list"),()=>list("search","",0,g[0]),"btn wide");
 for(const [title,idx] of [["ahead",1],["after",0]]){
   const rows=related.filter(x=>x[idx]===S.chosen).sort((x,y)=>y[2]-x[2]);
   if(!rows.length)continue;
   make(p,"h3",T(title));const chips=make(p,"div","","chips");
   for(const pair of rows){
     const other=groups.find(x=>x[3]===pair[1-idx]);
     btn(chips,label(other)+" · "+count(pair[2]),()=>go({at:other[3]},true),"pill")
   }
 }
 if(!related.length)make(p,"p",T("unlinked"));
}
function moduleGraph(){
 layer.replaceChildren();
 const {rows,edges}=S.window, parts=new Map(),items=rows.slice(0,D.window);
 const pairs=edges.map(([a,b,k])=>[a,b,1,["needs","checks"].includes(k)]);
 const loc=positions(items.map(r=>r[0]),pairs,false);
 for(const r of items){
   const p=loc.get(r[0]),b=btn(layer,"",()=>select(r[0]),"node mini");
   b.title=r[0]+" · "+r[2];b.dataset.id=r[0];b.setAttribute("aria-pressed",String(r[0]===S.id));
   move(b,p,p.w*.79);b.style.width=Math.min(p.w*.79,220)+"px";
   const code=make(b,"span","","mono");make(code,"i","","dot"+(issue(r[3])?" issue":""));code.append(r[0]);
   make(b,"b",r[2]);parts.set(r[0],b)
 }
 connect(pairs,parts,S.id,false)
}
function pathGraph(){
 layer.replaceChildren();layer.style.height="auto";
 const cols=make(layer,"div","","cols"),parts=new Map(),pairs=[];
 for(const [title,cls,items] of [["direct","parent",S.parents],["current","active",[S.node]],["children","child",S.children]]){
   const col=make(cols,"div","","col");make(col,"small",T(title));
   if(!items.length)make(col,"small",T("none"));
   for(const [j,r] of items.slice(0,3).entries()){
     const b=btn(col,"",()=>cls==="active"?zoom(1):select(r[0]),"node "+cls);
     b.dataset.id=r[0];const key=cls==="active"?cls:cls+j;parts.set(key,b);
     if(cls!=="active")pairs.push([...(cls==="parent"?[key,"active"]:["active",key]),1,["needs","checks"].includes(r[6])]);
     make(b,"span",r[0],"mono");make(b,"b",r[2]);tag(b,r[3]);if(r[6])make(b,"div",T(r[6]),"meta")
   }
   if(items.length>3)btn(col,T("all"),()=>list(cls==="parent"?"parents":"children",S.id))
 }
 if(innerWidth>720)connect(pairs,parts,"active",false);else $("wires").replaceChildren()
}
function detail(p,full){
 const r=S.node;
 const top=make(p,"div","","bar");
 if(full)link(top,T("return"),{view:"focus"});
 make(top,"span",r[0],"mono");tag(top,r[3]);
 make(p,full?"h1":"h2",r[2]);make(p,"p",r[4]);
 if(r[0].startsWith("BP.")||r[0].startsWith("JOB."))make(p,"p",T(D.receipt?"reuse":"blueprint"),"meta");
 if(!full)link(p,T("inspect"),{view:"entry"},"btn main wide");
 make(p,"h3",T("provenance"));
 const actions=make(p,"div","","actions");
 btn(actions,T("up"),()=>list("up",r[0])).disabled=!S.parents.length;
 btn(actions,T("down"),()=>list("down",r[0])).disabled=!S.children.length;
 for(const [k,items] of [["parents",S.parents],["children",S.children]]){
    if(!items.length)continue;
    make(p,"h3",T(k));const chips=make(p,"div","",full?"":"chips");
    for(const n of items.slice(0,full?D.page:3)){
      if(full)link(chips,n[0]+" · "+T(n[6])+" · "+n[2],{view:"entry",id:n[0]},"entry");
      else btn(chips,T(n[6])+" · "+n[2],()=>select(n[0]),"pill")
    }
    if(items.length>(full?D.page:3))btn(chips,T("all")+" ›",()=>list(k,r[0]),"pill")
 }
 if(r[5]){
   make(p,"h3",T("source"));make(p,"div",r[5],"path mono");
   const options=make(p,"div","","actions");
   if(!D.imported&&D.hasSources&&(D.indexed||Object.hasOwn(D.sources,r[5])))btn(options,T("preview"),async()=>{
     $("file").textContent=r[5];$("code").textContent=await ask("source",r[5])||T("missing");$("dialog").showModal()
   });
   if(!D.indexed&&!D.imported&&/^verification\/[A-Za-z0-9_-]+\/[A-Za-z0-9_-]+\.[a-zA-Z0-9]+$/.test(r[5])&&!r[5].startsWith("verification/blueprint/")){
     const a=make(options,"a",T("report"),"btn");a.href="../"+r[5].split("/")[1]+"/index.html"
   }
 }
}
function showPath(path){
 const p=$("route");p.replaceChildren();p.hidden=!path||!path.ids||path.length<2;
 if(p.hidden)return;
 make(p,"small",T("short")+" · "+count(path.length-1)+" "+T("steps"));
 const chips=make(p,"div","","chips");
 for(const [j,id] of path.ids.entries()){
   if(j)make(chips,"span","→");
   btn(chips,id,()=>select(id,path,S.end),id===S.id?"btn main":"pill")
 }
 if(path.length>path.ids.length)make(chips,"span","…");
 btn(chips,T("close"),()=>showPath(null),"pill")
}
async function render(state){
 const token=++epoch;S=state;draw=null;
 if(S.view!=="entry")$("reader").replaceChildren();
 if(offline){S.view="overview";S.step=D.top.step;S.at=D.home}
 const v=S.view,ctx=$("context"),caption=$("caption");
 $("notice").hidden=true;bar();
 if(v==="overview"){
   const base=Math.floor(S.at/(D.fan*S.step))*D.fan*S.step;
   const tile=S.step===D.top.step?D.top:await ask("tile",S.step,base);
   if(token!==epoch)return;
   if(!tile?.groups.length)throw Error(T("error"));
   S.tile=tile;S.chosen=Math.floor(S.at/S.step)*S.step;
   const row=tile.groups.find(g=>g[3]===S.chosen);
   if(!row)throw Error(T("error"));
   S.group=row[0];$("focus").disabled=S.step>1;$("module").disabled=S.step>1
 }else if(v==="module"){
   const block=await ask("window",S.group,S.offset);
   if(token!==epoch)return;
   if(!block.rows.length)throw Error(T("error"));
   S.window=block;
   if(!block.rows.slice(0,D.window).some(r=>r[0]===S.id))S.id=block.rows[0][0]
 }else{
   const id=S.id;
   const [node,parents,children,path]=await Promise.all([ask("get",id),ask("parents",id),ask("children",id),
     S.start&&S.end?ask("route",S.start,0,S.end):Promise.resolve(S.path)]);
   if(token!==epoch)return;
   if(!node)throw Error(T("error"));
   const loc=await ask("locate",node[1]);if(token!==epoch)return;
   Object.assign(S,{node,parents,children,group:node[1],at:loc[0],step:1,path});
 }
 if(v==="entry"){
   const r=$("reader");r.replaceChildren();detail(r,true);document.title=S.node[2]+" · EngKit";window.scrollTo(0,0);return
 }
 showPath(v==="focus"?S.path:null);
 for(const p of [aside,ctx,caption,layer,$("wires")])p.replaceChildren();
 aside.scrollTop=0;
 if(v==="overview"){
   make(ctx,"span",T(S.step>1?"packs":"overview")+"  /  "+label(S.tile.groups.find(g=>g[3]===S.chosen)));
   make(ctx,"span",count(sum(S.tile.pairs))+" "+T("relations"));
   make(caption,"span",T(S.step>1?"choosePack":"choose"));
   if(S.tile.groups.some(g=>g[1]>180))make(caption,"span",T("sample"));
   if(S.tile.pairs.length>32)make(caption,"span",T("limit"));
   clusterPanel();draw=overviewGraph
 }else if(v==="module"){
   const rows=S.window.rows;
   make(ctx,"b",groupName(S.group)+"　/　"+(S.offset+1)+"–"+(S.offset+Math.min(rows.length,D.window)));
   page(ctx,S.offset,D.window,rows.length>D.window,i=>go({offset:i}));
   make(caption,"span",T("hint"));
   const p=make(aside,"div","","pad");make(p,"h2",groupName(S.group));btn(p,T("all"),()=>list("search","",0,S.group),"btn wide");
   for(const r of rows.slice(0,D.window))result(aside,r,()=>select(r[0]));draw=moduleGraph
 }else{
   make(ctx,"span",groupName(S.group)+"　/　"+S.id);make(caption,"span",T("follow"));
   detail(make(aside,"div","","pad"),false);draw=pathGraph
 }
 draw();
 if(offline){
   fail(Error(T("noIndex")));document.querySelectorAll("button:not(#lang),input").forEach(n=>n.disabled=true)
 }
 if(S.list||S.filters){const opts=S.list||S.filters;S.list=null;list(...opts)}
}
$("lang").onclick=()=>{lang=lang==="zh"?"en":"zh";history.replaceState({ek:depth},"",url(S));render(S)};
$("search").onsubmit=e=>{e.preventDefault();list("search",$("term").value.trim())};
$("close").onclick=()=>$("dialog").close();
$("overview").onclick=overview;
$("module").onclick=()=>S.view==="overview"?zoom(1):enterModule(S.at,S.group);
$("focus").onclick=async()=>{
 if(S.view==="overview"){
   const token=epoch,rows=await ask("window",S.group);
   if(token!==epoch||!rows.rows.length)return;
   return select(rows.rows.some(r=>r[0]===S.id)?S.id:rows.rows[0][0])
 }
 select(S.id)
};
$("out").onclick=()=>zoom(-1);$("in").onclick=()=>zoom(1);
$("back").onclick=back;$("issues").onclick=()=>list("search","",0,"",1);
$("home").onclick=()=>select(D.key);
document.onkeydown=e=>{
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();$("term").focus();$("term").select();return}
 if(e.target.tagName==="INPUT"||e.ctrlKey||e.metaKey||e.altKey||$("dialog").open)return;
 if(e.key==="+"||e.key==="=")zoom(1);
 if(e.key==="-"&&!$("out").disabled)zoom(-1);
 if(e.key==="Escape")back()
};
let lastZoom=0;
board.addEventListener("wheel",e=>{
 if(e.ctrlKey||e.metaKey||offline||!draw||Math.abs(e.deltaY)<8)return;
 if(e.deltaY>0&&$("out").disabled)return;
 e.preventDefault();
 if(performance.now()-lastZoom<360)return;
 lastZoom=performance.now();
 const g=e.target.closest("[data-at]"),n=e.target.closest(".mini");
 if(e.deltaY<0&&n)select(n.dataset.id);
 else zoom(e.deltaY<0?1:-1,g?Number(g.dataset.at):S.at)
},{passive:false});
let width=0;
new ResizeObserver(()=>{if(width!==board.clientWidth){width=board.clientWidth;if(draw&&width)draw()}}).observe(board);
window.onpopstate=()=>{
 depth=history.state?.ek||0;
 const preference=lang,state=decode();
 if(lang!==preference){
   lang=preference;
   const hash=new URLSearchParams(location.hash.slice(1));hash.set("lang",lang);
   history.replaceState({ek:depth},"","#"+hash)
 }
 render(state)
};
render(decode());
