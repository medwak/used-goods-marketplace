document.querySelectorAll('.thumbs .t').forEach(function(t){
  t.addEventListener('click',function(){
    document.getElementById('mainimg').src=t.src;
    document.querySelectorAll('.thumbs .t').forEach(function(x){x.classList.remove('sel')});
    t.classList.add('sel');
  });
});
document.querySelectorAll('[data-reveal]').forEach(function(b){
  b.addEventListener('click',function(){
    var n=document.createElement('a');n.href='tel:'+b.dataset.reveal;n.className='btn block';
    n.textContent='📞 '+b.dataset.reveal;b.replaceWith(n);
  });
});
var fi=document.querySelector('input[type=file][name=images]'),pv=document.getElementById('preview');
if(fi&&pv){fi.addEventListener('change',function(){
  pv.innerHTML='';
  Array.from(fi.files).slice(0,6).forEach(function(f){
    var i=document.createElement('img');i.src=URL.createObjectURL(f);pv.appendChild(i);
  });
});}
