// Applies the saved theme before the page draws. A separate file, not inline, so the
// Content-Security-Policy (script-src 'self') allows it.
try {
  var t = localStorage.getItem('ff-theme');
  if (t === 'light' || t === 'dark') document.documentElement.dataset.theme = t;
} catch (e) {}
