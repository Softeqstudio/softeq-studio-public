/* SofTeq Studio administration: confirmations, drag-and-drop ordering, image arranging. */
(function () {
  'use strict';

  var meta = document.querySelector('meta[name="csrf-token"]');
  var CSRF = meta ? meta.content : '';
  var toastEl = document.getElementById('toast');
  var toastTimer = null;

  function toast(message, isError) {
    if (!toastEl) return;
    toastEl.textContent = message;
    toastEl.className = 'toast show' + (isError ? ' error' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.className = 'toast'; }, 2200);
  }

  function postJSON(url, payload) {
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'X-CSRF-Token': CSRF,
        'X-Requested-With': 'fetch'
      },
      body: JSON.stringify(payload)
    }).then(function (res) {
      if (res.status === 401) { window.location.href = '/admin/login'; throw new Error('signed out'); }
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    });
  }

  // Confirmation prompts: <form data-confirm="..."> or <button data-confirm="...">
  document.addEventListener('submit', function (e) {
    var form = e.target;
    var message = (e.submitter && e.submitter.getAttribute('data-confirm')) || form.getAttribute('data-confirm');
    if (message && !window.confirm(message)) e.preventDefault();
  });

  // Copy-to-clipboard buttons
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-copy]');
    if (!btn) return;
    var url = window.location.origin + btn.getAttribute('data-copy');
    if (navigator.clipboard) {
      navigator.clipboard.writeText(url).then(function () { toast('Link copied'); });
    } else {
      window.prompt('Copy this link:', url);
    }
  });

  // ---- Saving order -------------------------------------------------------
  function idsOf(container) {
    return Array.prototype.filter.call(container.children, function (el) { return el.hasAttribute('data-id'); })
      .map(function (el) { return parseInt(el.getAttribute('data-id'), 10); });
  }

  function saveContainer(container) {
    if (!container) return;
    var root = container.closest('[data-zones]');
    var request;
    if (root) {
      var zones = Array.prototype.map.call(root.querySelectorAll('[data-zone]'), function (zone) {
        var gid = zone.getAttribute('data-group-id');
        return { group_id: gid ? parseInt(gid, 10) : null, image_ids: idsOf(zone) };
      });
      request = postJSON(root.getAttribute('data-url'), { zones: zones });
    } else if (container.getAttribute('data-url')) {
      request = postJSON(container.getAttribute('data-url'), { ids: idsOf(container) });
    }
    if (request) {
      request.then(function () { toast('Order saved'); })
        .catch(function () { toast('Could not save the order. Refresh and try again.', true); });
    }
  }

  // ---- Arrow buttons ------------------------------------------------------
  document.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-move]');
    if (!btn) return;
    var item = btn.closest('[data-id]');
    if (!item) return;
    var container = item.parentElement;
    var step = parseInt(btn.getAttribute('data-move'), 10);
    var sibling = step < 0 ? item.previousElementSibling : item.nextElementSibling;
    while (sibling && !sibling.hasAttribute('data-id')) {
      sibling = step < 0 ? sibling.previousElementSibling : sibling.nextElementSibling;
    }
    if (!sibling) return;
    if (step < 0) container.insertBefore(item, sibling);
    else container.insertBefore(sibling, item);
    saveContainer(container);
  });

  // ---- Move an image to another group via the select box ------------------
  document.addEventListener('change', function (e) {
    var select = e.target.closest('[data-move-group]');
    if (!select) return;
    var item = select.closest('[data-id]');
    var target = document.querySelector('[data-zone][data-group-id="' + select.value + '"]');
    if (!item || !target) return;
    target.appendChild(item);
    saveContainer(target);
  });

  // ---- Drag and drop ------------------------------------------------------
  var dragging = null;
  var origin = null;
  var originGroup = '';

  document.addEventListener('mousedown', function (e) {
    var handle = e.target.closest('[data-handle]');
    if (!handle) return;
    var item = handle.closest('[data-id]');
    if (item) item.setAttribute('draggable', 'true');
  });
  document.addEventListener('mouseup', function () {
    Array.prototype.forEach.call(document.querySelectorAll('[draggable="true"][data-id]'), function (el) {
      if (el !== dragging) el.removeAttribute('draggable');
    });
  });

  document.addEventListener('dragstart', function (e) {
    var item = e.target.closest && e.target.closest('[data-id][draggable="true"]');
    if (!item) return;
    dragging = item;
    origin = item.parentElement;
    originGroup = origin.getAttribute('data-sort-group') || '';
    item.classList.add('dragging');
    try {
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', item.getAttribute('data-id'));
    } catch (_) { /* some browsers restrict this */ }
  });

  function acceptingContainer(node) {
    var c = node.closest ? node.closest('[data-sortable],[data-zone]') : null;
    while (c) {
      var group = c.getAttribute('data-sort-group') || '';
      if (c === origin || (originGroup && group === originGroup)) return c;
      c = c.parentElement ? c.parentElement.closest('[data-sortable],[data-zone]') : null;
    }
    return null;
  }

  function insertionPoint(container, x, y) {
    var items = Array.prototype.filter.call(container.children, function (el) {
      return el.hasAttribute('data-id') && el !== dragging;
    });
    for (var i = 0; i < items.length; i++) {
      var r = items[i].getBoundingClientRect();
      var isRow = r.width > container.clientWidth * 0.7;
      if (isRow) {
        if (y < r.top + r.height / 2) return items[i];
      } else if (y < r.top || (y <= r.bottom && x < r.left + r.width / 2)) {
        return items[i];
      }
    }
    return null;
  }

  document.addEventListener('dragover', function (e) {
    if (!dragging) return;
    var container = acceptingContainer(e.target);
    if (!container || dragging.contains(container)) return;
    e.preventDefault();
    var before = insertionPoint(container, e.clientX, e.clientY);
    if (before) container.insertBefore(dragging, before);
    else container.appendChild(dragging);
  });

  document.addEventListener('drop', function (e) { if (dragging) e.preventDefault(); });

  document.addEventListener('dragend', function () {
    if (!dragging) return;
    var item = dragging;
    dragging = null;
    item.classList.remove('dragging');
    item.removeAttribute('draggable');
    saveContainer(item.parentElement);
    origin = null;
  });

  // Brand colour pickers, hex fields and live palette preview.
  var preview = document.getElementById('palette-preview');
  if (preview) {
    function luminance(hex) {
      var h = hex.replace('#', '');
      var r = parseInt(h.slice(0, 2), 16) / 255;
      var g = parseInt(h.slice(2, 4), 16) / 255;
      var b = parseInt(h.slice(4, 6), 16) / 255;
      function ch(c) { return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); }
      return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b);
    }
    function onColor(hex) { return luminance(hex) > 0.45 ? '#0b1b3a' : '#ffffff'; }
    function valid(hex) { return /^#[0-9a-fA-F]{6}$/.test(hex); }
    function applyPreview() {
      var map = {
        color_primary: '--brand',
        color_secondary: '--brand-dark',
        color_accent: '--accent',
        color_bg: '--bg',
        color_surface: '--surface',
        color_text: '--ink',
        color_muted: '--muted'
      };
      var values = {};
      document.querySelectorAll('[data-color-field]').forEach(function (field) {
        var hex = field.querySelector('[data-color-hex]');
        if (!hex || !valid(hex.value)) return;
        var key = hex.getAttribute('name');
        values[key] = hex.value.toLowerCase();
        if (map[key]) preview.style.setProperty(map[key], values[key]);
      });
      if (values.color_primary) preview.style.setProperty('--brand-on', onColor(values.color_primary));
      if (values.color_accent) preview.style.setProperty('--accent-on', onColor(values.color_accent));
      if (values.color_text) preview.style.setProperty('--ink', values.color_text);
    }
    document.querySelectorAll('[data-color-field]').forEach(function (field) {
      var picker = field.querySelector('[data-color-picker]');
      var hex = field.querySelector('[data-color-hex]');
      if (!picker || !hex) return;
      picker.addEventListener('input', function () {
        hex.value = picker.value;
        applyPreview();
      });
      hex.addEventListener('input', function () {
        if (valid(hex.value)) picker.value = hex.value;
        applyPreview();
      });
    });
    var reset = document.getElementById('reset-colours');
    if (reset) {
      reset.addEventListener('click', function () {
        document.querySelectorAll('[data-color-hex]').forEach(function (hex) {
          var def = hex.getAttribute('data-default');
          if (def) {
            hex.value = def;
            var picker = hex.parentElement.querySelector('[data-color-picker]');
            if (picker) picker.value = def;
          }
        });
        applyPreview();
      });
    }
    applyPreview();
  }
})();
