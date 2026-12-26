/* Pembuat kuis (bundle): pilihan ganda, isian singkat, esai, teks. */
(function(){
var D=JSON.parse(document.getElementById('data').textContent),doc=D.doc,items=doc.data.items,eds={},introEd=null,edEd=null;
var LABEL={MULTIPLE_CHOICE:'Pilihan ganda',SHORT_ANSWER:'Isian singkat',ESSAY:'Esai (dinilai manual)',STATEMENT:'Teks / bacaan'};
function uid(){return Math.random().toString(36).slice(2,8)}
function collect(){items.forEach(function(it){if(eds[it.id])it.html=eds[it.id].getContent()})}
var saver=makeSaver(document.getElementById('ss'),async function(){collect();
  var d=await api('/api/docs/'+doc.id,{title:title.value,data:{intro:introEd?introEd.getContent():doc.data.intro,items:items,editorial:edEd?edEd.getContent():doc.data.editorial}},'PUT');
  if(d.ok)showErrs(d.errors);return d});
function showErrs(e){callout(document.getElementById('errs'),'warn',e&&e.length?'Belum siap diterbitkan:':'',e)}
showErrs(D.errors);
title.addEventListener('input',function(){saver()});
function num(v,def){var n=parseFloat(v);return isNaN(n)?def:n}
function itemHtml(it,i){
 var h='<div class="qitem" data-id="'+it.id+'"><header><span class="num">'+(it.type==='STATEMENT'?'Teks':'No. '+qno(i))+'</span><span class="tag">'+LABEL[it.type]+'</span><span class="grow"></span>'
  +'<button class="btn small ghost" data-a="up" title="Naik">&uarr;</button><button class="btn small ghost" data-a="down" title="Turun">&darr;</button><button class="btn small ghost" data-a="dup" title="Duplikat">Salin</button><button class="btn small danger" data-a="del">Hapus</button></header><div class="body">'
  +'<label>'+(it.type==='STATEMENT'?'Isi teks':'Pertanyaan')+'</label><textarea id="ed-'+it.id+'">'+esc(it.html)+'</textarea>';
 if(it.type==='MULTIPLE_CHOICE'){
  h+='<h4>Pilihan jawaban <span class="hint">(centang yang benar)</span></h4>';
  it.choices.forEach(function(c,j){h+='<div class="choice"><label class="radio" style="margin:0"><input type="checkbox" data-f="correct" data-j="'+j+'" '+(c.correct?'checked':'')+'></label><b style="padding-top:7px">'+String.fromCharCode(65+j)+'.</b>'
    +'<input type="text" data-f="chtml" data-j="'+j+'" value="'+esc(c.html)+'" placeholder="Teks pilihan (boleh HTML sederhana / rumus $x^2$)"><button class="btn small ghost" data-a="delch" data-j="'+j+'">&times;</button></div>'});
  h+='<button class="btn small" data-a="addch">+ Pilihan</button><div class="row mt"><label>Skor benar<input type="number" step="any" data-f="score" value="'+it.score+'"></label><label>Penalti salah<input type="number" step="any" data-f="penalty" value="'+it.penalty+'"></label></div>';
 }else if(it.type==='SHORT_ANSWER'){
  h+='<div class="row mt"><label>Jawaban benar <span class="hint">(satu per baris; salah satu cocok = benar)</span><textarea data-f="answers" style="min-height:70px">'+esc((it.answers||[]).join('\n'))+'</textarea></label>'
   +'<div><label>Skor benar<input type="number" step="any" data-f="score" value="'+it.score+'"></label><label style="margin-top:10px">Penalti salah<input type="number" step="any" data-f="penalty" value="'+it.penalty+'"></label>'
   +'<label style="font-weight:400;margin-top:10px"><input type="checkbox" data-f="ignore_case" '+(it.ignore_case!==false?'checked':'')+'> abaikan huruf besar/kecil</label></div></div>'
   +'<details class="mt" '+((it.regex||'').trim()?'open':'')+'><summary class="hint" style="cursor:pointer">Lanjutan: regex penilaian</summary><div class="field mt"><input type="text" data-f="regex" value="'+esc(it.regex||'')+'" placeholder="mis. (?i)\\s*(7|tujuh)\\s*"><div class="hint">Jika diisi, regex Java ini dipakai sebagai pengganti daftar jawaban (jawaban harus cocok PENUH). Terisi otomatis untuk kuis yang ditarik dari Judgels.</div></div></details>';
 }else if(it.type==='ESSAY'){
  h+='<div class="row mt"><label>Skor maksimum<input type="number" step="any" data-f="score" value="'+it.score+'"></label><div class="hint" style="padding-bottom:8px">Esai tidak dinilai otomatis. Nilai manual lewat tab <a href="/monitor">Monitor</a>.</div></div>';
 }
 return h+'</div></div>';
}
function qno(i){var n=0;for(var k=0;k<=i;k++)if(items[k].type!=='STATEMENT')n++;return n}
function render(){
  collect();Object.keys(eds).forEach(function(k){try{eds[k].remove()}catch(e){}});eds={};
  var box=document.getElementById('items');
  box.innerHTML=items.length?items.map(itemHtml).join(''):'<div class="card empty"><h3>Belum ada butir</h3><p>Tambahkan pilihan ganda, isian singkat, atau esai lewat tombol di bawah.</p></div>';
  items.forEach(function(it){mountEditor('#ed-'+it.id,{owner:doc.id,height:210,compact:true,onChange:function(){saver()},onReady:function(e){eds[it.id]=e}})});
}
function find(el){var q=el.closest('.qitem');return q?items.findIndex(function(x){return x.id===q.dataset.id}):-1}
var root=document.getElementById('items');
root.addEventListener('input',function(e){var t=e.target,i=find(t);if(i<0||!t.dataset.f)return;var it=items[i],f=t.dataset.f;
  if(f==='chtml')it.choices[+t.dataset.j].html=t.value;
  else if(f==='correct')it.choices[+t.dataset.j].correct=t.checked;
  else if(f==='answers')it.answers=t.value.split('\n');
  else if(f==='regex')it.regex=t.value;
  else if(f==='ignore_case')it.ignore_case=t.checked;
  else if(f==='score'||f==='penalty')it[f]=num(t.value,0);
  saver()});
root.addEventListener('click',function(e){var b=e.target.closest('[data-a]');if(!b)return;var i=find(b),a=b.dataset.a;if(i<0)return;
  if(a==='del'){if(!confirm('Hapus butir ini?'))return;items.splice(i,1)}
  else if(a==='up'&&i>0){collect();var x=items[i];items[i]=items[i-1];items[i-1]=x}
  else if(a==='down'&&i<items.length-1){collect();var y=items[i];items[i]=items[i+1];items[i+1]=y}
  else if(a==='dup'){collect();var c=JSON.parse(JSON.stringify(items[i]));c.id=uid();items.splice(i+1,0,c)}
  else if(a==='addch'){items[i].choices.push({alias:'',html:'',correct:false})}
  else if(a==='delch'){items[i].choices.splice(+b.dataset.j,1)}
  render();saver()});
document.querySelectorAll('[data-add]').forEach(function(b){b.onclick=function(){collect();var t=b.dataset.add;
  var it={id:uid(),type:t,html:'',score:t==='MULTIPLE_CHOICE'?4:t==='ESSAY'?5:t==='SHORT_ANSWER'?2:0,penalty:t==='MULTIPLE_CHOICE'?-1:0,meta:''};
  if(t==='MULTIPLE_CHOICE')it.choices=[{alias:'a',html:'',correct:true},{alias:'b',html:'',correct:false},{alias:'c',html:'',correct:false},{alias:'d',html:'',correct:false}];
  if(t==='SHORT_ANSWER'){it.answers=[''];it.ignore_case=true}
  items.push(it);render();saver();setTimeout(function(){window.scrollTo({top:document.body.scrollHeight,behavior:'smooth'})},200)}});
render();
mountEditor('#intro',{owner:doc.id,height:180,compact:true,onChange:function(){saver()},onReady:function(e){introEd=e}});
mountEditor('#editorial',{owner:doc.id,height:280,onChange:function(){saver()},onReady:function(e){edEd=e}});
document.getElementById('pvall').onclick=function(){collect();
  var h=(introEd?introEd.getContent():'');items.forEach(function(it,i){h+='<div class="highlight" style="background:transparent;border:1px solid #9aa7b4;border-radius:6px"><b>'+(it.type==='STATEMENT'?'':'Soal '+qno(i))+'</b>'+it.html;
   if(it.type==='MULTIPLE_CHOICE')h+='<ol type="A">'+it.choices.map(function(c){return '<li>'+c.html+(c.correct?' &#10003;':'')+'</li>'}).join('')+'</ol>';
   if(it.type==='SHORT_ANSWER')h+='<p><i>Jawaban: '+esc((it.answers||[]).join(' / '))+'</i></p>';
   if(it.type==='ESSAY')h+='<p><i>(esai, skor maks '+it.score+')</i></p>';h+='</div>'});
  previewJudgels(title.value,h)};
del.onclick=async function(){if(!confirm('Hapus kuis ini?'))return;await api('/api/docs/'+doc.id,undefined,'DELETE');location.href='/quizzes'};
pub.onclick=async function(){await saver.now();pubbox.style.display='block';publishDoc('quiz',doc.id,pub,log,bar,false,function(j){if(j.state==='done'){stat.className='tag ok';stat.textContent='Terbit'}})};
})();
