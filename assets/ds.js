(function () {
  var CATEGORIES = ['color', 'typography', 'spacing', 'radius', 'shadow', 'other'];
  var state = {manifest: null, theme: 'light'};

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
  function previewNode(token) {
    var box = document.createElement('div');
    box.className = 'ds-token-preview ' + token.category;
    var value = activeValue(token);
    if (token.category === 'color') {
      box.style.background = value;
    } else if (token.category === 'typography') {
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
  function renderTokens(manifest) {
    var root = $('ds-token-groups');
    root.textContent = '';
    CATEGORIES.forEach(function (category) {
      var items = (manifest.tokens || []).filter(function (token) { return token.category === category; });
      if (!items.length) return;
      var group = document.createElement('div');
      group.className = 'ds-group';
      var heading = document.createElement('h3');
      heading.textContent = categoryLabel(category);
      group.appendChild(heading);
      var grid = document.createElement('div');
      grid.className = 'ds-token-grid';
      items.forEach(function (token) {
        var card = document.createElement('article');
        card.className = 'ds-token';
        card.appendChild(previewNode(token));
        var name = document.createElement('button');
        name.type = 'button';
        name.className = 'ds-token-name';
        name.textContent = token.name;
        name.title = tr('ds.copyName');
        name.addEventListener('click', function () {
          copyText(token.name).then(function () { say(tr('ds.copied')); }).catch(function () { say(tr('ds.copyFailed'), false); });
        });
        card.appendChild(name);
        var value = document.createElement('p');
        value.className = 'ds-token-value';
        value.textContent = activeValue(token);
        card.appendChild(value);
        if (token.description) {
          var desc = document.createElement('p');
          desc.className = 'ds-token-desc';
          desc.textContent = token.description;
          card.appendChild(desc);
        }
        grid.appendChild(card);
      });
      group.appendChild(grid);
      root.appendChild(group);
    });
  }
  function previewUrl(componentId, index) {
    return '/ds/preview/' + encodeURIComponent(componentId) + '/' + index + '?theme=' + encodeURIComponent(state.theme);
  }
  function renderComponents(manifest) {
    var nav = $('ds-nav');
    var list = $('ds-component-list');
    nav.textContent = '';
    list.textContent = '';
    var components = manifest.components || [];
    nav.hidden = components.length === 0;
    components.forEach(function (component) {
      var link = document.createElement('a');
      link.href = '#component-' + component.id;
      link.textContent = component.category ? component.category + ' · ' + component.name : component.name;
      nav.appendChild(link);
      var section = document.createElement('article');
      section.className = 'ds-component';
      section.id = 'component-' + component.id;
      var title = document.createElement('h3');
      title.textContent = component.name;
      section.appendChild(title);
      if (component.description) {
        var desc = document.createElement('p');
        desc.className = 'ds-comp-desc';
        desc.textContent = component.description;
        section.appendChild(desc);
      }
      (component.states || []).forEach(function (item, index) {
        var block = document.createElement('div');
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
          var stateDesc = document.createElement('p');
          stateDesc.className = 'ds-token-desc';
          stateDesc.textContent = item.description;
          block.appendChild(stateDesc);
        }
        var frame = document.createElement('iframe');
        frame.className = 'ds-frame';
        frame.title = component.name + ' · ' + item.name;
        frame.src = previewUrl(component.id, index);
        frame.addEventListener('load', function () {
          try {
            var doc = frame.contentDocument;
            if (doc && doc.body) frame.style.height = Math.max(88, doc.body.scrollHeight + 8) + 'px';
          } catch (error) {}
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
        section.appendChild(block);
      });
      list.appendChild(section);
    });
  }
  function applyTheme(theme) {
    state.theme = theme;
    $('ds-theme-light').setAttribute('aria-pressed', theme === 'light' ? 'true' : 'false');
    $('ds-theme-dark').setAttribute('aria-pressed', theme === 'dark' ? 'true' : 'false');
    if (!state.manifest) return;
    renderTokens(state.manifest);
    document.querySelectorAll('.ds-frame').forEach(function (frame) {
      var src = frame.getAttribute('src') || '';
      frame.src = src.replace(/theme=[^&]*/, 'theme=' + encodeURIComponent(theme));
    });
  }
  function showEmpty() {
    $('ds-empty').hidden = false;
    $('ds-content').hidden = true;
    $('ds-theme').hidden = true;
  }
  function showManifest(manifest) {
    state.manifest = manifest;
    $('ds-empty').hidden = true;
    $('ds-content').hidden = false;
    $('ds-name').textContent = manifest.name || tr('ds.titleShort');
    var bits = [];
    if (manifest.version) bits.push(tr('ds.version', {version: manifest.version}));
    if (manifest.source) bits.push(tr('ds.source', {source: manifest.source}));
    if (manifest.updated_at) bits.push(tr('ds.updated', {time: manifest.updated_at}));
    $('ds-meta').textContent = bits.join(' · ');
    var dark = (manifest.themes || []).indexOf('dark') !== -1;
    $('ds-theme').hidden = !dark;
    renderTokens(manifest);
    renderComponents(manifest);
  }
  $('ds-theme-light').addEventListener('click', function () { applyTheme('light'); });
  $('ds-theme-dark').addEventListener('click', function () { applyTheme('dark'); });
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
