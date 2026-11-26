const $ = (id) => document.getElementById(id);
let currentDoc = null, activeView = "chat", quizData = [], quizAnswers = {};
const showToast = (msg) => { const t=$("toast"); t.textContent=msg; t.classList.add("show"); setTimeout(()=>t.classList.remove("show"),2800); };
const loading = (show, text="Working on it...") => { $("loadingText").textContent=text; $("loading").classList.toggle("hidden",!show); };
async function api(url, options={}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(()=>({error:"Unexpected server response"}));
  if(!res.ok) throw new Error(data.error || "Something went wrong");
  return data;
}
function setView(view) {
  activeView=view;
  document.querySelectorAll(".nav-item,.tool-tab").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
  ["chat","notes","quiz"].forEach(v=>$(`${v}View`).classList.toggle("hidden",v!==view));
  $("crumb").textContent = view==="chat"?"Overview":view==="notes"?"AI Study Notes":"Practice Quiz";
}
document.querySelectorAll("[data-view]").forEach(b=>b.addEventListener("click",()=>setView(b.dataset.view)));
function setDocument(doc) {
  currentDoc=doc;
  $("welcome").classList.toggle("hidden",!!doc);
  $("workspace").classList.toggle("hidden",!doc);
  $("libraryEmpty").classList.toggle("hidden",!!doc);
  $("docMini").classList.toggle("hidden",!doc);
  if(doc){
    $("documentTitle").textContent=doc.filename;
    $("documentMeta").textContent=`${doc.pages} pages · ${Number(doc.characters).toLocaleString()} characters extracted`;
    $("miniName").textContent=doc.filename;
    $("miniMeta").textContent=`${doc.pages} pages`;
    $("pageStat").textContent=doc.pages;
    $("charStat").textContent=Number(doc.characters).toLocaleString();
    setView("chat");
    $("chatMessages").innerHTML=`<div class="assistant-message"><div class="bot-avatar">✦</div><div class="bubble"><b>Your PDF is ready!</b><p>I've extracted the text. Ask a question or choose a study tool to begin.</p><div class="suggestions"><button class="suggestion">Summarize this document</button><button class="suggestion">What are the key concepts?</button><button class="suggestion">Explain the main topic simply</button></div></div></div>`;
    bindSuggestions();
  }
}
function bindSuggestions(){
  document.querySelectorAll(".suggestion").forEach(b=>b.onclick=()=>{const q=b.textContent.includes("Summarize")?"Give me a concise summary of this document.":b.textContent.includes("key")?"What are the key concepts in this document?":"Explain the main topic in simple words."; $("questionInput").value=q; $("chatForm").requestSubmit();});
}
async function checkHealth(){
  try{const d=await api("/api/health");$("aiStatus").textContent=d.ai_enabled?`Groq AI ready · ${d.model}`:"Add Groq API key in .env";}
  catch{$("aiStatus").textContent="Server unavailable";}
}
function chooseFile(){ $("fileInput").click(); }
$("browseBtn").onclick=chooseFile; $("replaceBtn").onclick=chooseFile;
$("dropZone").onclick=(e)=>{if(e.target.id!=="browseBtn")chooseFile();};
$("fileInput").addEventListener("change",e=>{if(e.target.files[0])uploadFile(e.target.files[0]);});
["dragenter","dragover"].forEach(ev=>$("dropZone").addEventListener(ev,e=>{e.preventDefault();$("dropZone").classList.add("dragover");}));
["dragleave","drop"].forEach(ev=>$("dropZone").addEventListener(ev,e=>{e.preventDefault();$("dropZone").classList.remove("dragover");}));
$("dropZone").addEventListener("drop",e=>{const f=e.dataTransfer.files[0];if(f)uploadFile(f);});
async function uploadFile(file){
  if(!file.name.toLowerCase().endsWith(".pdf"))return showToast("Please choose a PDF file.");
  const form=new FormData();form.append("file",file);loading(true,"Reading and indexing your PDF...");
  try{const d=await api("/api/upload",{method:"POST",body:form});setDocument(d.document);showToast("PDF uploaded successfully.");}
  catch(e){showToast(e.message);}
  finally{loading(false);$("fileInput").value="";}
}
$("chatForm").addEventListener("submit",async e=>{
  e.preventDefault();const question=$("questionInput").value.trim();if(!question)return;
  $("questionInput").value="";appendMessage("user",question);const pending=appendMessage("assistant","Thinking through your PDF...");
  $("chatForm").querySelector("button").disabled=true;
  try{const d=await api("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question})});pending.querySelector(".bubble").textContent=d.answer+(d.sources?.length?"\n\nSources: "+[...new Set(d.sources.map(x=>"Page "+x.page))].join(", "):"");pending.querySelector(".bubble").classList.add("answer-text");}
  catch(err){pending.querySelector(".bubble").textContent=err.message;}
  finally{$("chatForm").querySelector("button").disabled=false;$("chatMessages").scrollTop=$("chatMessages").scrollHeight;}
});
function appendMessage(role,text){
  const wrap=document.createElement("div");wrap.className=role==="user"?"user-message":"assistant-message";
  if(role==="assistant"){const av=document.createElement("div");av.className="bot-avatar";av.textContent="✦";wrap.appendChild(av);}
  const bubble=document.createElement("div");bubble.className=role==="user"?"bubble user-bubble":"bubble";bubble.textContent=text;wrap.appendChild(bubble);
  $("chatMessages").appendChild(wrap);$("chatMessages").scrollTop=$("chatMessages").scrollHeight;return wrap;
}
$("questionInput").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();$("chatForm").requestSubmit();}});
$("generateNotes").onclick=async()=>{
  const btn=$("generateNotes");btn.disabled=true;btn.textContent="Generating...";
  $("notesResult").innerHTML='<div class="empty-state"><div class="loader" style="margin:auto"></div><p>Creating your study notes...</p></div>';
  try{const d=await api("/api/summary",{method:"POST"});$("notesResult").innerHTML="";const pre=document.createElement("div");pre.className="markdown-result";pre.textContent=d.summary;$("notesResult").appendChild(pre);}
  catch(e){$("notesResult").textContent=e.message;}
  finally{btn.disabled=false;btn.textContent="✧ Generate notes";}
};
$("generateQuiz").onclick=async()=>{
  const btn=$("generateQuiz");btn.disabled=true;btn.textContent="Building...";
  $("quizResult").innerHTML='<div class="empty-state"><div class="loader" style="margin:auto"></div><p>Preparing questions from your PDF...</p></div>';
  try{const d=await api("/api/quiz",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({count:$("quizCount").value})});quizData=d.questions;quizAnswers={};renderQuiz();}
  catch(e){$("quizResult").textContent=e.message;}
  finally{btn.disabled=false;btn.textContent="⌁ Generate quiz";}
};
function renderQuiz(){
  const root=$("quizResult");root.innerHTML="";
  const title=document.createElement("div");title.className="quiz-score";title.textContent=`${quizData.length} questions · Let's practice`;root.appendChild(title);
  quizData.forEach((q,i)=>{
    const card=document.createElement("div");card.className="quiz-question";
    const h=document.createElement("h4");h.textContent=`${i+1}. ${q.question}`;card.appendChild(h);
    q.options.forEach((opt,j)=>{
      const b=document.createElement("button");b.className="quiz-option";b.textContent=`${String.fromCharCode(65+j)}. ${opt}`;
      b.onclick=()=>{if(quizAnswers[i]!==undefined)return;quizAnswers[i]=j;b.classList.add("selected");};
      card.appendChild(b);
    });
    root.appendChild(card);
  });
  const submit=document.createElement("button");submit.className="primary-btn";submit.textContent="Check my answers";submit.style.marginTop="20px";submit.onclick=gradeQuiz;root.appendChild(submit);
}
function gradeQuiz(){
  let score=0;
  document.querySelectorAll(".quiz-question").forEach((card,i)=>{
    const q=quizData[i],buttons=card.querySelectorAll(".quiz-option"),selected=quizAnswers[i];
    buttons.forEach((b,j)=>{b.disabled=true;if(j===q.answer)b.classList.add("correct");else if(j===selected)b.classList.add("wrong");});
    if(selected===q.answer)score++;
    const exp=document.createElement("div");exp.className="quiz-explanation";exp.textContent=`${selected===q.answer?"✓ Nice!":"Correct answer: "+q.options[q.answer]+". "} ${q.explanation||""}`;card.appendChild(exp);
  });
  const old=document.querySelector("#quizResult .quiz-score");old.textContent=`Your score: ${score} / ${quizData.length}`;
  document.querySelector("#quizResult > button").remove();
}
$("deleteDoc").onclick=async()=>{
  if(!confirm("Delete this PDF and its chat history?"))return;
  try{await api("/api/delete",{method:"POST"});setDocument(null);showToast("Document deleted.");}
  catch(e){showToast(e.message);}
};
$("themeBtn").onclick=()=>document.body.classList.toggle("light");
async function restoreDocument(){
  try{const d=await api("/api/document");if(d.document){setDocument(d.document);const h=await api("/api/history");if(h.messages?.length){$("chatMessages").innerHTML="";h.messages.forEach(m=>appendMessage(m.role,m.content));}}}
  catch{}
}
checkHealth();restoreDocument();bindSuggestions();
