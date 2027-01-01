(function () {
  var CATEGORIES = ['color', 'typography', 'spacing', 'radius', 'shadow', 'other'];
  var DEVICES = {
    phone: {w: 390, h: 844},
    tablet: {w: 768, h: 1024},
    desktop: {w: 1280, h: 800}
  };
  var state = {
    manifest: null,
    tab: 'components',
    item: '',
    device: 'phone',
    theme: 'light',
    query: '',
    composing: false,
    frameKey: ''
  };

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
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var area = document.createElement('textarea');
      area.value = text;
      document.body.appendChild(area);
      area.select();
      try { document.execCommand('copy') ? resolve() : reject(); }
      catch (error) { reject(error); }
      document.body.removeChild(area);
    });
  }
  function activeValue(token) {
    if (state.theme === 'dark' && token.dark_value) return token.dark_value;
    return token.value;
  }
  function tokensOf(category) {
    return ((state.manifest && state.manifest.tokens) || []).filter(function (token) { return token.category === category; });
  }
  function components() { return (state.manifest && state.manifest.components) || []; }
  function tokens() { return (state.manifest && state.manifest.tokens) || []; }
  function matches(text) {
    if (!state.query) return true;
    return String(text || '').toLowerCase().indexOf(state.query) !== -1;
  }
  function componentMatches(component) {
    if (matches(component.name) || matches(component.id) || matches(component.category) || matches(component.description)) return true;
    return (component.states || []).some(function (item) {
      return matches(item.name) || matches(item.description);
    });
  }
  function tokenMatches(token) {
    return matches(token.name) || matches(token.value) || matches(token.dark_value) || matches(token.description) || matches(categoryLabel(token.category));
  }
  function firstComponentId() {
    var list = components();
    return list.length ? list[0].id : '';
  }
  function firstTokenCategory() {
    for (var i = 0; i < CATEGORIES.length; i++) {
      if (tokensOf(CATEGORIES[i]).length) return CATEGORIES[i];
    }
    return 'all';
  }
  function parseState() {
    var raw = (location.hash || '').replace(/^#/, '');
    var params = new URLSearchParams(raw.indexOf('=') !== -1 ? raw : location.search.replace(/^\?/, ''));
    var tab = params.get('tab');
    var item = params.get('item');
    var device = params.get('device');
    var mode = params.get('mode');
    if (tab === 'tokens' || tab === 'components') state.tab = tab;
    if (item) state.item = item;
    if (DEVICES[device]) state.device = device;
    if (mode === 'light' || mode === 'dark') state.theme = mode;
  }
  function writeState() {
    var params = new URLSearchParams();
    params.set('tab', state.tab);
    if (state.item) params.set('item', state.item);
    params.set('device', state.device);
    params.set('mode', state.theme);
    var next = '#' + params.toString();
    if (location.hash !== next) history.replaceState(null, '', next);
  }
  function currentComponent() {
    return components().filter(function (item) { return item.id === state.item; })[0] || null;
  }
  function ensureSelection() {
    if (state.tab === 'tokens') {
      if (state.item !== 'all' && CATEGORIES.indexOf(state.item) === -1) state.item = firstTokenCategory();
      if (state.item !== 'all' && !tokensOf(state.item).length) state.item = firstTokenCategory();
    } else {
      if (!currentComponent()) state.item = firstComponentId();
      state.tab = 'components';
    }
  }
  function applyShellTheme() {
    var dark = state.theme === 'dark' && state.manifest && (state.manifest.themes || []).indexOf('dark') !== -1;
    if (!dark) state.theme = 'light';
    document.documentElement.setAttribute('data-theme', state.theme);
    $('ds-theme-light').setAttribute('aria-pressed', state.theme === 'light' ? 'true' : 'false');
    $('ds-theme-dark').setAttribute('aria-pressed', state.theme === 'dark' ? 'true' : 'false');
  }
  function applyFrameTheme() {
    var frame = $('ds-sim-frame');
    try {
      if (frame.contentDocument && frame.contentDocument.documentElement) {
        frame.contentDocument.documentElement.setAttribute('data-theme', state.theme);
      }
    } catch (error) {}
    try {
      if (frame.contentWindow) frame.contentWindow.postMessage({type: 'ds-theme', theme: state.theme}, '*');
    } catch (error) {}
  }
  function layoutSim() {
    var wrap = $('ds-sim-wrap');
    var shell = $('ds-sim-shell');
    var frame = $('ds-sim-frame');
    if (wrap.hidden) return;
    var device = DEVICES[state.device] || DEVICES.phone;
    var availW = Math.max(120, wrap.clientWidth - 40);
    var availH = Math.max(120, wrap.clientHeight - 40);
    var scale = Math.min(1, availW / device.w, availH / device.h);
    var shownW = Math.round(device.w * scale);
    var shownH = Math.round(device.h * scale);
    shell.style.width = shownW + 'px';
    shell.style.height = shownH + 'px';
    frame.style.width = device.w + 'px';
    frame.style.height = device.h + 'px';
    frame.style.transform = 'scale(' + scale + ')';
    $('ds-readout').textContent = device.w + ' × ' + device.h + ' · ' + Math.round(scale * 100) + '%';
  }
  var TYPE_SENTENCE = '清晰克制的界面排版 · The quick brown fox jumps over the lazy dog 0123456789';
  var TYPE_PARAGRAPH = '好的设计系统让产品在每一次迭代中保持一致的阅读节奏与视觉层次。Good typography balances Chinese and English rhythm, line height, and contrast across both light and dark themes.';
  function applyTypeToken(node, token) {
    var value = activeValue(token);
    var name = String(token.name || '').toLowerCase();
    if (name.indexOf('size') !== -1) node.style.fontSize = value;
    else if (name.indexOf('weight') !== -1) node.style.fontWeight = value;
    else if (name.indexOf('line') !== -1 || name.indexOf('leading') !== -1) node.style.lineHeight = value;
    else node.style.fontFamily = value;
  }
  function typeSpecimen(token) {
    var box = document.createElement('div');
    box.className = 'ds-type-specimen';
    var sentence = document.createElement('p');
    sentence.className = 'ds-type-sentence';
    sentence.textContent = TYPE_SENTENCE;
    var paragraph = document.createElement('p');
    paragraph.className = 'ds-type-paragraph';
    paragraph.textContent = TYPE_PARAGRAPH;
    applyTypeToken(sentence, token);
    applyTypeToken(paragraph, token);
    box.appendChild(sentence);
    box.appendChild(paragraph);
    return box;
  }
  function previewNode(token) {
    var box = document.createElement('div');
    box.className = 'ds-token-preview ' + token.category;
    var value = activeValue(token);
    if (token.category === 'spacing') {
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
  function renderTokenBoard() {
    var root = $('ds-token-groups');
    root.textContent = '';
    var cats = state.item === 'all' ? CATEGORIES : [state.item];
    var shown = 0;
    cats.forEach(function (category) {
      var items = tokensOf(category).filter(tokenMatches);
      if (!items.length) return;
      shown += items.length;
      var group = document.createElement('section');
      group.className = 'ds-group';
      var heading = document.createElement('h3');
      heading.textContent = categoryLabel(category) + ' (' + items.length + ')';
      group.appendChild(heading);
      if (category === 'color') {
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
      } else {
        var list = document.createElement('div');
        list.className = 'ds-row-list';
        items.forEach(function (token) {
          var row = document.createElement('article');
          row.className = category === 'typography' ? 'ds-type-card' : 'ds-token-row';
          if (category === 'typography') row.appendChild(typeSpecimen(token));
          else row.appendChild(previewNode(token));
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
      }
      root.appendChild(group);
    });
    if (!shown) {
      var empty = document.createElement('p');
      empty.className = 'ds-empty-filter';
      empty.textContent = tr('ds.noResults');
      root.appendChild(empty);
    }
  }
  function renderCatalog() {
    var nav = $('ds-nav');
    nav.textContent = '';
    $('tab-components').textContent = tr('ds.componentsN', {n: components().length});
    $('tab-tokens').textContent = tr('ds.tokensN', {n: tokens().length});
    $('tab-components').setAttribute('aria-selected', state.tab === 'components' ? 'true' : 'false');
    $('tab-tokens').setAttribute('aria-selected', state.tab === 'tokens' ? 'true' : 'false');
    if (state.tab === 'tokens') {
      var visible = tokens().filter(tokenMatches);
      if (!state.query || visible.length) nav.appendChild(itemButton('all', tr('ds.allTokens'), visible.length, state.item === 'all'));
      CATEGORIES.forEach(function (category) {
        var items = tokensOf(category).filter(tokenMatches);
        if (!items.length) return;
        nav.appendChild(itemButton(category, categoryLabel(category), items.length, state.item === category));
      });
    } else {
      var groups = [];
      var index = {};
      components().filter(componentMatches).forEach(function (component) {
        var key = component.category || '';
        if (!index[key]) {
          index[key] = {name: key, items: []};
          groups.push(index[key]);
        }
        index[key].items.push(component);
      });
      groups.forEach(function (group) {
        if (group.name) {
          var label = document.createElement('div');
          label.className = 'cat-group';
          label.textContent = group.name;
          nav.appendChild(label);
        }
        group.items.forEach(function (component) {
          nav.appendChild(itemButton(component.id, component.name, (component.states || []).length, state.item === component.id));
        });
      });
    }
    if (!nav.childNodes.length) {
      var empty = document.createElement('p');
      empty.className = 'ds-empty-filter';
      empty.textContent = tr('ds.noResults');
      nav.appendChild(empty);
    }
  }
  function itemButton(id, label, count, current) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'cat-item';
    button.setAttribute('aria-current', current ? 'true' : 'false');
    var text = document.createElement('span');
    text.textContent = label;
    button.appendChild(text);
    var badge = document.createElement('span');
    badge.className = 'cat-count';
    badge.textContent = String(count);
    button.appendChild(badge);
    button.addEventListener('click', function () {
      state.item = id;
      closeMenu();
      render();
    });
    return button;
  }
  function renderHtmlDrawer() {
    var list = $('ds-html-list');
    list.textContent = '';
    var component = currentComponent();
    if (!component) return;
    (component.states || []).forEach(function (item) {
      var block = document.createElement('section');
      block.className = 'html-block';
      var head = document.createElement('div');
      head.className = 'html-block-head';
      var title = document.createElement('strong');
      title.textContent = item.name;
      var copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'icon-btn';
      copy.textContent = tr('ds.copyHtml');
      copy.addEventListener('click', function () {
        copyText(item.html).then(function () { say(tr('ds.copied')); }).catch(function () { say(tr('ds.copyFailed'), false); });
      });
      head.appendChild(title);
      head.appendChild(copy);
      block.appendChild(head);
      var pre = document.createElement('pre');
      pre.textContent = item.html;
      block.appendChild(pre);
      list.appendChild(block);
    });
  }
  function mountFrame() {
    var frame = $('ds-sim-frame');
    var key = state.item;
    if (state.frameKey === key && frame.getAttribute('src')) {
      applyFrameTheme();
      return;
    }
    state.frameKey = key;
    frame.onload = function () { applyFrameTheme(); };
    frame.src = '/ds/preview/' + encodeURIComponent(state.item) + '?theme=' + encodeURIComponent(state.theme);
  }
  function render() {
    if (!state.manifest) return;
    ensureSelection();
    applyShellTheme();
    writeState();
    renderCatalog();
    var componentMode = state.tab === 'components';
    $('ds-devices').hidden = !componentMode;
    $('ds-readout').hidden = !componentMode;
    $('ds-html').hidden = !componentMode;
    $('ds-sim-wrap').hidden = !componentMode;
    $('ds-token-groups').hidden = componentMode;
    if (componentMode) {
      var component = currentComponent();
      $('ds-stage-title').textContent = component ? component.name : tr('ds.components');
      Array.prototype.forEach.call($('ds-devices').querySelectorAll('button'), function (button) {
        button.setAttribute('aria-pressed', button.getAttribute('data-device') === state.device ? 'true' : 'false');
      });
      mountFrame();
      layoutSim();
      if (!$('ds-html-drawer').hidden) renderHtmlDrawer();
    } else {
      $('ds-html-drawer').hidden = true;
      $('ds-stage-title').textContent = state.item === 'all' ? tr('ds.allTokens') : categoryLabel(state.item);
      if (state.item !== 'all' && !categoryLabel(state.item)) $('ds-stage-title').textContent = tr('ds.tokens');
      renderTokenBoard();
    }
  }
  function closeMenu() {
    $('ds-sidebar').classList.remove('open');
    $('ds-menu').setAttribute('aria-expanded', 'false');
    $('ds-menu-stage').setAttribute('aria-expanded', 'false');
  }
  function showEmpty() {
    $('ds-empty').hidden = false;
    $('ds-stage-bar').hidden = true;
    $('ds-tabs').hidden = true;
    $('ds-search-wrap').hidden = true;
    $('ds-nav').hidden = true;
    $('ds-sim-wrap').hidden = true;
    $('ds-token-groups').hidden = true;
    $('ds-menu').hidden = true;
    $('ds-menu-stage').hidden = true;
  }
  function showManifest(manifest) {
    state.manifest = manifest;
    parseState();
    if (!state.item) {
      state.tab = components().length ? 'components' : 'tokens';
      state.item = state.tab === 'components' ? firstComponentId() : firstTokenCategory();
    }
    $('ds-empty').hidden = true;
    $('ds-stage-bar').hidden = false;
    $('ds-tabs').hidden = false;
    $('ds-search-wrap').hidden = false;
    $('ds-nav').hidden = false;
    $('ds-menu').hidden = false;
    $('ds-menu-stage').hidden = false;
    $('ds-pill').hidden = false;
    $('ds-pill-name').textContent = manifest.version ? manifest.name + ' ' + manifest.version : manifest.name;
    var accent = tokens().filter(function (token) { return token.category === 'color'; })[0];
    if (accent) $('ds-pill-dot').style.background = activeValue(accent);
    $('ds-theme').hidden = (manifest.themes || []).indexOf('dark') === -1;
    render();
  }

  $('tab-components').addEventListener('click', function () {
    state.tab = 'components';
    state.item = firstComponentId();
    render();
  });
  $('tab-tokens').addEventListener('click', function () {
    state.tab = 'tokens';
    state.item = firstTokenCategory();
    render();
  });
  Array.prototype.forEach.call($('ds-devices').querySelectorAll('button'), function (button) {
    button.addEventListener('click', function () {
      state.device = button.getAttribute('data-device');
      render();
    });
  });
  $('ds-theme-light').addEventListener('click', function () {
    state.theme = 'light';
    render();
  });
  $('ds-theme-dark').addEventListener('click', function () {
    state.theme = 'dark';
    render();
  });
  $('ds-search').addEventListener('compositionstart', function () { state.composing = true; });
  $('ds-search').addEventListener('compositionend', function () {
    state.composing = false;
    state.query = $('ds-search').value.trim().toLowerCase();
    if (state.manifest) renderCatalog();
    if (state.manifest && state.tab === 'tokens') renderTokenBoard();
  });
  $('ds-search').addEventListener('input', function (event) {
    if (state.composing || event.isComposing) return;
    state.query = $('ds-search').value.trim().toLowerCase();
    if (!state.manifest) return;
    renderCatalog();
    if (state.tab === 'tokens') renderTokenBoard();
  });
  $('ds-html').addEventListener('click', function () {
    var open = $('ds-html-drawer').hidden;
    $('ds-html-drawer').hidden = !open;
    if (open) renderHtmlDrawer();
  });
  $('ds-html-close').addEventListener('click', function () { $('ds-html-drawer').hidden = true; });
  function toggleMenu() {
    var open = !$('ds-sidebar').classList.contains('open');
    $('ds-sidebar').classList.toggle('open', open);
    $('ds-menu').setAttribute('aria-expanded', open ? 'true' : 'false');
    $('ds-menu-stage').setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  $('ds-menu').addEventListener('click', toggleMenu);
  $('ds-menu-stage').addEventListener('click', toggleMenu);
  window.addEventListener('resize', layoutSim);
  window.addEventListener('hashchange', function () {
    if (!state.manifest) return;
    parseState();
    render();
  });
  document.documentElement.setAttribute('data-theme', 'light');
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
