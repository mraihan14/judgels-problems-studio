/* Monitor kontes: statistik, scoreboard, dan penilaian esai manual. */
(function(){
var active='1',cur='',tab='sb',timer=null,last=null,filt={p:'',pending:true,q:''};
var msg=document.getElementById('msg'),out=document.getElementById('out'),csel=document.getElementById('csel'),mt=document.getElementById('mtabs');
function style(s){return {BUNDLE:'Bundle (kuis)',ICPC:'ICPC',IOI:'IOI',GCJ:'GCJ',TROC:'TROC'}[s]||s||'-'}
function r2(v){return v==null?'-':Math.round(v*100)/100}
async function loadContests(){
  var d=await api('/api/monitor/contests?active='+active);
  if(!d.ok){callout(msg,'err','Tidak bisa memuat daftar kontes',d.errors);csel.innerHTML='<option value="">-</option>';return}
  callout(msg,'','');
  csel.innerHTML=d.contests.length?d.contests.map(function(c){return '<option value="'+esc(c.jid)+'">'+esc(c.name)+' ('+style(c.style)+')</option>'}).join(''):'<option value="">(tidak ada kontes)</option>';
  if(d.contests.length){if(cur&&d.contests.some(function(c){return c.jid===cur}))csel.value=cur;cur=csel.value;load()}
  else{cur='';mt.style.display='none';out.innerHTML='<div class="card empty"><h3>Tidak ada kontes '+(active==='1'?'yang sedang berlangsung':'')+'</h3><p>Pilih "Semua kontes" untuk melihat kontes yang sudah selesai.</p></div>'}
}
async function load(){
  if(!cur)return;var d=await api('/api/monitor/'+cur);
  if(!d.ok){callout(msg,'err','Gagal memuat data kontes',d.errors);return}
  callout(msg,'','');last=d.data;mt.style.display='flex';
  var essayTab=mt.querySelector('[data-t=es]');essayTab.style.display=last.bundle?'':'none';if(!last.bundle&&tab==='es')tab='sb';
  var pend=last.essays.filter(function(e){return e.score==null}).length,pt=document.getElementById('pendtag');pt.style.display=pend?'inline-block':'none';pt.textContent=pend;
  mt.querySelectorAll('a').forEach(function(a){a.classList.toggle('on',a.dataset.t===tab)});
  var a=document.getElementById('csv');a.style.display='inline-flex';a.href='/api/monitor/'+cur+'/scoreboard.csv';
  render();
}
function renderSB(x){
  var h='<div class="grid4" style="margin-bottom:16px"><div class="stat"><b>'+(x.contestants==null?'-':x.contestants)+'</b><span>Peserta terdaftar</span></div>'
   +'<div class="stat"><b>'+x.submissions+'</b><span>'+(x.bundle?'Butir terjawab':'Total submission')+'</span></div><div class="stat"><b>'+x.scoreboard.length+'</b><span>Peserta yang sudah mengirim</span></div>'
   +'<div class="stat"><b style="font-size:20px">'+style((x.contest||{}).style)+'</b><span>Jenis kontes</span></div></div>';
  h+='<div class="grid2" style="grid-template-columns:2fr 3fr;align-items:start"><div class="card"><h3>Per soal</h3><table class="tbl"><thead><tr><th>Soal</th>'+(x.bundle?'<th>Peserta mengerjakan</th><th>Rata-rata skor</th>':'<th>Submission</th><th>Peserta mencoba</th><th>Benar (AC)</th>')+'</tr></thead><tbody>'
   +x.problems.map(function(p){return '<tr><td><b>'+esc(p.alias)+'</b></td>'+(x.bundle?'<td>'+p.users+'</td><td>'+r2(p.avg)+'</td>':'<td>'+p.submissions+'</td><td>'+p.users+'</td><td>'+p.correct+'</td>')+'</tr>'}).join('')+'</tbody></table></div>';
  h+='<div class="card"><h3>Scoreboard</h3>';
  if(x.bundle)h+='<div class="hint" style="margin:-6px 0 10px">Skor terbaru tiap butir + nilai esai yang kamu isi di tab <a href="#" data-goto="es">Penilaian esai</a>. Pecahan tidak dibulatkan.</div>';
  if(!x.scoreboard.length)h+='<div class="muted">Belum ada jawaban.</div>';
  else h+='<div style="overflow:auto"><table class="tbl sb"><thead><tr><th>#</th><th>Peserta</th>'+x.aliases.map(function(a){return '<th>'+esc(a)+'</th>'}).join('')+'<th>Total</th></tr></thead><tbody>'
   +x.scoreboard.map(function(r){return '<tr><td>'+r.rank+'</td><td><b>'+esc(r.username)+'</b>'+(r.pending?' <span class="tag warn" title="Esai belum dinilai">'+r.pending+' esai</span>':'')+'</td>'
     +x.aliases.map(function(a){return '<td>'+(r.scores[a]==null?'<span class="muted">-</span>':r2(r.scores[a]))+'</td>'}).join('')+'<td><b>'+r2(r.total)+'</b></td></tr>'}).join('')+'</tbody></table></div>';
  return h+'</div></div>';
}
function renderEssay(x){
  var probs=Array.from(new Set(x.essays.map(function(e){return e.problem}))).sort();
  var h='<div class="callout"><b>Cara menilai esai</b><ol style="margin:6px 0 0 18px;padding:0">'
   +'<li>Judgels <b>tidak menilai esai otomatis</b> dan tidak menyediakan tempat memberi nilai, jadi penilaiannya dilakukan di sini.</li>'
   +'<li>Baca jawaban peserta, isi <b>nilai</b> pada kotak (boleh pecahan). Tersimpan otomatis saat kamu pindah kotak atau menekan Enter.</li>'
   +'<li>Nilai langsung masuk ke <b>scoreboard JPS</b> (tab sebelah) dan file CSV. Nilai ini disimpan di JPS dan <u>tidak</u> dikirim balik ke Judgels.</li></ol></div>';
  var rows=x.essays.filter(function(e){return(!filt.p||e.problem===filt.p)&&(!filt.pending||e.score==null)&&(!filt.q||e.user.toLowerCase().indexOf(filt.q.toLowerCase())>=0)});
  var pend=x.essays.filter(function(e){return e.score==null}).length;
  h+='<div class="card tight"><div class="toolbar"><b>'+x.essays.length+' jawaban esai</b><span class="tag '+(pend?'warn':'ok')+'">'+pend+' belum dinilai</span><span class="grow"></span>'
   +'<select id="fp" style="max-width:130px"><option value="">Semua soal</option>'+probs.map(function(p){return '<option '+(filt.p===p?'selected':'')+' value="'+esc(p)+'">Soal '+esc(p)+'</option>'}).join('')+'</select>'
   +'<input type="text" id="fq" placeholder="Cari peserta" value="'+esc(filt.q)+'" style="max-width:170px"><label style="margin:0;font-weight:400"><input type="checkbox" id="fpend" '+(filt.pending?'checked':'')+'> hanya yang belum dinilai</label></div></div>';
  if(!x.essays.length)return h+'<div class="card empty"><h3>Belum ada jawaban esai</h3><p>Muncul di sini setelah peserta menjawab butir <b>esai</b> pada kuis kontes ini.</p></div>';
  if(!rows.length)return h+'<div class="card empty"><h3>'+(filt.pending?'Semua jawaban sudah dinilai':'Tidak ada hasil')+'</h3></div>';
  rows.forEach(function(e,i){var idx=x.essays.indexOf(e);
    h+='<div class="qitem" data-i="'+idx+'"><header><span class="num">'+esc(e.user)+'</span><span class="tag">Soal '+esc(e.problem)+' / butir '+esc(e.item)+'</span>'
     +(e.max!=null?'<span class="tag">skor maks '+esc(e.max)+'</span>':'')+'<span class="grow"></span><span class="muted" style="font-size:12px">'+esc((e.time||'').replace('T',' ').slice(0,16))+'</span></header><div class="body">'
     +(e.question?'<div class="hint" style="margin-bottom:8px"><b>Pertanyaan:</b> '+esc(e.question)+'</div>':'')
     +'<div style="white-space:pre-wrap;background:var(--card2);border:1px solid var(--border);border-radius:8px;padding:12px;margin-bottom:12px">'+(esc(e.answer)||'<i class="muted">(kosong)</i>')+'</div>'
     +'<div class="toolbar"><label style="margin:0">Nilai</label><input type="number" step="any" min="0" class="gin" style="max-width:110px" value="'+(e.score==null?'':e.score)+'" placeholder="-">'
     +(e.max!=null?'<button class="btn small" data-set="0">0</button><button class="btn small" data-set="'+e.max/2+'">&frac12;</button><button class="btn small" data-set="'+e.max+'">Penuh</button>':'')
     +'<span class="savestate" data-ss></span></div></div></div>'});
  return h;
}
function render(){if(!last)return;out.innerHTML=tab==='sb'?renderSB(last):renderEssay(last)}
async function saveGrade(card,val){var ess=last.essays[+card.dataset.i],ss=card.querySelector('[data-ss]');
  if(val!==''&&(isNaN(+val)||+val<0)){ss.className='savestate err';ss.textContent='Nilai tidak valid';return}
  if(val!==''&&ess.max!=null&&+val>ess.max){ss.className='savestate err';ss.textContent='Melebihi skor maksimum ('+ess.max+')';return}
  var d=await api('/api/monitor/'+cur+'/grade',{userJid:ess.userJid,itemJid:ess.itemJid,score:val===''?null:parseFloat(val)});
  if(d.ok){ess.score=val===''?null:parseFloat(val);ss.className='savestate';ss.textContent='Tersimpan';
    var pend=last.essays.filter(function(e){return e.score==null}).length,pt=document.getElementById('pendtag');pt.style.display=pend?'inline-block':'none';pt.textContent=pend}
  else{ss.className='savestate err';ss.textContent=(d.errors||['Gagal'])[0]}}
out.addEventListener('change',function(e){
  if(e.target.classList.contains('gin'))saveGrade(e.target.closest('.qitem'),e.target.value);
  if(e.target.id==='fp'){filt.p=e.target.value;render()}if(e.target.id==='fpend'){filt.pending=e.target.checked;render()}});
out.addEventListener('input',function(e){if(e.target.id==='fq'){filt.q=e.target.value;var p=e.target.selectionStart;render();var n=document.getElementById('fq');n.focus();n.setSelectionRange(p,p)}});
out.addEventListener('keydown',function(e){if(e.key==='Enter'&&e.target.classList.contains('gin')){e.preventDefault();e.target.blur();var all=[].slice.call(out.querySelectorAll('.gin')),i=all.indexOf(e.target);if(all[i+1])all[i+1].focus()}});
out.addEventListener('click',async function(e){
  var s=e.target.closest('[data-set]');if(s){var c=s.closest('.qitem');c.querySelector('.gin').value=s.dataset.set;saveGrade(c,s.dataset.set);return}
  var g=e.target.closest('[data-goto]');if(g){e.preventDefault();tab=g.dataset.goto;load()}});
mt.addEventListener('click',function(e){var a=e.target.closest('[data-t]');if(!a)return;e.preventDefault();tab=a.dataset.t;mt.querySelectorAll('a').forEach(function(x){x.classList.toggle('on',x===a)});render()});
document.querySelectorAll('.chip').forEach(function(c){c.onclick=function(){document.querySelectorAll('.chip').forEach(function(x){x.classList.remove('on')});c.classList.add('on');active=c.dataset.act;cur='';loadContests()}});
csel.onchange=function(){cur=csel.value;load()};document.getElementById('reload').onclick=function(){loadContests()};
timer=setInterval(function(){if(document.getElementById('auto').checked&&cur&&tab==='sb')load()},15000);
loadContests();
})();
