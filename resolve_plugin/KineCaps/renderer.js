const btn = document.getElementById('open');
const status = document.getElementById('status');
async function open() {
  btn.disabled = true;
  status.className = '';
  status.textContent = 'Starting…';
  const r = await window.kinecaps.launch();
  status.textContent = r.text;
  status.className = r.ok ? '' : 'err';
  btn.disabled = false;
}
btn.addEventListener('click', open);
open(); // open the app once as soon as the panel appears
