/* Editor course: chapter di sidebar (seperti TLX), isi chapter = materi / kuis / soal programming. */
(function(){
var D=JSON.parse(document.getElementById('data').textContent),doc=D.doc,chs=doc.data.chapters,cat=D.catalog,info=D.info,sel=chs.length?0:-1,descEd=null;
var ICON={lesson:['lesson','&#9998;','Materi'],quiz:['quiz','?','Kuis'],problem:['problem','&lt;/&gt;','Soal programming']};
var LINK={lesson:function(r){return '/lessons/'+r},quiz:function(r){return '/quizzes/'+r},problem:function(r){return '/p/'+r+'/statement'}};
function uid(){return Math.random().toString(36).slice(2,8)}
var saver=makeSaver(document.getElementById('ss'),function(){
  return api('/api/docs/'+doc.id,{title:title.value,data:{description:descEd?descEd.getContent():doc.data.description,chapters:chs}},'PUT')});
title.addEventListener('input',function(){saver()});
async function refresh(){var d=await api('/api/courses/'+doc.id+'/info');if(d.ok){info=d.info;cat=d.catalog}}
function side(){
  var h='<a class="chap '+(sel===-1?'on':'')+'" data-s="-1"><span class="n">i</span>Deskripsi course</a>';
  chs.forEach(function(c,i){h+='<a class="chap '+(sel===i?'on':'')+'" data-s="'+i+'"><span class="n">'+String(i+1).padStart(2,'0')+'</span><span class="grow">'+esc(c.name||'(tanpa nama)')+'</span><span class="muted">'+c.entries.length+'</span></a>'});
  document.getElementById('chaps').innerHTML=h}
function entryHtml(e,i,n){
  var inf=info[e.ref]||{title:null},ic=ICON[e.kind],gone=inf.title===null;
  return '<div class="itemcard" data-i="'+i+'"><span class="ico '+ic[0]+'">'+ic[1]+'</span><div class="grow"><div class="t"><span class="muted">'+String.fromCharCode(65+i%26)+'.</span> '
   +(gone?'<span class="err">'+esc(e.ref)+'</span>':'<a href="'+LINK[e.kind](e.ref)+'">'+esc(inf.title)+'</a>')+'</div>'
   +'<div class="s">'+ic[2]+' &middot; '+(inf.published?'<span class="tag ok">Terbit</span>':'<span class="tag off">Draf</span>')+(inf.issue?' <span class="tag warn">'+esc(inf.issue)+'</span>':'')+'</div></div>'
   +'<button class="btn small ghost" data-a="up">&uarr;</button><button class="btn small ghost" data-a="down">&darr;</button><button class="btn small danger" data-a="rm" title="Keluarkan dari chapter (tidak menghapus isinya)">Keluarkan</button></div>'}
function main(){
  var m=document.getElementById('main');
  if(descEd){try{doc.data.description=descEd.getContent();descEd.remove()}catch(e){}descEd=null}
  if(sel===-1){
    m.innerHTML='<div class="card"><h3>Deskripsi course</h3><div class="hint" style="margin-bottom:10px">Tampil di kartu course dan halaman depan course di Judgels. Daftar poin (&bull;) dan teks tebal berfungsi.</div><textarea id="desc">'+esc(doc.data.description)+'</textarea></div>';
    mountEditor('#desc',{owner:doc.id,height:380,onChange:function(){saver()},onReady:function(e){descEd=e}});return}
  var c=chs[sel];
  var h='<div class="card"><div class="row"><div class="field" style="margin:0"><label>Nama chapter</label><input type="text" id="cname" value="'+esc(c.name)+'" placeholder="mis. Keluaran dan Ekspresi Sederhana"></div>'
   +'<div class="fix toolbar"><button class="btn small" data-c="up">&uarr;</button><button class="btn small" data-c="down">&darr;</button><button class="btn small danger" data-c="del">Hapus chapter</button></div></div></div>'
   +'<div class="card"><h3>Isi chapter</h3>'+(c.entries.length?c.entries.map(entryHtml).join(''):'<div class="empty" style="padding:24px"><h3>Chapter masih kosong</h3><p>Tambahkan materi, kuis, atau soal di bawah.</p></div>')+'</div>'
   +'<div class="card"><h3>Tambah ke chapter ini</h3><div class="row"><div class="field"><label>Jenis</label><select id="akind"><option value="lesson">Materi (bacaan)</option><option value="quiz">Kuis (pilihan ganda / isian / esai)</option><option value="problem">Soal programming</option></select></div>'
   +'<div class="field"><label>Sumber</label><select id="asrc"><option value="new">Buat baru</option><option value="old">Pilih yang sudah ada</option></select></div>'
   +'<div class="field" id="anewf"><label>Judul</label><input type="text" id="atitle" placeholder="Judul item baru"></div><div class="field" id="aoldf" style="display:none"><label>Pilih</label><select id="aold"></select></div>'
   +'<div class="fix field"><button class="btn primary" id="aadd">Tambah</button></div></div><div id="amsg"></div></div>';
  m.innerHTML=h;fillOld();
  document.getElementById('cname').addEventListener('input',function(){c.name=this.value;side();saver()});
}
function fillOld(){var k=document.getElementById('akind').value,s=document.getElementById('aold');s.innerHTML=(cat[k]||[]).map(function(x){return '<option value="'+x.id+'">'+esc(x.title)+'</option>'}).join('')||'<option value="">(belum ada)</option>'}
document.getElementById('main').addEventListener('change',function(e){
  if(e.target.id==='akind')fillOld();
  if(e.target.id==='asrc'){var o=e.target.value==='old';anewf.style.display=o?'none':'block';aoldf.style.display=o?'block':'none'}});
document.getElementById('main').addEventListener('click',async function(e){
  var c=chs[sel],b=e.target.closest('[data-a],[data-c],#aadd');if(!b)return;
  if(b.id==='aadd'){var kind=akind.value,ref=null;
    if(asrc.value==='old'){ref=aold.value;if(!ref){callout(amsg,'err','Belum ada item untuk dipilih.');return}}
    else{var t=atitle.value.trim();if(!t){callout(amsg,'err','Isi judul dulu.');return}
      var d=kind==='problem'?await api('/api/projects',{title:t}):await api('/api/docs',{kind:kind,title:t});
      if(!d.ok){callout(amsg,'err','Gagal membuat',d.errors);return}ref=kind==='problem'?d.id:d.doc.id;toast('Dibuat. Klik judulnya untuk mengisi.')}
    c.entries.push({kind:kind,ref:ref});await saver.now();await refresh();main();side();return}
  if(b.dataset.c){var a=b.dataset.c;
    if(a==='del'){if(!confirm('Hapus chapter ini beserta daftar isinya? (Materi/kuis/soal tidak ikut terhapus.)'))return;chs.splice(sel,1);sel=chs.length?Math.min(sel,chs.length-1):-1}
    else if(a==='up'&&sel>0){var x=chs[sel];chs[sel]=chs[sel-1];chs[sel-1]=x;sel--}
    else if(a==='down'&&sel<chs.length-1){var y=chs[sel];chs[sel]=chs[sel+1];chs[sel+1]=y;sel++}
    main();side();saver();return}
  var i=+b.closest('.itemcard').dataset.i,a2=b.dataset.a;
  if(a2==='rm')c.entries.splice(i,1);
  else if(a2==='up'&&i>0){var z=c.entries[i];c.entries[i]=c.entries[i-1];c.entries[i-1]=z}
  else if(a2==='down'&&i<c.entries.length-1){var w=c.entries[i];c.entries[i]=c.entries[i+1];c.entries[i+1]=w}
  main();side();saver()});
document.getElementById('chaps').addEventListener('click',function(e){var a=e.target.closest('[data-s]');if(!a)return;sel=+a.dataset.s;side();main()});
document.getElementById('addchap').onclick=function(){chs.push({id:uid(),name:'Chapter baru',entries:[]});sel=chs.length-1;side();main();saver();setTimeout(function(){var n=document.getElementById('cname');if(n){n.focus();n.select()}},50)};
del.onclick=async function(){if(!confirm('Hapus course ini dari Studio? Materi/kuis/soal di dalamnya tidak ikut terhapus.'))return;await api('/api/docs/'+doc.id,undefined,'DELETE');location.href='/courses'};
pub.onclick=async function(){await saver.now();await refresh();
  var bad=Object.keys(info).filter(function(k){return info[k].issue});
  if(bad.length&&!confirm(bad.length+' entri punya masalah (ditandai kuning) dan mungkin gagal diterbitkan. Lanjut?'))return;
  pubbox.style.display='block';publishDoc('course',doc.id,pub,log,bar,force.checked,function(j){
    if(j.state==='done'){stat.className='tag ok';stat.textContent='Terbit';refresh().then(function(){main();side()})}})};
side();main();
})();
