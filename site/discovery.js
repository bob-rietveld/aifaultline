/* The shared list: filter the server-rendered rows by words and question,
   20 per page, with the state in the URL (?q=, ?question=, ?page=). With
   JavaScript off every row stays visible and the controls stay hidden. */
(function () {
  'use strict';
  var list = document.getElementById('list');
  if (!list) return;
  var form = document.querySelector('.list-controls'), q = document.getElementById('q'),
      question = document.getElementById('question'), pager = document.getElementById('pager'),
      empty = document.getElementById('empty'), echo = document.getElementById('echo');
  var rows = Array.prototype.slice.call(list.children), PER = 20, page = 1;
  function norm(s) { return String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); }
  rows.forEach(function (r) {
    r._s = norm(r.textContent + ' ' + (r.getAttribute('data-s') || ''));
    r._q = (r.getAttribute('data-q') || '').split(' ');
  });
  function read() {
    var p = new URLSearchParams(location.search);
    q.value = p.get('q') || '';
    question.value = p.get('question') || '';
    if (question.selectedIndex < 0) question.selectedIndex = 0;
    page = Math.max(1, parseInt(p.get('page'), 10) || 1);
  }
  function href(pg) {
    var u = new URL(location.href);
    [['q', q.value.trim()], ['question', question.value], ['page', pg > 1 ? String(pg) : '']]
      .forEach(function (kv) { if (kv[1]) u.searchParams.set(kv[0], kv[1]); else u.searchParams.delete(kv[0]); });
    return u.pathname + u.search;
  }
  function link(pg, label) {
    return '<a href="' + href(pg).replace(/&/g, '&amp;').replace(/"/g, '&quot;') + '" data-page="' + pg + '">' + label + '</a>';
  }
  function render() {
    var terms = norm(q.value).trim().split(/\s+/).filter(Boolean), want = question.value;
    var hits = rows.filter(function (r) {
      if (want && r._q.indexOf(want) < 0) return false;
      return terms.every(function (t) { return r._s.indexOf(t) !== -1; });
    });
    var pages = Math.max(1, Math.ceil(hits.length / PER));
    if (page > pages) page = pages;
    var keep = hits.slice((page - 1) * PER, page * PER);
    rows.forEach(function (r) { r.hidden = keep.indexOf(r) < 0; });
    empty.hidden = hits.length > 0;
    echo.textContent = list.getAttribute('data-none') +
      (q.value.trim() ? ' “' + q.value.trim() + '”.' : ' this question.');
    var out = [];
    if (page > 1) out.push(link(page - 1, list.getAttribute('data-prev')));
    if (page < pages) out.push(link(page + 1, list.getAttribute('data-next')));
    if (pages > 1) out.push('<span>Page ' + page + ' of ' + pages + '</span>');
    pager.innerHTML = out.join('');
  }
  function update() { page = 1; history.replaceState(null, '', href(1)); render(); }
  form.hidden = false;
  form.addEventListener('submit', function (e) { e.preventDefault(); update(); });
  q.addEventListener('input', update);
  question.addEventListener('change', update);
  pager.addEventListener('click', function (e) {
    var a = e.target.closest('a[data-page]');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    page = +a.getAttribute('data-page');
    history.pushState(null, '', href(page));
    render();
    var y = list.getBoundingClientRect().top + window.scrollY - 80;
    if (window.scrollY > y) window.scrollTo(0, y);
  });
  window.addEventListener('popstate', function () { read(); render(); });
  read();
  render();
})();
