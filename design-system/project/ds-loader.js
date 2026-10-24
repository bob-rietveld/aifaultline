// Loads all component .jsx files directly (no build step) and resolves window.dsReady with the namespace.
(function () {
  var base = new URL('.', document.currentScript.src).href;
  var files = ['labels/Badge', 'labels/StanceBadge', 'labels/AiChip', 'forms/Button', 'forms/TextInput', 'forms/Select', 'forms/Checkbox', 'forms/FilterBar', 'forms/Signup', 'content/Card', 'content/Tile', 'content/KeyFact', 'content/PaperItem', 'content/AuthorCard', 'content/PathStep', 'content/LatestList', 'content/Note', 'content/PageHeader', 'data/DataTable', 'data/StanceBar', 'navigation/SiteNav', 'navigation/Tabs', 'navigation/Footer'];
  window.dsReady = Promise.all(files.map(function (f) {
    return fetch(base + 'components/' + f + '.jsx').then(function (r) { return r.text(); });
  })).then(function (srcs) {
    var names = [];
    var code = srcs.map(function (s) {
      s.replace(/export function (\w+)/g, function (_, n) { names.push(n); });
      return s.replace(/^import .*$/gm, '').replace(/export function/g, 'function');
    }).join('\n');
    var out = Babel.transform(code, { presets: ['react'] }).code;
    var ns = new Function('React', out + '\nreturn {' + names.join(',') + '};')(window.React);
    window.NS = ns;
    return ns;
  }).catch(function (e) { console.error('ds-loader failed', e); throw e; });
})();
