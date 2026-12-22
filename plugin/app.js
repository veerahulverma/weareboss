// Allow Port page: search, filters, bulk choices, undo. Nothing is sent until Save.
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var form = $('wabf'), save = $('wabs'), search = $('wabq'), bulk = $('wabb'), all = $('waba'), port = $('wabp');
  if (!form) return;
  var each = function (list, fn) { [].forEach.call(list, fn); };
  var rows = [].map.call(form.querySelectorAll('.row:not(.head)'), function (el) {
    return { el: el, name: el.querySelector('.name span').textContent.toLowerCase(), pick: el.querySelector('.pick'), radios: el.querySelectorAll('input[type=radio]') };
  });
  var filter = 'all';
  function modes(r) { return [].filter.call(r.radios, function (x) { return x.checked; }).map(function (x) { return x.value; }); }
  function changed(r) { return [].filter.call(r.radios, function (x) { return x.checked && !x.defaultChecked; }).length; }
  function shown() { return rows.filter(function (r) { return !r.el.hidden; }); }
  function picked() { return shown().filter(function (r) { return r.pick.checked; }); }

  function refresh() {
    var total = 0, count = { all: rows.length, allow: 0, host: 0, block: 0 };
    rows.forEach(function (r) {
      var m = modes(r), n = changed(r); total += n;
      ['allow', 'host', 'block'].forEach(function (k) { if (m.indexOf(k) > -1) count[k]++; });
      r.el.classList.toggle('changed', n > 0);
    });
    each(document.querySelectorAll('.wab .chip'), function (c) { c.querySelector('b').textContent = count[c.value]; c.setAttribute('aria-pressed', c.value === filter); });
    save.classList.toggle('dirty', total > 0);
    save.querySelector('span').textContent = total ? total + (total === 1 ? ' change' : ' changes') + ' not saved' : 'No unsaved changes';
    $('wabu').hidden = !total;
    var p = picked().length, s = shown().length;
    bulk.hidden = !p; bulk.querySelector('b').textContent = p + ' selected';
    all.checked = p > 0 && p === s; all.indeterminate = p > 0 && p < s;
  }
  function apply() {
    var t = search.value.trim().toLowerCase(), n = 0;
    rows.forEach(function (r) {
      var ok = r.name.indexOf(t) > -1 && (filter === 'all' || modes(r).indexOf(filter) > -1);
      r.el.hidden = !ok;
      if (ok) n++; else r.pick.checked = false; // a hidden domain is never changed by a bulk choice
    });
    form.querySelector('.list').hidden = !n; $('wabn').hidden = n > 0; refresh();
  }
  search.addEventListener('input', apply);
  form.addEventListener('change', refresh);
  each(document.querySelectorAll('.wab .chip'), function (c) { c.addEventListener('click', function () { filter = c.value; apply(); }); });
  all.addEventListener('change', function () { var on = all.checked; shown().forEach(function (r) { r.pick.checked = on; }); refresh(); });
  each(bulk.querySelectorAll('[data-mode]'), function (b) {
    b.addEventListener('click', function () {
      picked().forEach(function (r) {
        each(r.radios, function (x) { if (x.value === b.getAttribute('data-mode') && (port.value === 'both' || x.name.indexOf(port.value + ':') === 0)) x.checked = true; });
      });
      refresh();
    });
  });
  $('wabc').addEventListener('click', function () { rows.forEach(function (r) { r.pick.checked = false; }); refresh(); });
  $('wabu').addEventListener('click', function () { rows.forEach(function (r) { each(r.radios, function (x) { x.checked = x.defaultChecked; }); }); apply(); });
  apply();
})();
