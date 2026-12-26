{
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
for (const list of $$('[role=tablist]')) {
  const tabs = $$('[role=tab]', list);
  const pick = tab => tabs.forEach(t => {
    const on = t === tab, panel = document.getElementById(t.getAttribute('aria-controls'));
    t.setAttribute('aria-selected', on); t.tabIndex = on ? 0 : -1; panel.hidden = !on;
    if (!on) $$('video,audio', panel).forEach(m => m.pause());
  });
  tabs.forEach((t, i) => {
    t.onclick = () => { pick(t); t.scrollIntoView({block: 'nearest', inline: 'center'}); };
    t.onkeydown = e => {
      const d = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[e.key];
      if (d) { e.preventDefault(); const n = tabs[(i + d + tabs.length) % tabs.length]; pick(n); n.focus(); }
    };
  });
  pick(tabs[0]);
}
const langs = $('.langs');
addEventListener('click', e => { if (!langs.contains(e.target)) langs.open = false; });
addEventListener('keydown', e => { if (e.key === 'Escape') langs.open = false; });
const audio = $('audio'), play = $('#play'), wave = $('.wave');
wave.innerHTML = Array.from({length: 44}, (_, i) => `<i style="height:${22 + 70 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * .43))}%"></i>`).join('');
play.onclick = () => audio.paused ? audio.play() : audio.pause();
audio.onplay = audio.onpause = () => { play.classList.toggle('on', !audio.paused); play.setAttribute('aria-label', audio.paused ? play.dataset.off : play.dataset.on); };
audio.ontimeupdate = () => { const n = audio.currentTime / audio.duration * 44; [...wave.children].forEach((b, i) => b.classList.toggle('d', i < n)); };
const copy = $('#copy'), was = copy.textContent;
copy.onclick = async () => {
  try { await navigator.clipboard.writeText($('#ask').textContent); copy.textContent = copy.dataset.ok; setTimeout(() => copy.textContent = was, 2000); }
  catch { getSelection().selectAllChildren($('#ask')); }
};
$('#yt').onclick = e => {
  const f = document.createElement('iframe'), box = document.createElement('div');
  f.src = 'https://www.youtube-nocookie.com/embed/vBqI0r_NKPg?autoplay=1'; f.allow = 'autoplay; fullscreen; encrypted-media; picture-in-picture'; f.title = e.currentTarget.getAttribute('aria-label');
  f.referrerPolicy = 'strict-origin-when-cross-origin';
  box.className = 'yt'; box.append(f); e.currentTarget.replaceWith(box); f.focus();
};
}
