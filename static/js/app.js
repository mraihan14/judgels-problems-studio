/* Judgels Problem Studio v2 - helper bersama + editor TinyMCE */
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
async function api(url,body,method){
  var o={method:method||(body===undefined?'GET':'POST'),headers:{'Content-Type':'application/json'}};
  if(body!==undefined)o.body=JSON.stringify(body);
  try{var r=await fetch(url,o);try{return await r.json()}catch(e){return {ok:false,errors:['Respons server tidak valid (HTTP '+r.status+')']}}}
  catch(e){return {ok:false,errors:['Tidak bisa menghubungi Studio: '+e]}}
}
function callout(el,kind,title,list){
  if(!el)return;
  if(!title&&!(list&&list.length)){el.innerHTML='';return}
  el.innerHTML='<div class="callout '+kind+'"><b>'+esc(title||'')+'</b>'+(list&&list.length?'<ul>'+list.map(function(x){return '<li>'+esc(x)+'</li>'}).join('')+'</ul>':'')+'</div>';
}
function toast(msg,err){var t=document.createElement('div');t.className='toast'+(err?' err':'');t.textContent=msg;document.body.appendChild(t);
  requestAnimationFrame(function(){t.classList.add('show')});setTimeout(function(){t.classList.remove('show');setTimeout(function(){t.remove()},250)},2600)}
