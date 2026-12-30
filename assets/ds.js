(function () {
  var CATEGORIES = ['color', 'typography', 'spacing', 'radius', 'shadow', 'other'];
  var state = {manifest: null, theme: 'light', view: null, query: ''};

  function $(id) { return document.getElementById(id); }
  function categoryLabel(category) {
    if (category === 'color') return tr('ds.cat.color');
    if (category === 'typography') return tr('ds.cat.typography');
    if (category === 'spacing') return tr('ds.cat.spacing');
    if (category === 'radius') return tr('ds.cat.radius');
    if (category === 'shadow') return tr('ds.cat.shadow');
    return tr('ds.cat.other');
  }
  function say(text, ok) {
    var node = $('ds-status');
    node.textContent = text || '';
    node.className = 'ds-status' + (ok === false ? ' err' : '');
  }
  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement('textarea');
      area.value = text;
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand('copy') ? resolve() : reject();
      } catch (error) {
        reject(error);
      }
      document.body.removeChild(area);
    });
  }
  function activeValue(token) {
    if (state.theme === 'dark' && token.dark_value) return token.dark_value;
    return token.value;
  }
  function tokensOf(category) {
    return (state.manifest.tokens || []).filter(function (token) { return token.category === category; });
  }
  function firstTokenCategory() {
    for (var i = 0; i < CATEGORIES.length; i++) {
      if (tokensOf(CATEGORIES[i]).length) return CATEGORIES[i];
    }
    return 'all';
  }
  function componentGroups() {
    var groups = [];
    var index = {};
    (state.manifest.components || []).forEach(function (component) {
      var key = component.category || tr('ds.uncategorized');
      if (!index[key]) {
        index[key] = {name: key, items: []};
        groups.push(index[key]);
      }
      index[key].items.push(component);
    });
    return groups;
  }
  function matches(text) {
    if (!state.query) return true;
    return String(text || '').toLowerCase().indexOf(state.query) !== -1;
  }
  function tokenMatches(token) {
    return matches(token.name) || matches(token.value) || matches(token.dark_value) || matches(token.description) || matches(token.category);
  }
  function componentMatches(component) {
    if (matches(component.name) || matches(component.id) || matches(component.category) || matches(component.description)) return true;
    return (component.states || []).some(function (item) {
      return matches(item.name) || matches(item.description) || matches(item.html);
    });
  }
  function parseHash() {
    var raw = (location.hash || '').replace(/^#/, '');
    if (!raw) return null;
    var parts = raw.split('/');
    if (parts[0] === 'tokens') return {kind: 'tokens', category: parts[1] || 'all'};
    if (parts[0] === 'components') return {kind: 'components'};
    if (parts[0] === 'component' && parts[1]) return {kind: 'component', id: decodeURIComponent(parts[1])};
    return null;
  }
  function defaultView() {
    if ((state.manifest.tokens || []).length) return {kind: 'tokens', category: firstTokenCategory()};
    if ((state.manifest.components || []).length) return {kind: 'component', id: state.manifest.components[0].id};
    return {kind: 'tokens', category: 'all'};
  }
  function hashFor(view) {
    if (view.kind === 'tokens') return '#tokens/' + view.category;
    if (view.kind === 'components') return '#components';
    return '#component/' + encodeURIComponent(view.id);
  }
  function setHash(view, replace) {
    var next = hashFor(view);
    if (location.hash === next) return;
    if (replace) history.replaceState(null, '', next);
    else location.hash = next;
  }
  function previewNode(token) {
    var box = document.createElement('div');
    box.className = 'ds-token-preview ' + token.category;
    var value = activeValue(token);
    if (token.category === 'typography') {
      box.textContent = 'Aa Bb Cc';
      if (token.name.indexOf('size') !== -1) box.style.fontSize = value;
      else if (token.name.indexOf('line') !== -1) box.style.lineHeight = value;
      else box.style.fontFamily = value;
    } else if (token.category === 'spacing') {
      var bar = document.createElement('span');
      bar.style.width = value;
      box.appendChild(bar);
    } else if (token.category === 'radius') {
      box.style.borderRadius = value;
    } else if (token.category === 'shadow') {
      box.style.boxShadow = value;
    } else {
      box.textContent = value;
    }
    return box;
  }
  function nameButton(token) {
    var name = document.createElement('button');
    name.type = 'button';
    name.className = 'ds-token-name';
    name.textContent = token.name;
    name.title = tr('ds.copyName');
    name.addEventListener('click', function () {
      copyText(token.name).then(function () { say(tr('ds.copied')); }).catch(function () { say(tr('ds.copyFailed'), false); });
    });
    return name;
  }
  function renderTokenCategory(category, items) {
    var group = document.createElement('section');
    group.className = 'ds-group';
    if (category) {
      var heading = document.createElement('h3');
      heading.textContent = categoryLabel(category) + ' (' + items.length + ')';
      group.appendChild(heading);
    }
    if (category === 'color' || (!category && items[0] && items[0].category === 'color')) {
      var grid = document.createElement('div');
      grid.className = 'ds-swatch-grid';
      items.forEach(function (token) {
        var card = document.createElement('article');
        card.className = 'ds-swatch';
        var chip = document.createElement('div');
        chip.className = 'ds-swatch-chip';
        chip.style.background = activeValue(token);
        card.appendChild(chip);
        card.appendChild(nameButton(token));
        var value = document.createElement('p');
        value.className = 'ds-token-value';
        value.textContent = activeValue(token);
        card.appendChild(value);
        grid.appendChild(card);
      });
      group.appendChild(grid);
      return group;
    }
    var list = document.createElement('div');
    list.className = 'ds-row-list';
    items.forEach(function (token) {
      var row = document.createElement('article');
      row.className = 'ds-token-row';
      row.appendChild(previewNode(token));
      var meta = document.createElement('div');
      meta.appendChild(nameButton(token));
      if (token.description) {
        var desc = document.createElement('p');
        desc.className = 'ds-token-desc';
        desc.textContent = token.description;
        meta.appendChild(desc);
      }
      row.appendChild(meta);
      var value = document.createElement('p');
      value.className = 'ds-token-value';
      value.textContent = activeValue(token);
      row.appendChild(value);
      list.appendChild(row);
    });
    group.appendChild(list);
    return group;
  }
  function renderTokens(view) {
    var root = $('ds-token-groups');
    var list = $('ds-component-list');
    root.textContent = '';
    list.textContent = '';
    var cats = view.category === 'all' ? CATEGORIES : [view.category];
    var shown = 0;
    cats.forEach(function (category) {
      var items = tokensOf(category).filter(tokenMatches);
      if (!items.length) return;
      shown += items.length;
      root.appendChild(renderTokenCategory(view.category === 'all' ? category : category, items));
    });
    var head = $('ds-stage-head');
    head.textContent = '';
    var title = document.createElement('h2');
    title.textContent = view.category === 'all' ? tr('ds.allTokens') : categoryLabel(view.category);
    head.appendChild(title);
    var meta = document.createElement('p');
    meta.className = 'ds-stage-meta';
    meta.textContent = tr('ds.tokens') + ' · ' + shown;
    head.appendChild(meta);
    if (!shown) {
      var empty = document.createElement('p');
      empty.className = 'ds-empty-filter';
      empty.textContent = tr('ds.noResults');
      root.appendChild(empty);
    }
  }
  function previewUrl(componentId, index) {
    return '/ds/preview/' + encodeURIComponent(componentId) + '/' + index + '?theme=' + encodeURIComponent(state.theme);
  }
  function sizeFrame(frame) {
    try {
      var doc = frame.contentDocument;
      if (!doc || !doc.body) return;
      var height = Math.max(doc.body.scrollHeight, doc.documentElement ? doc.documentElement.scrollHeight : 0);
      frame.style.height = Math.max(56, height) + 'px';
    } catch (error) {}
  }
  function renderState(component, item, index) {
    var block = document.createElement('article');
    block.className = 'ds-state';
    var head = document.createElement('div');
    head.className = 'ds-state-head';
    var label = document.createElement('strong');
    label.textContent = item.name;
    head.appendChild(label);
    var actions = document.createElement('div');
    actions.className = 'ds-state-actions';
    var toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.textContent = tr('ds.showHtml');
    var copy = document.createElement('button');
    copy.type = 'button';
    copy.textContent = tr('ds.copyHtml');
    actions.appendChild(toggle);
    actions.appendChild(copy);
    head.appendChild(actions);
    block.appendChild(head);
    if (item.description) {
      var desc = document.createElement('p');
      desc.className = 'ds-token-desc';
      desc.textContent = item.description;
      block.appendChild(desc);
    }
    var frame = document.createElement('iframe');
    frame.className = 'ds-frame';
    frame.title = component.name + ' · ' + item.name;
    frame.src = previewUrl(component.id, index);
    frame.addEventListener('load', function () {
      sizeFrame(frame);
      setTimeout(function () { sizeFrame(frame); }, 50);
    });
    block.appendChild(frame);
    var html = document.createElement('pre');
    html.className = 'ds-html';
    html.textContent = item.html;
    block.appendChild(html);
    toggle.addEventListener('click', function () {
      var open = html.classList.toggle('open');
      toggle.textContent = open ? tr('ds.hideHtml') : tr('ds.showHtml');
    });
    copy.addEventListener('click', function () {
      copyText(item.html).then(function () { say(tr('ds.copied')); }).catch(function () { say(tr('ds.copyFailed'), false); });
    });
    return block;
  }
  function renderComponent(view) {
    var root = $('ds-token-groups');
    var list = $('ds-component-list');
    root.textContent = '';
    list.textContent = '';
    var component = (state.manifest.components || []).filter(function (item) { return item.id === view.id; })[0];
    var head = $('ds-stage-head');
    head.textContent = '';
    if (!component) {
      head.innerHTML = '';
      var missing = document.createElement('p');
      missing.className = 'ds-empty-filter';
      missing.textContent = tr('ds.noResults');
      list.appendChild(missing);
      return;
    }
    var title = document.createElement('h2');
    title.textContent = component.name;
    head.appendChild(title);
    var meta = document.createElement('div');
    meta.className = 'ds-stage-meta';
    if (component.category) {
      var badge = document.createElement('span');
      badge.className = 'ds-badge';
      badge.textContent = component.category;
      meta.appendChild(badge);
    }
    var count = document.createElement('span');
    count.textContent = tr('ds.statesN', {n: (component.states || []).length});
    meta.appendChild(count);
    head.appendChild(meta);
    if (component.description) {
      var desc = document.createElement('p');
      desc.className = 'ds-token-desc';
      desc.textContent = component.description;
      head.appendChild(desc);
    }
    var grid = document.createElement('div');
    grid.className = 'ds-state-grid';
    var shown = 0;
    (component.states || []).forEach(function (item, index) {
      if (!(matches(item.name) || matches(item.description) || matches(item.html) || matches(component.name))) return;
      shown += 1;
      grid.appendChild(renderState(component, item, index));
    });
    list.appendChild(grid);
    if (!shown) {
      var empty = document.createElement('p');
      empty.className = 'ds-empty-filter';
      empty.textContent = tr('ds.noResults');
      list.appendChild(empty);
    }
  }
  function renderAllComponents() {
    var root = $('ds-token-groups');
    var list = $('ds-component-list');
    root.textContent = '';
    list.textContent = '';
    var head = $('ds-stage-head');
    head.textContent = '';
    var title = document.createElement('h2');
    title.textContent = tr('ds.allComponents');
    head.appendChild(title);
    var items = (state.manifest.components || []).filter(componentMatches);
    var meta = document.createElement('p');
    meta.className = 'ds-stage-meta';
    meta.textContent = tr('ds.components') + ' · ' + items.length;
    head.appendChild(meta);
    var grid = document.createElement('div');
    grid.className = 'ds-overview';
    items.forEach(function (component) {
      var link = document.createElement('a');
      link.href = '#component/' + encodeURIComponent(component.id);
      var name = document.createElement('strong');
      name.textContent = component.name;
      link.appendChild(name);
      var info = document.createElement('span');
      info.className = 'ds-token-desc';
      info.textContent = (component.category ? component.category + ' · ' : '') + tr('ds.statesN', {n: (component.states || []).length});
      link.appendChild(info);
      grid.appendChild(link);
    });
    list.appendChild(grid);
    if (!items.length) {
      var empty = document.createElement('p');
      empty.className = 'ds-empty-filter';
      empty.textContent = tr('ds.noResults');
      list.appendChild(empty);
    }
  }
  function navLink(href, label, count, current) {
    var link = document.createElement('a');
    link.href = href;
    var text = document.createElement('span');
    text.textContent = label;
    link.appendChild(text);
    if (count != null) {
      var badge = document.createElement('span');
      badge.className = 'ds-count';
      badge.textContent = String(count);
      link.appendChild(badge);
    }
    if (current) link.setAttribute('aria-current', 'page');
    link.addEventListener('click', function () { closeMenu(); });
    return link;
  }
  function renderSidebar() {
    var nav = $('ds-nav');
    nav.textContent = '';
    var tokens = state.manifest.tokens || [];
    var components = state.manifest.components || [];
    if (tokens.length) {
      var tokenSection = document.createElement('section');
      tokenSection.className = 'ds-nav-section';
      var tokenHead = document.createElement('h2');
      tokenHead.textContent = tr('ds.tokens');
      tokenSection.appendChild(tokenHead);
      var visibleTokens = tokens.filter(tokenMatches);
      if (!state.query || visibleTokens.length) {
        tokenSection.appendChild(navLink('#tokens/all', tr('ds.allTokens'), visibleTokens.length, state.view.kind === 'tokens' && state.view.category === 'all'));
      }
      CATEGORIES.forEach(function (category) {
        var items = tokensOf(category).filter(tokenMatches);
        if (!items.length) return;
        tokenSection.appendChild(navLink('#tokens/' + category, categoryLabel(category), items.length, state.view.kind === 'tokens' && state.view.category === category));
      });
      nav.appendChild(tokenSection);
    }
    if (components.length) {
      var compSection = document.createElement('section');
      compSection.className = 'ds-nav-section';
      var compHead = document.createElement('h2');
      compHead.textContent = tr('ds.components');
      compSection.appendChild(compHead);
      var visibleComps = components.filter(componentMatches);
      if (!state.query || visibleComps.length) {
        compSection.appendChild(navLink('#components', tr('ds.allComponents'), visibleComps.length, state.view.kind === 'components'));
      }
      componentGroups().forEach(function (group) {
        var items = group.items.filter(componentMatches);
        if (!items.length) return;
        var label = document.createElement('div');
        label.className = 'ds-nav-group';
        label.textContent = group.name + ' (' + items.length + ')';
        compSection.appendChild(label);
        items.forEach(function (component) {
          compSection.appendChild(navLink('#component/' + encodeURIComponent(component.id), component.name, (component.states || []).length, state.view.kind === 'component' && state.view.id === component.id));
        });
      });
      nav.appendChild(compSection);
    }
  }
  function renderStage() {
    if (!state.manifest || !state.view) return;
    if (state.view.kind === 'tokens') renderTokens(state.view);
    else if (state.view.kind === 'components') renderAllComponents();
    else renderComponent(state.view);
    renderSidebar();
  }
  function applyTheme(theme) {
    state.theme = theme;
    document.documentElement.setAttribute('data-theme', theme);
    $('ds-theme-light').setAttribute('aria-pressed', theme === 'light' ? 'true' : 'false');
    $('ds-theme-dark').setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
    if (state.manifest) renderStage();
  }
  function closeMenu() {
    $('ds-sidebar').classList.remove('open');
    $('ds-menu').setAttribute('aria-expanded', 'false');
  }
  function syncTopHeight() {
    var top = document.querySelector('.ds-top');
    if (!top) return;
    document.documentElement.style.setProperty('--ds-top', Math.ceil(top.getBoundingClientRect().height) + 'px');
  }
  if (window.ResizeObserver) {
    var topBar = document.querySelector('.ds-top');
    if (topBar) new ResizeObserver(syncTopHeight).observe(topBar);
  }
  function showEmpty() {
    $('ds-shell').hidden = false;
    $('ds-sidebar').hidden = true;
    $('ds-empty').hidden = false;
    $('ds-content').hidden = true;
    $('ds-theme').hidden = true;
    $('ds-menu').hidden = true;
    $('ds-search').disabled = true;
    syncTopHeight();
  }
  function showManifest(manifest) {
    state.manifest = manifest;
    $('ds-shell').hidden = false;
    $('ds-sidebar').hidden = false;
    $('ds-empty').hidden = true;
    $('ds-content').hidden = false;
    $('ds-menu').hidden = false;
    $('ds-search').disabled = false;
    syncTopHeight();
    $('ds-name').textContent = manifest.name || tr('ds.titleShort');
    var bits = [];
    if (manifest.version) bits.push(tr('ds.version', {version: manifest.version}));
    if (manifest.source) bits.push(tr('ds.source', {source: manifest.source}));
    if (manifest.updated_at) bits.push(tr('ds.updated', {time: manifest.updated_at}));
    $('ds-meta').textContent = bits.join(' · ');
    var dark = (manifest.themes || []).indexOf('dark') !== -1;
    $('ds-theme').hidden = !dark;
    state.view = parseHash() || defaultView();
    setHash(state.view, true);
    renderStage();
  }
  function syncFromHash() {
    if (!state.manifest) return;
    state.view = parseHash() || defaultView();
    renderStage();
  }
  $('ds-theme-light').addEventListener('click', function () { applyTheme('light'); });
  $('ds-theme-dark').addEventListener('click', function () { applyTheme('dark'); });
  $('ds-search').addEventListener('input', function () {
    state.query = $('ds-search').value.trim().toLowerCase();
    if (state.manifest) renderStage();
  });
  $('ds-menu').addEventListener('click', function () {
    var open = !$('ds-sidebar').classList.contains('open');
    $('ds-sidebar').classList.toggle('open', open);
    $('ds-menu').setAttribute('aria-expanded', open ? 'true' : 'false');
  });
  window.addEventListener('hashchange', syncFromHash);
  window.addEventListener('resize', syncTopHeight);
  document.addEventListener('DOMContentLoaded', syncTopHeight);
  document.documentElement.setAttribute('data-theme', 'light');
  syncTopHeight();
  fetch('/ds/design-system.json', {headers: {'Accept': 'application/json'}}).then(function (response) {
    if (response.status === 404) {
      showEmpty();
      return null;
    }
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  }).then(function (manifest) {
    if (manifest) showManifest(manifest);
  }).catch(function () {
    showEmpty();
    say(tr('ds.loadFailed'), false);
  });
})();
