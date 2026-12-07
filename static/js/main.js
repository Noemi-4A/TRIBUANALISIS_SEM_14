document.addEventListener('DOMContentLoaded',()=>{
  document.querySelectorAll('form[data-confirm]').forEach(f=>f.addEventListener('submit',e=>{if(!confirm(f.dataset.confirm))e.preventDefault()}));
  document.querySelectorAll('.toggle-password').forEach(button=>{
    button.addEventListener('click',()=>{
      const input=document.getElementById(button.dataset.target); if(!input) return;
      const visible=input.type==='password'; input.type=visible?'text':'password';
      button.classList.toggle('is-visible',visible);
      button.setAttribute('aria-label',visible?'Ocultar contraseña':'Mostrar contraseña');
      button.title=visible?'Ocultar contraseña':'Mostrar contraseña';
      button.textContent=visible?'◉':'◎';
    });
  });
  const menuButton=document.getElementById('userMenuButton');
  const dropdown=document.getElementById('userDropdown');
  if(menuButton&&dropdown){
    menuButton.addEventListener('click',e=>{e.stopPropagation();const open=dropdown.classList.toggle('open');menuButton.setAttribute('aria-expanded',String(open));});
    document.addEventListener('click',e=>{if(!dropdown.contains(e.target)&&!menuButton.contains(e.target)){dropdown.classList.remove('open');menuButton.setAttribute('aria-expanded','false');}});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'){dropdown.classList.remove('open');menuButton.setAttribute('aria-expanded','false');}});
  }
});