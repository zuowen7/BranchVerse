(() => {
  const endings = {
    depart: { title: '留在风里的告别', label: '什么也不说，让她走', copy: '你终于明白，告别不一定是挽留失败。有些路，要让她自己走。那封信留在口袋里，而你决定，明天也启程。' },
    stay: { title: '把话说完', label: '叫住她，把没有说完的话说完', copy: '她没有为一句承诺留下。她只是收起车票，说：那就先把今晚的话说完。雨还在下，但你们终于不再替对方决定。' },
    together: { title: '下一站，未命名', label: '问她愿不愿意一起离开', copy: '你没有拉住她，只是问了一句：下一程，能不能一起走？她把另一张车票递过来。目的地并不重要，选择是两个人的。' },
  };
  const params = new URLSearchParams(location.search);
  let chosen = Object.hasOwn(endings, params.get('choice')) ? params.get('choice') : 'stay';
  let fontLarge = false;
  let toastTimer;
  const toast = document.createElement('div');
  toast.className = 'prototype-toast';
  toast.hidden = true;
  toast.setAttribute('role', 'status');
  document.body.append(toast);
  function notify(text) {
    clearTimeout(toastTimer);
    toast.textContent = text;
    toast.hidden = false;
    toastTimer = setTimeout(() => { toast.hidden = true; }, 3400);
  }
  const dialog = document.createElement('dialog');
  dialog.className = 'prototype-dialog';
  dialog.setAttribute('aria-labelledby', 'draft-heading');
  dialog.innerHTML = `<header><div><small>从这一刻，写另一种后来</small><h2 id="draft-heading">你的路线，从这里开始</h2></div><button type="button" data-close-dialog aria-label="关闭改写窗口">关闭</button></header>
    <p>来源：《最后一班列车》 · 雨夜站台<br>这里只预览设计，不会发布内容或保存到正式故事。</p>
    <form><label>路线标题<input name="title" placeholder="例如：那封信终于寄出" maxlength="120" required></label>
    <label>玩家看到的选择<input name="choice" placeholder="例如：把口袋里的信交给她" maxlength="160" required></label>
    <label>接下来发生了什么？<textarea name="body" rows="5" placeholder="从你想改变的那一刻写起……" maxlength="1200" required></textarea></label>
    <button type="submit">预览我的路线 →</button></form>
    <section class="prototype-draft-preview" hidden aria-live="polite"><small>路线预览 · 尚未发布</small><h3></h3><p></p></section>`;
  document.body.append(dialog);
  dialog.querySelector('[data-close-dialog]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => { if (event.target === dialog) { const box = dialog.getBoundingClientRect(); if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close(); } });
  dialog.querySelector('form').addEventListener('submit', event => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (!String(form.get('title')).trim() || !String(form.get('choice')).trim() || !String(form.get('body')).trim()) { notify('请填写标题、选择和正文。'); return; }
    const preview = dialog.querySelector('.prototype-draft-preview');
    preview.querySelector('h3').textContent = form.get('title');
    preview.querySelector('p').textContent = `「${form.get('choice')}」\n\n${form.get('body')}`;
    preview.hidden = false;
    preview.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
  function show(screen) {
    if (!['home', 'reader', 'ending'].includes(screen)) screen = 'home';
    for (const map of document.querySelectorAll('[data-route-map]')) map.hidden = true;
    for (const button of document.querySelectorAll('[data-action="map"]')) button.setAttribute('aria-expanded', 'false');
    for (const section of document.querySelectorAll('[data-screen]')) section.hidden = section.dataset.screen !== screen;
    for (const title of document.querySelectorAll('[data-ending-title]')) title.textContent = endings[chosen].title;
    for (const copy of document.querySelectorAll('[data-ending-copy]')) copy.textContent = endings[chosen].copy;
    for (const label of document.querySelectorAll('[data-chosen-label]')) label.textContent = endings[chosen].label;
    const url = new URL(location.href);
    url.searchParams.set('screen', screen);
    if (screen === 'ending') url.searchParams.set('choice', chosen); else url.searchParams.delete('choice');
    history.replaceState({}, '', url);
    document.body.dataset.currentScreen = screen;
    window.scrollTo({ top: 0, behavior: 'instant' });
    if (parent !== window) parent.postMessage({ type: 'branchverse-preview-screen', screen, variant: document.body.dataset.variant }, location.origin === 'null' ? '*' : location.origin);
  }
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-go], [data-choice], [data-action], [data-toast]');
    if (!button) return;
    if (button.dataset.go) { show(button.dataset.go); return; }
    if (button.dataset.choice && Object.hasOwn(endings, button.dataset.choice)) { chosen = button.dataset.choice; show('ending'); return; }
    if (button.dataset.toast) { notify(button.dataset.toast); return; }
    switch (button.dataset.action) {
      case 'rewrite': dialog.showModal(); break;
      case 'font':
        fontLarge = !fontLarge;
        document.body.style.setProperty('--reading-size', fontLarge ? '21px' : '18px');
        for (const item of document.querySelectorAll('[data-action="font"]')) item.setAttribute('aria-pressed', String(fontLarge));
        notify(fontLarge ? '已切换为大字号' : '已恢复标准字号');
        break;
      case 'share':
        try { await navigator.clipboard.writeText(location.href); notify('已复制本方案页面链接 · 设计预览'); }
        catch { notify(`本方案链接：${location.href}`); }
        break;
      case 'map': {
        const map = document.querySelector(`[data-screen="${document.body.dataset.currentScreen}"] [data-route-map]`) || document.querySelector('[data-route-map]');
        if (!map) { notify('路线示意：雨夜站台 → 你的选择 → 不同的后来。未读结局不提前展开。'); break; }
        map.hidden = !map.hidden;
        for (const item of document.querySelectorAll('[data-action="map"]')) item.setAttribute('aria-expanded', String(!map.hidden));
        if (!map.hidden) map.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        break;
      }
    }
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || dialog.open) return;
    for (const map of document.querySelectorAll('[data-route-map]')) map.hidden = true;
    for (const button of document.querySelectorAll('[data-action="map"]')) button.setAttribute('aria-expanded', 'false');
  });
  show(params.get('screen') || 'home');
})();
