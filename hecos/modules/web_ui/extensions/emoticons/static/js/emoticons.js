/**
 * Hecos Modern Emoticon Picker
 * - Dark-glass Hecos theme with custom slim scrollbars
 * - Category tabs, Recents (localStorage), instant keyword search
 * - Switchable modern emoji packs: Twemoji (SVG), Noto Color Emoji (WebP), System
 * - Automatic graceful fallback to native Unicode glyph if offline
 * - Shift+Click inserts multiple emojis without closing
 * - Always inserts standard Unicode emoji characters into #user-input
 */
(function () {
  'use strict';

  const RECENT_KEY = 'hecos_emoji_recents_v1';
  const STYLE_KEY = 'hecos_emoji_style_v1';
  const MAX_RECENTS = 16;

  // Curated modern emoji catalog: [glyph, keywords]
  const CATEGORIES = [
    {
      id: 'recent',
      icon: 'fas fa-clock',
      labelKey: 'ext_emoticons_cat_recent',
      fallback: 'Recent',
      items: []
    },
    {
      id: 'smileys',
      icon: 'fas fa-face-smile',
      labelKey: 'ext_emoticons_cat_smileys',
      fallback: 'Smileys',
      items: [
        ['😀', 'grin happy'], ['😃', 'smile joy'], ['😄', 'laugh happy'], ['😁', 'beam grin'],
        ['😆', 'xd laugh'], ['😅', 'sweat relief'], ['🤣', 'rofl laugh'], ['😂', 'tears laugh'],
        ['🙂', 'slight smile'], ['🙃', 'upside down'], ['🫠', 'melting'], ['😉', 'wink'],
        ['😊', 'blush smile'], ['😇', 'angel halo'], ['🥰', 'love hearts'], ['😍', 'heart eyes love'],
        ['🤩', 'star struck wow'], ['😘', 'kiss heart'], ['😗', 'kiss'], ['😚', 'kiss blush'],
        ['😋', 'yum tasty'], ['😛', 'tongue'], ['😜', 'wink tongue'], ['🤪', 'crazy zany'],
        ['😝', 'squint tongue'], ['🤑', 'money rich'], ['🤗', 'hug'], ['🤭', 'giggle oops'],
        ['🫣', 'peeking shy'], ['🤫', 'shh quiet'], ['🤔', 'think'], ['🫡', 'salute respect'],
        ['🤐', 'zipper silent'], ['🤨', 'raised eyebrow'], ['😐', 'neutral'], ['😑', 'expressionless'],
        ['😶', 'no mouth'], ['🫥', 'dotted invisible'], ['😏', 'smirk'], ['😒', 'unamused'],
        ['🙄', 'eye roll'], ['😬', 'grimace awkward'], ['😮‍💨', 'exhale sigh'], ['🤥', 'liar'],
        ['😌', 'relieved calm'], ['😔', 'pensive sad'], ['😪', 'sleepy'], ['🤤', 'drool'],
        ['😴', 'sleep zzz'], ['😷', 'mask sick'], ['🤒', 'fever sick'], ['🤕', 'bandage hurt'],
        ['🤢', 'nausea sick'], ['🤮', 'vomit'], ['🤧', 'sneeze'], ['🥵', 'hot sweat'],
        ['🥶', 'cold freeze'], ['🥴', 'woozy dizzy'], ['😵', 'dizzy'], ['🤯', 'mind blown'],
        ['🤠', 'cowboy'], ['🥳', 'party celebrate'], ['🥸', 'disguise'], ['😎', 'cool sunglasses'],
        ['🤓', 'nerd glasses'], ['🧐', 'monocle inspect'], ['😕', 'confused'], ['🫤', 'diagonal unsure'],
        ['😟', 'worried'], ['🙁', 'frown sad'], ['☹️', 'sad'], ['😮', 'open mouth wow'],
        ['😯', 'hushed'], ['😲', 'astonished'], ['😳', 'flushed shy'], ['🥺', 'pleading puppy'],
        ['🥹', 'holding tears proud'], ['😦', 'frown open'], ['😧', 'anguished'], ['😨', 'fear'],
        ['😰', 'anxious sweat'], ['😥', 'sad sweat'], ['😢', 'cry tear'], ['😭', 'sob cry'],
        ['😱', 'scream'], ['😖', 'confounded'], ['😣', 'persevere'], ['😞', 'disappointed'],
        ['😓', 'downcast sweat'], ['😩', 'weary'], ['😫', 'tired'], ['🥱', 'yawn'],
        ['😤', 'steam angry'], ['😡', 'rage angry'], ['😠', 'angry'], ['🤬', 'cursing'],
        ['😈', 'devil smirk'], ['👿', 'imp angry'], ['💀', 'skull dead'], ['☠️', 'skull crossbones'],
        ['💩', 'poop'], ['🤡', 'clown'], ['👻', 'ghost'], ['👽', 'alien'],
        ['🤖', 'robot ai bot'], ['👾', 'space invader game'], ['😺', 'cat smile'], ['😸', 'cat grin'],
        ['😹', 'cat laugh'], ['😻', 'cat love'], ['😼', 'cat smirk'], ['😿', 'cat cry']
      ]
    },
    {
      id: 'people',
      icon: 'fas fa-hand-sparkles',
      labelKey: 'ext_emoticons_cat_people',
      fallback: 'Gestures',
      items: [
        ['👋', 'wave hello bye'], ['🤚', 'raised back hand'], ['🖐️', 'hand splay'], ['✋', 'stop hand'],
        ['👌', 'ok perfect'], ['🤌', 'italian pinched'], ['🤏', 'pinch small'], ['✌️', 'peace victory'],
        ['🤞', 'crossed fingers luck'], ['🫰', 'finger heart'], ['🤟', 'love you'], ['🤘', 'rock on'],
        ['🤙', 'call me shaka'], ['👈', 'point left'], ['👉', 'point right'], ['👆', 'point up'],
        ['👇', 'point down'], ['☝️', 'index up'], ['👍', 'thumbs up yes good'], ['👎', 'thumbs down no bad'],
        ['✊', 'fist'], ['👊', 'punch'], ['🤛', 'left fist'], ['🤜', 'right fist'],
        ['👏', 'clap applause'], ['🙌', 'raised hands celebrate'], ['🫶', 'heart hands love'], ['👐', 'open hands'],
        ['🤲', 'palms up'], ['🤝', 'handshake deal'], ['🙏', 'pray please thanks'], ['✍️', 'writing'],
        ['💪', 'muscle strong'], ['🦾', 'mechanical arm'], ['🧠', 'brain think smart'], ['👀', 'eyes look'],
        ['👁️', 'eye'], ['👂', 'ear listen'], ['🗣️', 'speaking voice'], ['👤', 'user silhouette'],
        ['👥', 'people group'], ['🫂', 'hug embrace'], ['🕺', 'dance man'], ['💃', 'dance woman'],
        ['🏃', 'run'], ['🚶', 'walk'], ['🧘', 'meditate zen'], ['🙋', 'raise hand'],
        ['🤦', 'facepalm'], ['🤷', 'shrug dunno'], ['🧑‍💻', 'developer coder'], ['🎨', 'artist palette']
      ]
    },
    {
      id: 'hearts',
      icon: 'fas fa-heart',
      labelKey: 'ext_emoticons_cat_hearts',
      fallback: 'Symbols',
      items: [
        ['❤️', 'red heart love'], ['🧡', 'orange heart'], ['💛', 'yellow heart'], ['💚', 'green heart'],
        ['💙', 'blue heart'], ['💜', 'purple heart'], ['🖤', 'black heart'], ['🤍', 'white heart'],
        ['🩷', 'pink heart'], ['🩵', 'light blue heart'], ['❤️‍🔥', 'heart fire passion'], ['💔', 'broken heart'],
        ['💖', 'sparkling heart'], ['💗', 'growing heart'], ['💓', 'beating heart'], ['💞', 'revolving hearts'],
        ['💕', 'two hearts'], ['💌', 'love letter'], ['💋', 'kiss mark'], ['💯', 'hundred perfect'],
        ['✨', 'sparkles magic'], ['⭐', 'star'], ['🌟', 'glowing star'], ['💫', 'dizzy star'],
        ['🔥', 'fire lit hot'], ['⚡', 'bolt lightning fast'], ['💥', 'boom explosion'], ['💢', 'anger symbol'],
        ['💦', 'sweat drops water'], ['💤', 'zzz sleep'], ['🎵', 'music note'], ['🎶', 'music notes'],
        ['✅', 'check yes done'], ['❌', 'cross no wrong'], ['⚠️', 'warning alert'], ['❓', 'question'],
        ['❗', 'exclamation'], ['💬', 'speech bubble chat'], ['💭', 'thought bubble'], ['🔔', 'bell notify'],
        ['🔇', 'muted silent'], ['🔊', 'loud speaker audio'], ['♻️', 'recycle'], ['♾️', 'infinity']
      ]
    },
    {
      id: 'nature',
      icon: 'fas fa-paw',
      labelKey: 'ext_emoticons_cat_nature',
      fallback: 'Nature',
      items: [
        ['🐱', 'cat kitty'], ['🐈', 'cat'], ['🐈‍⬛', 'black cat'], ['🐶', 'dog puppy'],
        ['🦊', 'fox'], ['🐺', 'wolf'], ['🦁', 'lion'], ['🐯', 'tiger'],
        ['🐻', 'bear'], ['🐼', 'panda'], ['🐨', 'koala'], ['🐸', 'frog'],
        ['🐵', 'monkey'], ['🙈', 'see no evil'], ['🙉', 'hear no evil'], ['🙊', 'speak no evil'],
        ['🦉', 'owl'], ['🦅', 'eagle'], ['🦋', 'butterfly'], ['🐝', 'bee'],
        ['🐬', 'dolphin'], ['🐳', 'whale'], ['🐙', 'octopus'], ['🦈', 'shark'],
        ['🌸', 'cherry blossom'], ['🌹', 'rose flower'], ['🌻', 'sunflower'], ['🌿', 'herb leaf'],
        ['🍀', 'four leaf clover luck'], ['🌲', 'tree pine'], ['🌵', 'cactus'], ['🍄', 'mushroom'],
        ['☀️', 'sun sunny'], ['🌙', 'moon crescent'], ['🌈', 'rainbow'], ['☁️', 'cloud'],
        ['⛈️', 'storm thunder'], ['❄️', 'snow flake'], ['🌊', 'wave ocean'], ['🌍', 'earth globe']
      ]
    },
    {
      id: 'food',
      icon: 'fas fa-mug-hot',
      labelKey: 'ext_emoticons_cat_food',
      fallback: 'Food',
      items: [
        ['☕', 'coffee espresso'], ['🍵', 'tea'], ['🥤', 'drink cup'], ['🍺', 'beer'],
        ['🍷', 'wine'], ['🥂', 'champagne cheers'], ['🍸', 'cocktail'], ['🧃', 'juice'],
        ['🍕', 'pizza'], ['🍔', 'burger'], ['🍟', 'fries'], ['🌭', 'hotdog'],
        ['🌮', 'taco'], ['🍣', 'sushi'], ['🍜', 'ramen noodles'], ['🍝', 'pasta spaghetti'],
        ['🥗', 'salad'], ['🥪', 'sandwich'], ['🧀', 'cheese'], ['🥐', 'croissant'],
        ['🍰', 'cake'], ['🎂', 'birthday cake'], ['🍫', 'chocolate'], ['🍪', 'cookie'],
        ['🍦', 'ice cream'], ['🍩', 'donut'], ['🍓', 'strawberry'], ['🍎', 'apple'],
        ['🍌', 'banana'], ['🥑', 'avocado'], ['🍋', 'lemon'], ['🍒', 'cherries']
      ]
    },
    {
      id: 'tech',
      icon: 'fas fa-rocket',
      labelKey: 'ext_emoticons_cat_tech',
      fallback: 'Tech & Fun',
      items: [
        ['🚀', 'rocket launch'], ['✈️', 'airplane travel'], ['🚗', 'car auto'], ['🏎️', 'race car'],
        ['🏍️', 'motorcycle'], ['🚲', 'bicycle'], ['🚢', 'ship'], ['🏠', 'house home'],
        ['🎉', 'party popper tada'], ['🎊', 'confetti'], ['🎈', 'balloon'], ['🎁', 'gift present'],
        ['🏆', 'trophy win'], ['🥇', 'gold medal'], ['🎯', 'target bullseye'], ['🎮', 'gamepad video game'],
        ['🎲', 'dice'], ['🎬', 'clapper movie'], ['🎧', 'headphones music'], ['🎤', 'microphone'],
        ['💻', 'laptop computer'], ['🖥️', 'desktop monitor'], ['📱', 'phone mobile'], ['⌨️', 'keyboard'],
        ['🖱️', 'mouse'], ['📷', 'camera photo'], ['🎥', 'video camera'], ['📡', 'satellite antenna'],
        ['🔋', 'battery'], ['🔌', 'plug power'], ['🛠️', 'tools wrench'], ['⚙️', 'gear settings'],
        ['💡', 'lightbulb idea'], ['🔬', 'microscope science'], ['🧬', 'dna'], ['🔒', 'lock security']
      ]
    },
    {
      id: 'objects',
      icon: 'fas fa-icons',
      labelKey: 'ext_emoticons_cat_objects',
      fallback: 'Objects',
      items: [
        ['📄', 'document page'], ['📁', 'folder'], ['📂', 'open folder'], ['📊', 'chart bar'],
        ['📈', 'chart up'], ['📉', 'chart down'], ['📌', 'pushpin pin'], ['📎', 'paperclip attach'],
        ['✏️', 'pencil edit'], ['📝', 'memo note'], ['📚', 'books'], ['📖', 'open book'],
        ['🔍', 'search magnifier'], ['🧭', 'compass'], ['⏰', 'alarm clock'], ['⌛', 'hourglass time'],
        ['📅', 'calendar'], ['💰', 'money bag'], ['💳', 'credit card'], ['💎', 'gem diamond'],
        ['🔑', 'key'], ['🪄', 'magic wand'], ['🧩', 'puzzle piece'], ['🧲', 'magnet'],
        ['🇮🇹', 'italy flag'], ['🇬🇧', 'uk flag english'], ['🇺🇸', 'usa flag'], ['🇪🇸', 'spain flag'],
        ['🇫🇷', 'france flag'], ['🇩🇪', 'germany flag'], ['🇯🇵', 'japan flag'], ['🇪🇺', 'eu flag']
      ]
    }
  ];

  // Build flat search list with deduplication
  const ALL_ITEMS = [];
  const SEEN = new Set();
  CATEGORIES.forEach((cat) => {
    if (cat.id === 'recent') return;
    cat.items.forEach((entry) => {
      if (SEEN.has(entry[0])) return;
      SEEN.add(entry[0]);
      ALL_ITEMS.push({ glyph: entry[0], keywords: entry[1], cat: cat.id });
    });
  });

  function _tr(key, fallback) {
    const val = window.I18N && window.I18N[key];
    return (val && val !== key) ? val : fallback;
  }

  function _loadStyle() {
    try {
      const s = localStorage.getItem(STYLE_KEY);
      if (s === 'twemoji' || s === 'noto' || s === 'system') return s;
    } catch (_) {}
    return 'twemoji';
  }

  function _saveStyle(style) {
    try { localStorage.setItem(STYLE_KEY, style); } catch (_) {}
  }

  function _loadRecents() {
    try {
      const raw = localStorage.getItem(RECENT_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr.filter((g) => typeof g === 'string') : [];
    } catch (_) {
      return [];
    }
  }

  function _pushRecent(glyph) {
    const next = [glyph, ..._loadRecents().filter((g) => g !== glyph)].slice(0, MAX_RECENTS);
    try { localStorage.setItem(RECENT_KEY, JSON.stringify(next)); } catch (_) {}
  }

  function _glyphToHex(glyph, stripFe0f) {
    const cps = [];
    for (const ch of glyph) {
      const cp = ch.codePointAt(0);
      if (stripFe0f && cp === 0xfe0f) continue;
      cps.push(cp.toString(16));
    }
    return cps.join(stripFe0f ? '-' : '_');
  }

  function _emojiImgUrl(glyph, style) {
    if (style === 'twemoji') {
      // Twemoji omits trailing/standalone fe0f unless ZWJ sequence requires it
      const hasZwj = glyph.includes('\u200d');
      const hex = _glyphToHex(glyph, !hasZwj);
      return `https://cdn.jsdelivr.net/gh/jdecked/twemoji@15.1.0/assets/svg/${hex}.svg`;
    }
    if (style === 'noto') {
      const hex = _glyphToHex(glyph, true).replace(/-/g, '_');
      return `https://fonts.gstatic.com/s/e/notoemoji/latest/${hex}/512.webp`;
    }
    return '';
  }

  function _renderGlyphNode(targetEl, glyph, style) {
    targetEl.textContent = '';
    if (style === 'system') {
      targetEl.textContent = glyph;
      return;
    }
    const url = _emojiImgUrl(glyph, style);
    if (!url) {
      targetEl.textContent = glyph;
      return;
    }
    const img = document.createElement('img');
    img.className = 'emoji-img';
    img.src = url;
    img.alt = glyph;
    img.loading = 'lazy';
    img.decoding = 'async';
    img.draggable = false;
    img.onerror = () => {
      // Instant fallback to native Unicode glyph if CDN is unreachable or codepoint missing
      targetEl.textContent = glyph;
    };
    targetEl.appendChild(img);
  }

  function _findLabel(glyph) {
    const found = ALL_ITEMS.find((x) => x.glyph === glyph);
    return found ? found.keywords.split(' ')[0] : '';
  }

  let _activeCat = 'smileys';
  let _searchQuery = '';
  let _style = _loadStyle();
  let _pickerEl = null;

  function _updatePreview(glyph) {
    if (!_pickerEl) return;
    const gEl = _pickerEl.querySelector('.emoji-preview-glyph');
    const nEl = _pickerEl.querySelector('.emoji-preview-name');
    if (!gEl || !nEl) return;
    if (!glyph) {
      gEl.textContent = '';
      nEl.textContent = _tr('ext_emoticons_hint', 'Click to insert · Shift+Click for more');
      return;
    }
    _renderGlyphNode(gEl, glyph, _style);
    const label = _findLabel(glyph);
    nEl.textContent = label ? `:${label}:` : glyph;
  }

  function _insertEmoji(glyph, keepOpen) {
    _pushRecent(glyph);
    const input = document.getElementById('user-input');
    if (input) {
      const start = typeof input.selectionStart === 'number' ? input.selectionStart : input.value.length;
      const end = typeof input.selectionEnd === 'number' ? input.selectionEnd : input.value.length;
      const text = input.value;
      input.value = text.substring(0, start) + glyph + text.substring(end);
      const caret = start + glyph.length;
      input.selectionStart = input.selectionEnd = caret;
      if (typeof window.autoResize === 'function') window.autoResize(input);
      if (typeof window.updateSendBtnState === 'function') window.updateSendBtnState();
      input.focus();
    }
    if (!keepOpen && _pickerEl) {
      _pickerEl.classList.remove('active');
    } else if (_activeCat === 'recent' && !_searchQuery) {
      _renderGrid();
    }
  }

  function _renderGrid() {
    const grid = document.getElementById('emoticon-picker-grid');
    if (!grid) return;
    grid.innerHTML = '';

    const q = _searchQuery.trim().toLowerCase();
    let entries = [];
    let sectionTitle = '';

    if (q) {
      entries = ALL_ITEMS.filter((it) => it.keywords.includes(q) || it.glyph.includes(q));
      sectionTitle = `${_tr('ext_emoticons_search_results', 'Results')} (${entries.length})`;
    } else if (_activeCat === 'recent') {
      const recents = _loadRecents();
      entries = recents.map((g) => ({ glyph: g, keywords: _findLabel(g) }));
      sectionTitle = _tr('ext_emoticons_cat_recent', 'Recent');
    } else {
      const cat = CATEGORIES.find((c) => c.id === _activeCat) || CATEGORIES[1];
      entries = cat.items.map((pair) => ({ glyph: pair[0], keywords: pair[1] }));
      sectionTitle = _tr(cat.labelKey, cat.fallback);
    }

    const labelEl = document.createElement('div');
    labelEl.className = 'emoji-section-label';
    labelEl.textContent = sectionTitle;
    grid.appendChild(labelEl);

    if (!entries.length) {
      const empty = document.createElement('div');
      empty.className = 'emoji-empty-state';
      empty.textContent = q
        ? _tr('ext_emoticons_no_results', 'No emojis found')
        : _tr('ext_emoticons_no_recent', 'No recent emojis yet');
      grid.appendChild(empty);
      return;
    }

    const frag = document.createDocumentFragment();
    entries.forEach((it) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'emoji-btn';
      btn.setAttribute('aria-label', it.keywords || it.glyph);
      _renderGlyphNode(btn, it.glyph, _style);
      btn.addEventListener('mouseenter', () => _updatePreview(it.glyph));
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        _insertEmoji(it.glyph, e.shiftKey);
      });
      frag.appendChild(btn);
    });
    grid.appendChild(frag);
  }

  function _syncTabs() {
    if (!_pickerEl) return;
    _pickerEl.querySelectorAll('.emoji-tab-btn').forEach((b) => {
      b.classList.toggle('active', !_searchQuery && b.dataset.cat === _activeCat);
    });
  }

  function _syncStyleButtons() {
    if (!_pickerEl) return;
    _pickerEl.querySelectorAll('.emoji-style-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.style === _style);
    });
  }

  function _positionPicker() {
    if (!_pickerEl) return;
    const btn = document.querySelector('.emoji-trigger-btn');
    const margin = 10;
    const pw = _pickerEl.offsetWidth || 344;
    const ph = _pickerEl.offsetHeight || 390;

    if (!btn) {
      _pickerEl.style.left = `${Math.max(margin, window.innerWidth - pw - margin)}px`;
      _pickerEl.style.bottom = '72px';
      _pickerEl.style.top = 'auto';
      return;
    }
    const r = btn.getBoundingClientRect();
    let left = r.left - Math.round(pw / 2) + Math.round(r.width / 2);
    left = Math.max(margin, Math.min(window.innerWidth - pw - margin, left));

    let bottom = window.innerHeight - r.top + 8;
    if (window.innerHeight - bottom - ph < margin) {
      // Fall back below trigger if viewport is very short
      _pickerEl.style.bottom = 'auto';
      _pickerEl.style.top = `${Math.max(margin, Math.min(window.innerHeight - ph - margin, r.bottom + 8))}px`;
    } else {
      _pickerEl.style.top = 'auto';
      _pickerEl.style.bottom = `${Math.round(bottom)}px`;
    }
    _pickerEl.style.left = `${Math.round(left)}px`;
  }

  function initEmoticonPicker() {
    if (document.getElementById('emoticon-picker')) {
      _pickerEl = document.getElementById('emoticon-picker');
      return;
    }

    const container = document.createElement('div');
    container.id = 'emoticon-picker';
    container.setAttribute('role', 'dialog');
    container.setAttribute('aria-label', _tr('ext_emoticons_title', 'Emoticons'));

    // Header
    const header = document.createElement('div');
    header.className = 'emoji-picker-header';
    const title = document.createElement('div');
    title.className = 'emoji-picker-title';
    title.innerHTML = `<i class="fas fa-face-smile"></i><span>${_tr('ext_emoticons_title', 'Emoji')}</span>`;
    const closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'emoji-close-btn';
    closeBtn.title = _tr('webui_chat_toolbar_close', 'Close');
    closeBtn.innerHTML = '<i class="fas fa-times"></i>';
    closeBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      container.classList.remove('active');
    });
    header.appendChild(title);
    header.appendChild(closeBtn);
    container.appendChild(header);

    // Search
    const searchWrap = document.createElement('div');
    searchWrap.className = 'emoji-search-wrap';
    const sIcon = document.createElement('i');
    sIcon.className = 'fas fa-search emoji-search-icon';
    const sInput = document.createElement('input');
    sInput.type = 'text';
    sInput.id = 'emoji-search-input';
    sInput.placeholder = _tr('ext_emoticons_search_ph', 'Search emoji...');
    sInput.autocomplete = 'off';
    const sClear = document.createElement('button');
    sClear.type = 'button';
    sClear.className = 'emoji-search-clear';
    sClear.title = _tr('ext_emoticons_clear_search', 'Clear search');
    sClear.innerHTML = '<i class="fas fa-times"></i>';
    sInput.addEventListener('input', () => {
      _searchQuery = sInput.value;
      sClear.classList.toggle('visible', _searchQuery.length > 0);
      _syncTabs();
      _renderGrid();
    });
    sClear.addEventListener('click', (e) => {
      e.stopPropagation();
      sInput.value = '';
      _searchQuery = '';
      sClear.classList.remove('visible');
      _syncTabs();
      _renderGrid();
      sInput.focus();
    });
    searchWrap.appendChild(sIcon);
    searchWrap.appendChild(sInput);
    searchWrap.appendChild(sClear);
    container.appendChild(searchWrap);

    // Tabs
    const tabs = document.createElement('div');
    tabs.className = 'emoji-tabs';
    CATEGORIES.forEach((cat) => {
      const tb = document.createElement('button');
      tb.type = 'button';
      tb.className = 'emoji-tab-btn';
      tb.dataset.cat = cat.id;
      tb.title = _tr(cat.labelKey, cat.fallback);
      tb.innerHTML = `<i class="${cat.icon}"></i>`;
      tb.addEventListener('click', (e) => {
        e.stopPropagation();
        _activeCat = cat.id;
        _searchQuery = '';
        sInput.value = '';
        sClear.classList.remove('visible');
        _syncTabs();
        _renderGrid();
        const grid = document.getElementById('emoticon-picker-grid');
        if (grid) grid.scrollTop = 0;
      });
      tabs.appendChild(tb);
    });
    container.appendChild(tabs);

    // Grid
    const grid = document.createElement('div');
    grid.id = 'emoticon-picker-grid';
    grid.addEventListener('mouseleave', () => _updatePreview(''));
    container.appendChild(grid);

    // Footer (hover preview + style switcher)
    const footer = document.createElement('div');
    footer.className = 'emoji-picker-footer';
    const preview = document.createElement('div');
    preview.className = 'emoji-preview-info';
    preview.innerHTML = '<span class="emoji-preview-glyph"></span><span class="emoji-preview-name"></span>';

    const styleSwitch = document.createElement('div');
    styleSwitch.className = 'emoji-style-switch';
    [
      { id: 'twemoji', label: 'Twemoji', tip: 'Twemoji (Vector SVG)' },
      { id: 'noto', label: 'Noto', tip: 'Google Noto Color Emoji' },
      { id: 'system', label: 'OS', tip: 'Native System Emoji (Offline)' }
    ].forEach((opt) => {
      const sb = document.createElement('button');
      sb.type = 'button';
      sb.className = 'emoji-style-btn';
      sb.dataset.style = opt.id;
      sb.textContent = opt.label;
      sb.title = opt.tip;
      sb.addEventListener('click', (e) => {
        e.stopPropagation();
        _style = opt.id;
        _saveStyle(_style);
        _syncStyleButtons();
        _renderGrid();
        _updatePreview('');
      });
      styleSwitch.appendChild(sb);
    });

    footer.appendChild(preview);
    footer.appendChild(styleSwitch);
    container.appendChild(footer);

    document.body.appendChild(container);
    _pickerEl = container;

    if (_loadRecents().length > 0) _activeCat = 'recent';
    _syncTabs();
    _syncStyleButtons();
    _renderGrid();
    _updatePreview('');
  }

  window.toggleEmoticonPicker = function (event) {
    if (event) {
      event.stopPropagation();
      event.preventDefault();
    }
    if (!_pickerEl) initEmoticonPicker();
    if (!_pickerEl) return;

    const willOpen = !_pickerEl.classList.contains('active');
    _pickerEl.classList.toggle('active', willOpen);

    if (willOpen) {
      if (window.HecosTooltip && typeof window.HecosTooltip.hide === 'function') {
        window.HecosTooltip.hide(true);
      }
      _positionPicker();
      _renderGrid();
      const sInput = document.getElementById('emoji-search-input');
      if (sInput) setTimeout(() => sInput.focus({ preventScroll: true }), 40);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initEmoticonPicker);
  } else {
    initEmoticonPicker();
  }

  document.addEventListener('click', (e) => {
    if (_pickerEl && _pickerEl.classList.contains('active')) {
      if (!_pickerEl.contains(e.target) && !e.target.closest?.('.emoji-trigger-btn')) {
        _pickerEl.classList.remove('active');
      }
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && _pickerEl && _pickerEl.classList.contains('active')) {
      _pickerEl.classList.remove('active');
    }
  });

  window.addEventListener('resize', () => {
    if (_pickerEl && _pickerEl.classList.contains('active')) _positionPicker();
  });
})();
