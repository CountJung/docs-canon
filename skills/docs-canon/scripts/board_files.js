 // One in-memory tray. Opening a card transfers its selection exactly once.
 const purpose={reference:T("참고","Reference"),original:T("원본 화면","Original"),current:T("현재 화면","Current"),error:T("오류 증상","Error")};
 const tray=[], attached=[];
 let suggestFiles=true;
 function resetRecipients(){for(const row of attached)row.access={}}
 const trayBtn=btn(T("프로젝트 파일","Project files"),()=>toggleDrawer(false),"fileToggle");
 trayBtn.setAttribute("aria-expanded","false");
 $("search").before(trayBtn);
 const drawer=el("aside","","dc-drawer");drawer.id="projectFiles";drawer.hidden=true;
 drawer.setAttribute("aria-label",trayBtn.textContent);
 const frame=el("div","","dc-frame");
 $("lanes").before(frame);frame.append($("lanes"),drawer);
 let inCard=false,treeGeneration=0,drawerList,lastFocus,assetBox,drawGrants;
 const trayItems=()=>inCard?attached:tray;
 const allowedImage=n=>cfg?.vision[n.vendor]?.includes(n.model);
 const assigned=(row,spec)=>Object.fromEntries(spec.nodes.filter(n=>row.access[n.id]&&(!row.url||allowedImage(n)))
    .map(n=>[n.id,n.access==="edit"&&!row.url&&row.access[n.id]==="edit"?"edit":"read"]));
 function syncCount(){
  trayBtn.textContent=T("프로젝트 파일","Project files")+(tray.length?" ("+tray.length+")":"");
  if(!drawer.hidden)drawerList();
  if(box.open&&mode==="edit")drawGrants?.();
 }
 function hideDrawer(restore=true){
  treeGeneration++;drawer.hidden=true;drawer.replaceChildren();frame.append(drawer);
  trayBtn.setAttribute("aria-expanded","false");
  $("pickFiles")?.setAttribute("aria-expanded","false");
  if(restore)lastFocus?.focus();
 }
 function toggleDrawer(editing){
  if(!drawer.hidden){const same=editing===inCard;hideDrawer(false);if(same)return}
  inCard=editing;lastFocus=editing?$("pickFiles"):trayBtn;
  lastFocus.setAttribute("aria-expanded","true");
  if(inCard)box.append(drawer);
  drawer.hidden=false;
  const items=trayItems();
  const handle=el("div","","dc-handle");
  handle.tabIndex=0;handle.role="separator";handle.setAttribute("aria-orientation","vertical");
  handle.setAttribute("aria-label",T("탐색기 너비","Explorer width"));
  function resize(width){
   const value=Math.min(600,Math.max(285,width));
   drawer.style.setProperty("--files",value+"px");
   handle.setAttribute("aria-valuenow",String(value));
   try{localStorage.setItem("docs-width",String(value))}catch{}
  }
  handle.setAttribute("aria-valuemin","285");handle.setAttribute("aria-valuemax","600");
  try{resize(Number(localStorage.getItem("docs-width"))||355)}catch{}
  handle.onpointerdown=e=>handle.setPointerCapture(e.pointerId);
  handle.onpointermove=e=>{if(handle.hasPointerCapture(e.pointerId))resize(drawer.getBoundingClientRect().right-e.clientX)};
  handle.onkeydown=e=>{if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();resize(drawer.offsetWidth+(e.key==="ArrowLeft"?20:-20))}};
  const heading=el("div","","row"),close=btn(T("접기","Close"),()=>hideDrawer(),"fileClose");
  heading.append(el("h3",T("프로젝트 파일","Project files")),el("span","","space"),close);
  const query=el("input");query.type="search";query.id="fileQuery";query.placeholder=T("파일명 또는 경로 검색","Find by name or path");
  query.setAttribute("aria-label",query.placeholder);
  const tree=el("div","","dc-tree"),detailPane=el("div","","dc-preview"),listPane=el("div","","dc-list"),message=el("small");
  message.setAttribute("role","status");
  drawer.append(handle,heading,query,tree,detailPane,message,listPane);
  drawer.onkeydown=e=>{if(e.key==="Escape"){e.preventDefault();e.stopPropagation();hideDrawer()}};
  if(!linked()){message.textContent=explain("link");close.focus();return}
  function checked(){
   for(const cb of tree.querySelectorAll("input"))cb.checked=items.some(x=>x.name===cb.value);
  }
  function choose(name,add){
   const i=items.findIndex(x=>x.name===name);
   if(add&&i<0){
    if(items.filter(x=>!x.url).length>=12){message.textContent=explain("size");checked();return}
    items.push({name,access:{}});
   }else if(!add&&i>=0)items.splice(i,1);
   syncCount();
  }
  let previewId=0;
  async function peek(name){
   const id=++previewId;
   detailPane.textContent=T("읽는 중…","Reading…");
   try{
    const result=await api("read",{name});
    if(id!==previewId)return;
    const b=btn(T("닫기","Close"),()=>{detailPane.replaceChildren()});
    detailPane.replaceChildren(b,el("strong",name),el("pre",result.text||T("빈 파일","Empty file")));
   }catch(e){if(id===previewId)detailPane.textContent=explain(e.message)}
  }
  async function browse(dest,folder,filter,token,offset=0){
   const info=el("small",T("불러오는 중…","Loading…"));
   dest.append(info);
   try{
    const r=await api("browse",{folder,query:filter,offset});
    if(token!==treeGeneration||!dest.isConnected)return;
    info.remove();
    if(!r.items.length)dest.append(el("small",T("표시할 항목 없음","No eligible entries")));
    for(const item of r.items){
     const path=item.name,title=filter?path:path.split("/").pop();
     const row=el("div","","dc-entry");
     dest.append(row);
     if(item.folder){
      const branch=el("div","","dc-branch");branch.hidden=true;
      const b=btn("▸  "+title,()=>{
       branch.hidden=!branch.hidden;b.setAttribute("aria-expanded",String(!branch.hidden));
       b.textContent=(branch.hidden?"▸  ":"▾  ")+title;
       if(!branch.hidden&&!branch.hasChildNodes())browse(branch,path,"",token);
      });
      b.setAttribute("aria-expanded","false");row.append(b);dest.append(branch);
     }else{
      const cb=el("input");cb.type="checkbox";cb.value=path;cb.setAttribute("aria-label",path);
      cb.onchange=()=>choose(path,cb.checked);
      const b=btn(title,()=>peek(path));b.title=path;b.draggable=true;
      b.ondragstart=e=>e.dataTransfer.setData("application/x-board-file",path);
      row.append(cb,b);
     }
    }
    if(r.more){const more=btn(T("더 보기","More"),()=>{more.remove();browse(dest,folder,filter,token,offset+120)});dest.append(more)}
    if(r.limited)dest.append(el("small",T("검사 범위 초과 · 하위 폴더에서 확인하세요.","Search limited. Browse a subfolder.")));
    checked();
   }catch(e){info.textContent=explain(e.message)}
  }
  const footer=el("div","","dc-actions");
  const add=btn(T("스크린샷 추가","Add screenshot"),()=>picker.click(),"fileImage");
  const picker=imageInput(items,message);
  footer.append(add,picker);
  if(inCard)footer.append(btn(T("단계별로 지정","Assign to steps"),()=>{hideDrawer();assetBox.scrollIntoView({block:"nearest"})},"fileAssign","primary"));
  else footer.append(el("small",T("선택한 자료는 카드의 ‘협업 지시’에서 받을 단계를 지정하세요.","Open a card and choose Assign workflow to set recipients.")));
  drawer.append(footer);
  drawerList=()=>{
   listPane.replaceChildren(el("strong",T("선택 ","Selected ")+items.length));
   for(const x of items){
    const row=el("div","","dc-entry");
    row.append(el("span",x.name),btn(T("삭제","Remove"),()=>{items.splice(items.indexOf(x),1);syncCount()}));
    listPane.append(row);
   }
   checked();
  };
  let wait;
  query.oninput=()=>{
   clearTimeout(wait);const token=++treeGeneration;
   tree.replaceChildren();detailPane.replaceChildren();previewId++;
   wait=setTimeout(()=>{if(token===treeGeneration)browse(tree,"",query.value.trim(),token)},250);
  };
  bindDrop(drawer,items,message,name=>choose(name,true));
  drawerList();browse(tree,"","",++treeGeneration);query.focus();
 }
 function imageInput(items,notice){
  const i=el("input");i.type="file";i.accept="image/png,image/jpeg";i.multiple=true;i.hidden=true;
  i.onchange=()=>{addImages([...i.files],items,notice);i.value=""};return i;
 }
 function bindDrop(dest,items,notice,onFile){
  dest.ondragover=e=>{e.preventDefault();e.dataTransfer.dropEffect="copy"};
  dest.ondrop=e=>{
   e.preventDefault();const path=e.dataTransfer.getData("application/x-board-file");
   if(path&&onFile)onFile(path);
   else addImages([...e.dataTransfer.files],items,notice);
  };
 }
 document.addEventListener("paste",e=>{
  if(locked||!e.clipboardData?.files.length||document.querySelector(".dc-image-edit[open]"))return;
  const inDrawer=!drawer.hidden&&drawer.contains(e.target);
  if(inDrawer||box.open&&mode==="edit"&&box.contains(e.target)){
   e.preventDefault();
   addImages([...e.clipboardData.files],inDrawer?trayItems():attached,inDrawer?drawer.querySelector("[role=status]"):msg);
  }
 });
 async function addImages(files,items,notice){
  const originalCard=card,opening=seq;
  for(const file of files){
   try{
    if(!["image/png","image/jpeg"].includes(file.type)||file.size>2*1024*1024)throw Error("image");
    const url=await new Promise((resolve,reject)=>{
     const reader=new FileReader();reader.onerror=()=>reject(Error("image"));reader.onload=()=>resolve(reader.result);reader.readAsDataURL(file);
    });
    if(items.some(x=>x.url===url))throw Error("duplicate");
    if(items.filter(x=>x.url).length>=4||items.reduce((n,x)=>n+(x.bytes||0),file.size)>5*1024*1024)throw Error("size");
    if(locked||items===attached&&(!box.open||mode!=="edit"||originalCard!==card||opening!==seq))return;
    items.push({url,bytes:file.size,name:file.name||"Screenshot",purpose:"reference",access:{}});
    syncCount();
   }catch(e){notice.textContent=explain(e.message)}
  }
 }

 function thumb(row){
  const img=el("img");img.src=row.url;img.alt=row.name;img.className="dc-thumb";return img;
 }
 function redact(row){
  const prior=document.querySelector(".dc-image-edit[open]");
  if(prior){raiseWindow(prior,true);return}
  const dialog=el("dialog","","dc-image-edit"),canvas=el("canvas"),rect=el("div","","dc-selection"),stage=el("div","","dc-canvas");
  const context=canvas.getContext("2d"),img=thumb(row);
  let start,area;
  const crop=btn(T("선택 영역 자르기","Crop to selection"),()=>{
   const pixels=context.getImageData(...area);
   canvas.width=pixels.width;canvas.height=pixels.height;context.putImageData(pixels,0,0);reset();
  });
  const cover=btn(T("검게 가리기","Black out"),()=>{context.fillStyle="#111";context.fillRect(...area);reset()});
  const save=btn(T("적용","Apply"),()=>{
   const url=canvas.toDataURL("image/png");
   if(url.length>2796226){note.textContent=explain("image");return}
   row.url=url;row.bytes=Math.ceil((url.length-22)*.75);dialog.close();syncCount();
  },"","primary");
  function reset(){rect.hidden=true;start=area=null;crop.disabled=cover.disabled=true}
  function point(e){
   const b=canvas.getBoundingClientRect();
   return [Math.round(Math.min(1,Math.max(0,(e.clientX-b.left)/b.width))*canvas.width),
           Math.round(Math.min(1,Math.max(0,(e.clientY-b.top)/b.height))*canvas.height)];
  }
  canvas.onpointerdown=e=>{reset();canvas.setPointerCapture(e.pointerId);start=point(e)};
  canvas.onpointermove=e=>{
   if(!start||!canvas.hasPointerCapture(e.pointerId))return;
   const [x,y]=point(e),[u,v]=start;
   area=[Math.min(x,u),Math.min(y,v),Math.abs(x-u),Math.abs(y-v)];
   for(const [i,k] of ["left","top","width","height"].entries())rect.style[k]=(100*area[i]/(i%2?canvas.height:canvas.width))+"%";
   rect.hidden=false;crop.disabled=cover.disabled=!(area[2]&&area[3]);
  };
  const title=el("strong",T("이미지 편집","Edit image"));
  const note=el("p",T("드래그로 범위를 지정하고 자르거나 가리세요.","Drag over a region to crop or redact."));
  const bar=el("div","","row");
  bar.append(crop,cover,btn(T("취소","Cancel"),()=>dialog.close()),save);stage.append(canvas,rect);dialog.append(title,note,stage,bar);
  reset();save.disabled=true;
  img.onload=()=>{
   if(img.naturalWidth*img.naturalHeight>16777216){note.textContent=explain("image");return}
   canvas.width=img.naturalWidth;canvas.height=img.naturalHeight;context.drawImage(img,0,0);save.disabled=false;
  };
  dialog.onclose=()=>{dialog.remove();if($("fPreview"))$("fPreview").disabled=!!document.querySelector(".dc-image-edit[open]")};
  dialog.setAttribute("aria-label",T("이미지 편집","Edit image"));
  document.body.append(dialog);showWindow(dialog,title,T("이미지 편집","Edit image"));
  if($("fPreview"))$("fPreview").disabled=true;
 }
 function paintMaterials(spec){
  assetBox=panel(T("파일 · 스크린샷","Files and screenshots"));assetBox.id="materials";
  assetBox.append(el("p",T("파일 지정은 선택 사항입니다. 수정 대상을 비우면 지시문에 맞는 후보를 찾습니다. 직접 지정한 읽기 권한은 유지됩니다. 공유 전에 목록을 조정할 수 있습니다.","Files are optional. With no edit targets, preview suggests files from the task. Your read-only choices stay read-only. Adjust the list before sharing."),"muted"));
  const suggest=el("input");suggest.id="suggestFiles";suggest.type="checkbox";suggest.checked=suggestFiles;
  suggest.onchange=()=>suggestFiles=suggest.checked;
  const auto=el("label","","f-check");
  auto.append(suggest,el("span",T("수정 대상이 없을 때 관련 파일 자동 선택","Suggest related files when no edit targets are assigned")));assetBox.append(auto);
  const bar=el("div","","f-compact"),picker=imageInput(attached,msg);
  const choose=btn(T("프로젝트 파일","Project files"),()=>toggleDrawer(true),"pickFiles");choose.setAttribute("aria-expanded","false");
  bar.append(choose,picker,btn(T("이미지 추가","Add image"),()=>picker.click(),"imagePick"));
  if(navigator.mediaDevices?.getDisplayMedia){
   const screen=btn(T("화면 캡처","Capture screen"),async()=>{
    let stream;const opening=seq;
    try{
     stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
     const v=el("video");v.muted=true;v.srcObject=stream;await v.play();
     const canvas=el("canvas");canvas.width=v.videoWidth;canvas.height=v.videoHeight;
     canvas.getContext("2d").drawImage(v,0,0);
     const blob=await new Promise(done=>canvas.toBlob(done));
     if(blob&&opening===seq&&box.open&&mode==="edit")addImages([new File([blob],"Screenshot.png",{type:blob.type})],attached,msg);
    }catch{showMsg(T("캡처가 취소되었거나 지원되지 않습니다.","Capture cancelled or unavailable."))}
    finally{stream?.getTracks().forEach(x=>x.stop())}
   });
   bar.append(screen);
   assetBox.append(el("small",T("화면 캡처를 누르면 브라우저가 공유할 화면을 묻습니다. 취소하고 이미지를 붙여넣어도 됩니다.","Capture asks you to choose a screen. You can cancel and paste an image instead.")));
  }
  const path=el("input");path.placeholder=T("기존 폴더의 상대 경로 · 새 파일 가능","Relative path · new files allowed");path.id="newPath";path.maxLength=240;
  path.setAttribute("aria-label",path.placeholder);
  const addPath=name=>{
   if(!name||attached.some(x=>x.name===name&&!x.url))return;
   if(attached.filter(x=>!x.url).length>=12){showMsg(explain("size"),true);return}
   attached.push({name,access:{}});path.value="";syncCount();
  };
  const entry=el("div","","dc-entry");
  entry.append(path,btn(T("경로 추가","Add path"),()=>addPath(path.value.trim().replaceAll("\\","/")),"addPath"));
  const slots=el("div");slots.id="grants";
  assetBox.append(bar,entry,el("small",T("PNG·JPEG 붙여넣기/드롭 · 최대 4장, 각 2 MiB, 합계 5 MiB. 새 파일은 수정할 작업자를 지정하세요.","Paste or drop PNG/JPEG · up to 4, 2 MiB each, 5 MiB total. New files need an editor.")),slots);
  bindDrop(assetBox,attached,msg,addPath);
  function syncSuggestion(){
   suggest.disabled=attached.some(r=>!r.url&&Object.values(assigned(r,spec)).includes("edit"));
   suggest.checked=suggestFiles&&!suggest.disabled;
  }
  drawGrants=()=>{
   syncSuggestion();slots.replaceChildren();
   attached.forEach((row,i)=>{
    const box=el("section","","f-unit"),head=el("div","","dc-entry");
    if(row.url){
     const b=btn("",()=>redact(row));b.title=T("확대·자르기·가리기","Zoom, crop or redact");b.append(thumb(row));head.append(b);
     const type=select(purpose,row.purpose,v=>row.purpose=v);
     type.setAttribute("aria-label",T("이미지 용도","Image purpose"));head.append(type);
    }
    head.append(el("strong",row.name),btn(T("제거","Remove"),()=>{attached.splice(i,1);syncCount()}));
    const grid=el("div","","dc-rights");
    row.access=assigned(row,spec);
    spec.nodes.forEach((n,j)=>{
     const opts={"":T("공유 안 함","Do not share"),read:T("읽기","Read")};
     if(n.access==="edit"&&!row.url)opts.edit=T("수정","Edit");
     const ok=!row.url||allowedImage(n);
     const sel=select(ok?opts:{"":T("이미지 미지원","Images unavailable")},row.access[n.id]||"",value=>{row.access[n.id]=value;syncSuggestion()});
     sel.disabled=!ok;sel.dataset.recipient=n.id;
     if(!ok)sel.title=T("이 연결은 텍스트 입력만 지원합니다.","This connection supports text input only.");
     grid.append(field((j+1)+" · "+(n.role||labels[n.kind])+" / "+names.get(n.vendor),sel));
    });
    box.append(head,grid);
   if(row.url&&spec.nodes.some(n=>!allowedImage(n)))box.append(el("small",T("이미지 미지원 단계는 텍스트만 받을 수 있습니다.","Steps without image support accept text only.")));
   slots.append(box);
   });
  };
 }
 async function materials(spec,snapshot){
  const files=[],images=[];
  for(const row of snapshot){
   const access=assigned(row,spec);
   if(!Object.keys(access).length)throw Error("scope");
   if(row.url){
    const {token}=await api("upload",{data:row.url});
    images.push({token,purpose:row.purpose,nodes:Object.keys(access)});
   }else files.push({name:row.name,edit:Object.values(access).includes("edit"),access});
  }
  return {files,images,auto:suggestFiles&&!files.some(f=>f.edit)};
 }