function poll(jobId,logEl,barEl,done){
  var since=0;
  (async function tick(){
    var d;try{d=await (await fetch('/api/job/'+jobId+'?since='+since)).json()}catch(e){setTimeout(tick,1000);return}
    since=d.next;
    d.log.forEach(function(l){var s=document.createElement('div');s.className=l.level;s.textContent=l.t+'  '+l.msg;logEl.appendChild(s)});
    if(d.log.length)logEl.scrollTop=logEl.scrollHeight;
    if(barEl)barEl.style.width=Math.round(d.progress*100)+'%';
    if(d.state==='running')setTimeout(tick,500);else done(d);
  })();
}
function debounce(fn,ms){var t;return function(){var a=arguments,s=this;clearTimeout(t);t=setTimeout(function(){fn.apply(s,a)},ms)}}
/* tema */
document.addEventListener('DOMContentLoaded',function(){
  var b=document.getElementById('themebtn');if(!b)return;
  b.onclick=function(){var d=document.documentElement,n=d.dataset.theme==='dark'?'light':'dark';d.dataset.theme=n;try{localStorage.setItem('theme',n)}catch(e){}
    if(window.tinymce&&tinymce.editors.length)location.reload()};
});
/* simpan otomatis dengan indikator */
function makeSaver(el,fn){
  var busy=false,again=false;
  async function run(){if(busy){again=true;return}busy=true;el.className='savestate';el.textContent='Menyimpan...';
    var d=await fn();busy=false;
    if(d&&d.ok===false){el.className='savestate err';el.textContent='Gagal menyimpan: '+((d.errors||[])[0]||'')}else{el.textContent='Tersimpan '+new Date().toLocaleTimeString()}
    if(again){again=false;run()}}
  var deb=debounce(run,1100);deb.now=run;return deb;
}
/* ---------------- pratinjau gaya Judgels ---------------- */
function judgelsHtml(html){
  return String(html||'').replace(/<pre class="language-([A-Za-z0-9+#-]+)"[^>]*>\s*<code[^>]*>([\s\S]*?)<\/code>\s*<\/pre>/g,'<pre data-lang="$1">$2</pre>');
}
function previewJudgels(title,html){
  var dark=document.documentElement.dataset.theme==='dark';
  var css='body{font:15px/1.6 "Open Sans",system-ui,sans-serif;margin:0;padding:24px 32px;color:'+(dark?'#e6ebf0':'#1f2933')+';background:'+(dark?'#32434f':'#fff')+'}'
   +'h1,h2,h3{font-weight:600}table{border-collapse:collapse;margin:10px 0}td,th{border:1px solid #9aa7b4;padding:6px 10px}img,video,iframe{max-width:100%}'
   +'code{background:'+(dark?'#273640':'#f1f3f5')+';border:1px solid #cdd5dc;border-radius:3px;padding:0 4px;font-size:90%}pre{background:'+(dark?'#1c262e':'#f1f3f5')+';padding:12px;border-radius:6px;overflow:auto}pre code{border:0;background:none}'
   +'.highlight{background:'+(dark?'#0f5d86':'#fff3cd')+';padding:6px 16px;border-radius:4px;margin:12px 0}'
   +'.spoiler{border:1px solid #9aa7b4;border-radius:4px;margin:10px 0;padding:8px 12px;cursor:pointer;font-weight:600}.spoiler .spoiler-content{display:none;font-weight:400;margin-top:8px;cursor:auto}.spoiler.open .spoiler-content{display:block}';
  var doc='<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="/static/vendor/katex/katex.min.css"><style>'+css+'</style></head><body><h1 style="margin-top:0">'+esc(title||'')+'</h1>'+judgelsHtml(html)
   +'<script src="/static/vendor/katex/katex.min.js"><\/script><script src="/static/vendor/katex/auto-render.min.js"><\/script>'
   +'<script>document.querySelectorAll(".spoiler").forEach(function(s){s.addEventListener("click",function(e){if(e.target.closest(".spoiler-content"))return;s.classList.toggle("open")})});'
   +'renderMathInElement(document.body,{delimiters:[{left:"$$",right:"$$",display:true},{left:"\\\\[",right:"\\\\]",display:true},{left:"\\\\(",right:"\\\\)",display:false},{left:"$",right:"$",display:false}],throwOnError:false});<\/script></body></html>';
  var bg=document.getElementById('previewModal');
  if(!bg){bg=document.createElement('div');bg.id='previewModal';bg.className='modal-bg';
    bg.innerHTML='<div class="modal"><header><span>Pratinjau (tampilan mirip Judgels)</span><span class="grow"></span><button class="btn small" id="pvClose">Tutup</button></header><iframe id="pvFrame"></iframe></div>';
    document.body.appendChild(bg);bg.addEventListener('click',function(e){if(e.target===bg)bg.classList.remove('show')});
    bg.querySelector('#pvClose').onclick=function(){bg.classList.remove('show')}}
  bg.querySelector('#pvFrame').srcdoc=doc;bg.classList.add('show');
}
/* ---------------- editor TinyMCE (gaya Google Docs) ---------------- */
function mountEditor(sel,opts){
  opts=opts||{};var dark=document.documentElement.dataset.theme==='dark';
  var content='body{font-family:"Open Sans",system-ui,sans-serif;font-size:15px;line-height:1.6;margin:14px 18px}img,video,iframe{max-width:100%}'
   +'table{border-collapse:collapse}td,th{border:1px solid #9aa7b4;padding:6px 10px}'
   +'.highlight{background:'+(dark?'#0f5d86':'#fff3cd')+';padding:4px 16px;border-radius:4px}'
   +'.spoiler{border:1px dashed #7a8b9a;border-radius:4px;padding:8px 12px;margin:8px 0;font-weight:600}.spoiler .spoiler-content{font-weight:400;margin-top:6px;border-top:1px dashed #7a8b9a;padding-top:6px}'
   +'pre{border-radius:6px}';
  var up=function(file,cb){var fd=new FormData();fd.append('file',file,file.name||'image.png');
    return fetch('/api/media/'+opts.owner,{method:'POST',body:fd}).then(function(r){return r.json()}).then(function(d){if(!d.ok)throw new Error((d.errors||['Gagal unggah'])[0]);return d})};
  return tinymce.init({
    selector:sel,license_key:'gpl',base_url:'/static/vendor/tinymce',suffix:'.min',promotion:false,branding:false,
    height:opts.height||460,min_height:260,resize:true,
    skin:dark?'oxide-dark':'oxide',content_css:dark?'dark':'default',content_style:content,
    menubar:opts.compact?false:'file edit view insert format table tools',
    menu:{file:{title:'File',items:'preview fullscreen | code'},insert:{title:'Sisipkan',items:'image media link codesample | table hr pagebreak | charmap insertdatetime | jspoiler jhighlight jmath'}},
    plugins:'advlist anchor autolink charmap code codesample fullscreen image insertdatetime link lists media nonbreaking pagebreak preview quickbars searchreplace table visualblocks visualchars wordcount',
    toolbar:opts.compact?'bold italic underline | forecolor | bullist numlist | link image media table codesample | jhighlight jspoiler jmath | removeformat code':'undo redo | blocks fontfamily fontsize | bold italic underline strikethrough | forecolor backcolor | alignleft aligncenter alignright alignjustify | bullist numlist outdent indent | link image media table codesample | jhighlight jspoiler jmath | removeformat searchreplace code fullscreen',
    toolbar_mode:'wrap',quickbars_selection_toolbar:'bold italic underline | forecolor | link jhighlight',quickbars_insert_toolbar:'image media table',
    block_formats:'Paragraf=p;Judul 2=h2;Judul 3=h3;Judul 4=h4;Kutipan=blockquote;Kode=pre',
    font_family_formats:'Open Sans=open sans,sans-serif;Arial=arial,helvetica,sans-serif;Georgia=georgia,serif;Times New Roman=times new roman,times,serif;Courier New=courier new,courier,monospace;Verdana=verdana,geneva,sans-serif',
    font_size_formats:'12px 14px 16px 18px 20px 24px 28px 36px',
    codesample_languages:[{text:'C++',value:'cpp'},{text:'C',value:'c'},{text:'Java',value:'java'},{text:'Python',value:'python'},{text:'Plain',value:'plaintext'}],
    image_advtab:true,image_caption:true,automatic_uploads:true,paste_data_images:true,
    images_upload_handler:function(blob){return up(blob.blob()).then(function(d){return d.location})},
    file_picker_types:'image media file',
    file_picker_callback:function(cb,value,meta){var i=document.createElement('input');i.type='file';
      i.accept=meta.filetype==='image'?'image/*':meta.filetype==='media'?'audio/*,video/*':'.pdf,.png,.jpg,.mp3,.mp4';
      i.onchange=function(){up(i.files[0]).then(function(d){cb(d.location,{title:d.name})}).catch(function(e){toast(String(e.message||e),true)})};i.click()},
    media_live_embeds:true,media_alt_source:false,media_poster:false,
    convert_urls:false,relative_urls:false,remove_script_host:true,
    extended_valid_elements:'iframe[*],audio[*],video[*],source[*],embed[*],div[class|style|data-*],span[class|style]',
    valid_children:'+body[style],+div[div]',sandbox_iframes:false,
    link_default_target:'_blank',link_assume_external_targets:'https',
    setup:function(ed){
      ed.formatter && ed.on('init',function(){ed.formatter.register('jhighlight',{block:'div',classes:'highlight',wrapper:true})});
      ed.ui.registry.addToggleButton('jhighlight',{text:'Kotak materi',tooltip:'Kotak materi/petunjuk (class "highlight" di Judgels)',
        onAction:function(){ed.execCommand('mceToggleFormat',false,'jhighlight')},onSetup:function(api){return ed.formatter?(ed.formatter.formatChanged('jhighlight',function(s){api.setActive(s)}).unbind):function(){}}});
      ed.ui.registry.addMenuItem('jhighlight',{text:'Kotak materi',onAction:function(){ed.execCommand('mceToggleFormat',false,'jhighlight')}});
      var spoiler=function(){ed.insertContent('<div class="spoiler">Petunjuk (klik untuk membuka)<div class="spoiler-content"><p>Isi petunjuk atau pembahasan di sini.</p></div></div><p></p>')};
      ed.ui.registry.addButton('jspoiler',{text:'Hint',tooltip:'Sisipkan hint / pembahasan yang bisa dibuka-tutup (spoiler)',onAction:spoiler});
      ed.ui.registry.addMenuItem('jspoiler',{text:'Hint / spoiler',onAction:spoiler});
      var math=function(){ed.windowManager.open({title:'Rumus (LaTeX / KaTeX)',body:{type:'panel',items:[
        {type:'input',name:'tex',label:'LaTeX',placeholder:'mis. \\frac{n(n+1)}{2}'},{type:'checkbox',name:'block',label:'Tampilkan sebagai blok sendiri'}]},
        buttons:[{type:'cancel',text:'Batal'},{type:'submit',text:'Sisipkan',primary:true}],
        onSubmit:function(a){var d=a.getData();if(d.tex){ed.insertContent(d.block?'<p>\\['+d.tex+'\\]</p>':'$'+d.tex+'$')}a.close()}})};
      ed.ui.registry.addButton('jmath',{text:'Rumus',tooltip:'Sisipkan rumus matematika ($...$)',onAction:math});
      ed.ui.registry.addMenuItem('jmath',{text:'Rumus matematika',onAction:math});
      if(opts.onChange)ed.on('input change undo redo',function(){opts.onChange(ed)});
      if(opts.onReady)ed.on('init',function(){opts.onReady(ed)});
    }
  });
}
/* terbitkan dokumen (materi/kuis/course/soal) dengan log */
function publishDoc(kind,id,btn,logEl,barEl,force,after){
  btn.disabled=true;logEl.style.display='block';logEl.innerHTML='';if(barEl)barEl.style.width='0';
  api('/api/publish/'+kind+'/'+id,{force:!!force}).then(function(d){
    if(!d.ok){logEl.innerHTML='<div class="error">'+esc((d.errors||[]).join('\n'))+'</div>';btn.disabled=false;return}
    poll(d.job,logEl,barEl,function(j){btn.disabled=false;if(after)after(j)});
  });
}
