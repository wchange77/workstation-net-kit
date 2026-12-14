// Runs only inside a sandboxed, simulated copy. Exchange appearance and view IDs, never form data.
(() => {
  const byId = id => document.getElementById(id);
  const pane = () => document.querySelector('[data-view][aria-pressed=true]').dataset.view;
  const widget = byId('ward-widget');
  let syncing = true;
  function send(type, fields = {}) {
    parent.postMessage({type, generation:trial.generation, ...fields}, '*');
  }
  function snapshot() {
    if (syncing) return;
    const {layout, theme, avatar, lang, motion, peeking} = document.documentElement.dataset;
    send('display', {layout, theme, avatar, lang, still:motion==='still', peeking:peeking==='true',
      paused:document.documentElement.dataset.boardMotion==="still",
      greeting:byId("ward-rig").hasAttribute("data-welcome"),
      scene:byId('scenario').value, page:pane(), verdict:widget.dataset.verdict,
      editing:!byId('looks').hidden, height:Math.ceil(widget.getBoundingClientRect().height)});
  }
  function show(page) {
    if (!byId('looks').hidden) return;
    const restoring = syncing;
    syncing = true;
    if (byId('intent').open) byId('cancel-intent').click();
    if (byId('reading').open) byId('close-reading').click();
    if (pane() !== page) {
      document.querySelector('[data-view="'+page+'"]').click();
      window.scrollTo(0, 0);
    }
    syncing = restoring;
    snapshot();
  }
  document.documentElement.dataset.motion = trial.still ? 'still' : 'auto';
  for (const value of trial.look) document.querySelector('[data-choice="'+value+'"]').click();
  if (document.documentElement.dataset.lang !== trial.lang) byId('btn-lang').click();
  show(trial.page);
  if (trial.draft) {
    byId('btn-theme').click();
    for (const value of trial.draft.look) document.querySelector('[data-choice="'+value+'"]').click();
    // The global pause disables the switch, not this independent preference.
    document.documentElement.dataset.motion = trial.draft.still ? 'still' : 'auto';
  }
  syncing = false;

  window.addEventListener('message', event => {
    if (event.source !== parent || event.data?.generation !== trial.generation) return;
    if (typeof event.data.paused==="boolean") {
      document.documentElement.dataset.boardMotion=event.data.paused?"still":"auto";
      snapshot();
    }
    if (event.data.greet===true && byId("looks").hidden && !byId("intent").open)
      byId(byId("pilot-touch").hidden?"scene-touch":"pilot-touch").click();
    if (typeof event.data.scene === 'string') {
      if (byId('intent').open) byId('cancel-intent').click();
      window.previewDeadline=event.data.deadline;
      byId('scenario').value=event.data.scene;
      byId('scenario').onchange();
    }
    if (['overview','inspect','setup','fleet'].includes(event.data.page)) show(event.data.page);
  });
  document.addEventListener('change', snapshot);
  new MutationObserver(snapshot).observe(document.documentElement, {
    attributes:true,attributeFilter:['data-looks','data-screen','data-layout','data-theme','data-avatar','data-motion']
  });
  document.addEventListener('click', event => {
    if (!syncing && event.target.closest('[data-view],#btn-more,#review-config,#jump-reading')) {
      send('navigate', {page:pane()});
    }
    snapshot();
  });
  window.addEventListener('preview-live', () => send('sample'));
  new MutationObserver(snapshot).observe(widget, {attributes:true,attributeFilter:['data-verdict']});
  new MutationObserver(snapshot).observe(byId("ward-rig"), {attributes:true,attributeFilter:['data-welcome','data-running']});
  new ResizeObserver(snapshot).observe(widget);
  snapshot();
})();
