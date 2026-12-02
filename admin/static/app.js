// Demande de confirmation pour les actions irréversibles (data-confirm sur le formulaire)
document.addEventListener("submit", function (e) {
  var msg = e.target.getAttribute("data-confirm");
  if (msg && !window.confirm(msg)) e.preventDefault();
});

// Bouton « Copier » : copie le contenu du champ indiqué par data-copy
document.addEventListener("click", function (e) {
  var id = e.target.getAttribute && e.target.getAttribute("data-copy");
  if (!id) return;
  var field = document.getElementById(id);
  var done = function () { e.target.textContent = "Copié ✓"; setTimeout(function () { e.target.textContent = "Copier la légende"; }, 2000); };
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(field.value).then(done, function () { field.select(); document.execCommand("copy"); done(); });
  } else { field.select(); document.execCommand("copy"); done(); }
});

// Statistiques : liste déroulante de plateforme (la CSP interdit les scripts dans la page)
(function () {
  var sel = document.getElementById('plat');
  if (!sel) return;
  var cards = document.querySelectorAll('[data-p]');
  function show(v) { cards.forEach(function (c) { c.style.display = (v === 'all' || c.dataset.p === v) ? '' : 'none'; }); }
  var v = 'youtube';
  try { v = localStorage.getItem('stats_platform') || v; } catch (e) {}
  if (!Array.prototype.some.call(sel.options, function (o) { return o.value === v; })) v = 'youtube';
  sel.value = v; show(v);
  sel.addEventListener('change', function () { show(sel.value); try { localStorage.setItem('stats_platform', sel.value); } catch (e) {} });
})();
