// New pages are off until a flag here is true. A flag only hides a page: the
// database functions check the subscription themselves. Load with defer, before sc-ui.js.
window.SC_FLAGS = { macro: false, changes: false, review: false, verification: false };
(function () {
  // The Bank of Canada asks paid services to show its notice before purchase.
  var note = document.getElementById('macro-notice');
  if (note) note.hidden = !window.SC_FLAGS.macro;
  var nav = document.querySelector('.nav-links');
  if (!nav) return;
  [['macro', '/macro.html', 'Macro'], ['changes', '/changes.html', 'What Changed']].forEach(function (x) {
    if (!window.SC_FLAGS[x[0]] || nav.querySelector('a[href="' + x[1] + '"]')) return;
    var li = document.createElement('li'), a = document.createElement('a');
    a.href = x[1]; a.textContent = x[2]; li.appendChild(a); nav.appendChild(li);
  });
})();
