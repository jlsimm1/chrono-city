/**
 * CHRONO-CITY Adventure Engine (v1.0)
 * Data-driven SCUMM-style point-and-click engine that dynamically loads
 * any City Pack JSON conforming to packs/schema-v1.json.
 */

const SFX = (() => {
  let ctx = null;
  let enabled = true;
  let unlocked = false;
  let currentEra = 'present';
  let ambientGain = null;
  let ambientNodes = [];
  let ragTimer = null;

  function ensure(allowCreate = true) {
    if (!ctx && allowCreate) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) ctx = new AudioCtx();
    }
    if (ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    return ctx;
  }

  function stopAmbient() {
    if (ragTimer) {
      clearInterval(ragTimer);
      ragTimer = null;
    }
    ambientNodes.forEach(n => {
      try { if (n.stop) n.stop(); } catch (_) {}
      try { n.disconnect(); } catch (_) {}
    });
    ambientNodes = [];
    if (ambientGain && ctx) {
      try {
        ambientGain.gain.setTargetAtTime(0.0001, ctx.currentTime, 0.04);
      } catch (_) {}
    }
  }

  function startAmbient() {
    stopAmbient();
    if (!enabled || !unlocked) return;
    const c = ensure(true);
    if (!c) return;

    if (!ambientGain) {
      ambientGain = c.createGain();
      ambientGain.gain.setValueAtTime(0.0001, c.currentTime);
      ambientGain.connect(c.destination);
    }

    if (currentEra === 'present') {
      const filter = c.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(310, c.currentTime);
      filter.connect(ambientGain);

      const osc1 = c.createOscillator();
      osc1.type = 'sine';
      osc1.frequency.setValueAtTime(110, c.currentTime);

      const osc2 = c.createOscillator();
      osc2.type = 'triangle';
      osc2.frequency.setValueAtTime(165, c.currentTime);

      const subGain = c.createGain();
      subGain.gain.setValueAtTime(0.45, c.currentTime);

      const lfo = c.createOscillator();
      const lfoGain = c.createGain();
      lfo.frequency.setValueAtTime(0.22, c.currentTime);
      lfoGain.gain.setValueAtTime(0.004, c.currentTime);
      lfo.connect(lfoGain);
      lfoGain.connect(ambientGain.gain);

      osc1.connect(filter);
      osc2.connect(subGain);
      subGain.connect(filter);
      osc1.start();
      osc2.start();
      lfo.start();

      ambientGain.gain.setTargetAtTime(0.014, c.currentTime, 0.15);
      ambientNodes = [osc1, osc2, lfo, lfoGain, subGain, filter];
    } else {
      const filter = c.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(680, c.currentTime);
      filter.connect(ambientGain);

      const hum = c.createOscillator();
      hum.type = 'sine';
      hum.frequency.setValueAtTime(130.81, c.currentTime);
      const humGain = c.createGain();
      humGain.gain.setValueAtTime(0.38, c.currentTime);
      hum.connect(humGain);
      humGain.connect(filter);
      hum.start();

      ambientGain.gain.setTargetAtTime(0.016, c.currentTime, 0.15);
      ambientNodes = [hum, humGain, filter];

      const ragNotes = [261.63, 329.63, 392.0, 440.0, 349.23, 293.66, 392.0, 246.94];
      let stepIdx = 0;
      const playStrideNote = () => {
        if (!enabled || !unlocked || currentEra !== 'past') return;
        const nOsc = c.createOscillator();
        const nGain = c.createGain();
        nOsc.type = 'triangle';
        nOsc.frequency.setValueAtTime(ragNotes[stepIdx % ragNotes.length], c.currentTime);
        stepIdx += 1;
        nGain.gain.setValueAtTime(0.0001, c.currentTime);
        nGain.gain.linearRampToValueAtTime(0.55, c.currentTime + 0.02);
        nGain.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + 0.32);
        nOsc.connect(nGain);
        nGain.connect(filter);
        nOsc.start(c.currentTime);
        nOsc.stop(c.currentTime + 0.34);
      };
      playStrideNote();
      ragTimer = setInterval(playStrideNote, 420);
    }
  }

  function tone(freq, dur, type = 'square', vol = 0.06, delay = 0) {
    if (!enabled) return;
    const c = ensure(true);
    if (!c) return;
    const osc = c.createOscillator();
    const gain = c.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, c.currentTime + delay);
    gain.gain.setValueAtTime(vol, c.currentTime + delay);
    gain.gain.exponentialRampToValueAtTime(0.0001, c.currentTime + delay + dur);
    osc.connect(gain);
    gain.connect(c.destination);
    osc.start(c.currentTime + delay);
    osc.stop(c.currentTime + delay + dur);
  }

  return {
    unlock() {
      unlocked = true;
      ensure(true);
      if (enabled) startAmbient();
    },
    setEra(era) {
      const normalized = era === 'past' ? 'past' : 'present';
      if (currentEra === normalized && ambientNodes.length > 0) return;
      currentEra = normalized;
      if (unlocked && enabled) startAmbient();
    },
    toggle() {
      enabled = !enabled;
      if (enabled) {
        unlocked = true;
        startAmbient();
      } else {
        stopAmbient();
      }
      return enabled;
    },
    click() { tone(520, 0.05, 'triangle', 0.05); },
    pickup() {
      tone(523, 0.08, 'square', 0.05, 0);
      tone(659, 0.08, 'square', 0.05, 0.07);
      tone(784, 0.14, 'square', 0.05, 0.14);
    },
    error() {
      tone(190, 0.12, 'sawtooth', 0.06, 0);
      tone(150, 0.18, 'sawtooth', 0.06, 0.1);
    },
    warp() {
      if (!enabled) return;
      const c = ensure(true);
      if (!c) return;
      const t = c.currentTime;

      const osc1 = c.createOscillator();
      const gain1 = c.createGain();
      osc1.type = 'sine';
      osc1.frequency.setValueAtTime(180, t);
      osc1.frequency.exponentialRampToValueAtTime(1240, t + 0.22);
      osc1.frequency.exponentialRampToValueAtTime(330, t + 0.45);
      gain1.gain.setValueAtTime(0.001, t);
      gain1.gain.linearRampToValueAtTime(0.08, t + 0.04);
      gain1.gain.exponentialRampToValueAtTime(0.0001, t + 0.45);
      osc1.connect(gain1);
      gain1.connect(c.destination);
      osc1.start(t);
      osc1.stop(t + 0.46);

      const osc2 = c.createOscillator();
      const gain2 = c.createGain();
      osc2.type = 'triangle';
      osc2.frequency.setValueAtTime(360, t);
      osc2.frequency.exponentialRampToValueAtTime(1760, t + 0.22);
      osc2.frequency.exponentialRampToValueAtTime(440, t + 0.45);
      gain2.gain.setValueAtTime(0.001, t);
      gain2.gain.linearRampToValueAtTime(0.045, t + 0.05);
      gain2.gain.exponentialRampToValueAtTime(0.0001, t + 0.45);
      osc2.connect(gain2);
      gain2.connect(c.destination);
      osc2.start(t);
      osc2.stop(t + 0.46);
    },
    fanfare() {
      const notes = [523, 659, 784, 1046];
      notes.forEach((n, i) => tone(n, 0.18, 'square', 0.06, i * 0.12));
    }
  };
})();

const Engine = (() => {
  const SAVE_VERSION = 1;
  const SAVE_KEY_PREFIX = 'chrono_city_save_v1::';

  let pack = null;
  let state = null;
  let speechQueue = [];
  let safeDials = [0, 0, 0];
  let magnifyTimer = null;
  let copyFeedbackTimer = null;
  let chronoFlashTimer = null;
  let walkAnim = null;
  const sam = { x: 224, y: 356, dir: 1, frame: 'idle', screen: null };

  const dom = {
    corsBanner: document.getElementById('cors-banner'),
    brandTitle: document.getElementById('brand-title'),
    brandSub: document.getElementById('brand-sub'),
    toolbarControls: document.getElementById('toolbar-controls'),
    btnMenuToggle: document.getElementById('btn-menu-toggle'),
    packSelector: document.getElementById('pack-selector'),
    customPackInput: document.getElementById('custom-pack-input'),
    stageWrapper: document.getElementById('stage-wrapper'),
    bgPlateImg: document.getElementById('bg-plate-img'),
    sceneSvg: document.getElementById('scene-svg'),
    chronoFlash: document.getElementById('chrono-flash'),
    hotspotOverlay: document.getElementById('hotspot-overlay'),
    btnMagnify: document.getElementById('btn-magnify'),
    sceneTitle: document.getElementById('scene-title'),
    sceneSub: document.getElementById('scene-sub'),
    speechText: document.getElementById('speech-text'),
    btnNextLine: document.getElementById('btn-next-line'),
    dialogueDrawer: document.getElementById('dialogue-drawer'),
    sentenceBar: document.getElementById('sentence-bar'),
    verbGrid: document.getElementById('verb-grid'),
    mobileVerbStrip: document.getElementById('mobile-verb-strip'),
    inventoryGrid: document.getElementById('inventory-grid'),
    invHint: document.getElementById('inv-hint'),
    safeModal: document.getElementById('safe-modal'),
    safeModalTitle: document.getElementById('safe-modal-title'),
    safeModalDesc: document.getElementById('safe-modal-desc'),
    safeFeedback: document.getElementById('safe-feedback'),
    jsonModal: document.getElementById('json-modal'),
    jsonViewer: document.getElementById('json-viewer'),
    copyDebugFeedback: document.getElementById('copy-debug-feedback'),
    resetModal: document.getElementById('reset-modal'),
    resetModalDesc: document.getElementById('reset-modal-desc'),
    victoryModal: document.getElementById('victory-modal'),
    victoryHeading: document.getElementById('victory-heading'),
    victorySummary: document.getElementById('victory-summary'),
    victoryHook: document.getElementById('victory-hook'),
  };

  function createFreshState() {
    return {
      screen: 'present_plaza',
      verb: 'smart',
      selectedItem: null,
      inventory: ['item_quarter'],
      flags: {
        SHADOWBOX_GREASED: false,
        HAS_TOOK_GREASE: false,
        HAS_TOOK_EMBLEM: false,
        HAS_TOOK_BEARING: false,
        HAS_TOOK_RAG: false,
        HAS_TOOK_PAIL: false,
        CHRONO_UNLOCKED: false,
        SEEN_SHOWROOM_INTRO: false,
        KNOWS_SPEAKEASY_PASSWORD: false,
        FLAG_PIN_CLEANED: false,
        WORLD_TREE_MOVED: false,
        KNOWS_SAFE_COMBO: false,
        FLAG_SEATING_FIXED: false,
        FLAG_REFRESHMENTS_DELIVERED: false,
        FLAG_CHARTER_RETRIEVED: false,
        TIMELINE_RESTORED: false,
      }
    };
  }

  function getSaveKey(packId) {
    return `${SAVE_KEY_PREFIX}${packId}`;
  }

  function buildSavePayload() {
    return {
      save_version: SAVE_VERSION,
      pack_id: pack.pack_id,
      updated_at: new Date().toISOString(),
      screen: state.screen,
      inventory: state.inventory.slice(),
      flags: { ...state.flags },
    };
  }

  function saveState() {
    if (!pack || !state || !pack.pack_id) return;
    try {
      localStorage.setItem(getSaveKey(pack.pack_id), JSON.stringify(buildSavePayload()));
    } catch (err) {
      console.warn('Unable to save progress:', err);
    }
  }

  function loadSavedState(loadedPack) {
    const fresh = createFreshState();
    if (!loadedPack || !loadedPack.pack_id) {
      return { state: fresh, restored: false };
    }
    try {
      const raw = localStorage.getItem(getSaveKey(loadedPack.pack_id));
      if (!raw) return { state: fresh, restored: false };
      const saved = JSON.parse(raw);
      if (!saved || typeof saved !== 'object') return { state: fresh, restored: false };
      if (saved.pack_id && saved.pack_id !== loadedPack.pack_id) {
        return { state: fresh, restored: false };
      }

      const savedFlags = saved.flags && typeof saved.flags === 'object' && !Array.isArray(saved.flags)
        ? saved.flags
        : {};
      const mergedFlags = { ...fresh.flags, ...savedFlags };

      const validItems = loadedPack.items || {};
      let mergedInventory = fresh.inventory.filter(id => Object.prototype.hasOwnProperty.call(validItems, id));
      if (Array.isArray(saved.inventory)) {
        const seen = new Set();
        mergedInventory = saved.inventory.filter(id => {
          if (typeof id !== 'string' || !Object.prototype.hasOwnProperty.call(validItems, id) || seen.has(id)) {
            return false;
          }
          seen.add(id);
          return true;
        });
      }

      const validScreens = loadedPack.screens || {};
      let mergedScreen = Object.prototype.hasOwnProperty.call(validScreens, fresh.screen)
        ? fresh.screen
        : Object.keys(validScreens)[0] || fresh.screen;
      if (typeof saved.screen === 'string' && Object.prototype.hasOwnProperty.call(validScreens, saved.screen)) {
        mergedScreen = saved.screen;
      }
      if (mergedScreen.startsWith('past_') && !mergedFlags.CHRONO_UNLOCKED) {
        mergedScreen = Object.prototype.hasOwnProperty.call(validScreens, 'present_plaza')
          ? 'present_plaza'
          : Object.keys(validScreens)[0] || fresh.screen;
      }

      return {
        state: {
          ...fresh,
          screen: mergedScreen,
          inventory: mergedInventory,
          flags: mergedFlags,
        },
        restored: true,
      };
    } catch (err) {
      console.warn('Invalid saved progress; starting fresh:', err);
      return { state: fresh, restored: false };
    }
  }

  function setFlag(flagName, value = true) {
    state.flags[flagName] = value;
    saveState();
  }

  function esc(str) {
    return String(str || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function hasItem(id) {
    return state.inventory.includes(id);
  }

  function addItem(id) {
    if (!hasItem(id)) {
      state.inventory.push(id);
      SFX.pickup();
      renderInventory();
      saveState();
    }
  }

  function removeItem(id) {
    state.inventory = state.inventory.filter(x => x !== id);
    if (state.selectedItem === id) state.selectedItem = null;
    renderInventory();
    saveState();
  }

  function itemName(id) {
    return pack.items[id]?.name || id;
  }

  function say(speaker, text) {
    speechQueue = [];
    dom.btnNextLine.style.display = 'none';
    renderSpeechLine({ speaker, text });
  }

  function queueLines(lines, onDone) {
    speechQueue = lines.slice();
    const step = () => {
      if (!speechQueue.length) {
        dom.btnNextLine.style.display = 'none';
        if (onDone) onDone();
        return;
      }
      const next = speechQueue.shift();
      renderSpeechLine(next);
      if (speechQueue.length > 0 || onDone) {
        dom.btnNextLine.style.display = 'inline-block';
        dom.btnNextLine.onclick = () => {
          SFX.click();
          step();
        };
      } else {
        dom.btnNextLine.style.display = 'none';
      }
    };
    step();
  }

  function renderSpeechLine(line) {
    const sp = line.speaker || 'Narrator';
    const cls = sp.toLowerCase() === 'sam' ? 'sam' : sp.toLowerCase() === 'narrator' ? 'narrator' : '';
    dom.speechText.innerHTML = `<span class="speaker-tag ${cls}">${esc(sp)}</span>${esc(line.text)}`;
  }

  function closeDialogue() {
    dom.dialogueDrawer.classList.remove('open');
    dom.dialogueDrawer.innerHTML = '';
  }

  function openRalphDialogue() {
    const f = state.flags;
    const host = pack.templates.FOUNDING_EVENT_NODE.historical_payload.host_npc;
    const dlg = pack.dialogue.ralph_hay;
    const solvedCount = [f.FLAG_SEATING_FIXED, f.FLAG_REFRESHMENTS_DELIVERED, f.FLAG_CHARTER_RETRIEVED].filter(Boolean).length;

    say(host.name, solvedCount > 0 ? dlg.greeting_progress : dlg.greeting_default);
    dom.dialogueDrawer.innerHTML = '';

    // Victory check option
    if (f.FLAG_SEATING_FIXED && f.FLAG_REFRESHMENTS_DELIVERED && hasItem('item_blank_charter') && !f.TIMELINE_RESTORED) {
      const winBtn = document.createElement('button');
      winBtn.className = 'dialogue-option';
      winBtn.style.borderLeftColor = '#69db7c';
      winBtn.textContent = `★ "Good news, ${host.name}. Everything is ready — here's the signed-ready charter!"`;
      winBtn.onclick = () => {
        closeDialogue();
        triggerVictory();
      };
      dom.dialogueDrawer.appendChild(winBtn);
    }

    dlg.options.forEach(opt => {
      if (opt.hide_if && f[opt.hide_if]) return;
      const btn = document.createElement('button');
      btn.className = 'dialogue-option';
      btn.textContent = `"${opt.label}"`;
      btn.onclick = () => {
        SFX.click();
        closeDialogue();
        queueLines(opt.lines, () => {
          if (!state.flags.TIMELINE_RESTORED) openRalphDialogue();
        });
      };
      dom.dialogueDrawer.appendChild(btn);
    });

    const bye = document.createElement('button');
    bye.className = 'dialogue-option';
    bye.textContent = '"I\'ll let you sweat in peace." (Leave conversation)';
    bye.onclick = () => {
      SFX.click();
      closeDialogue();
      say('Sam', 'Time to get to work.');
    };
    dom.dialogueDrawer.appendChild(bye);
    dom.dialogueDrawer.classList.add('open');
  }

  function triggerVictory() {
    setFlag('TIMELINE_RESTORED', true);
    removeItem('item_blank_charter');
    SFX.fanfare();
    updateBadges();
    queueLines(pack.dialogue.victory, () => {
      goToScreen('present_plaza', true);
      const lm = pack.city_metadata.threatened_modern_landmark.real_name;
      dom.victoryHeading.textContent = `${pack.city_metadata.city_name}, ${pack.city_metadata.state_region} — Timeline Restored!`;
      dom.victorySummary.textContent = `The ${lm} shimmers back onto the ${pack.city_metadata.eras.present_year} skyline! You solved all four modular templates using real local history.`;
      dom.victoryHook.textContent = pack.act2_hook;
      dom.victoryModal.classList.add('open');
    });
  }

  function setVerb(v) {
    state.verb = v;
    if (v !== 'use' && v !== 'give' && v !== 'combine') {
      state.selectedItem = null;
    }
    document.querySelectorAll('.verb-btn, .mobile-verb-btn').forEach(b => {
      b.classList.toggle('selected', b.dataset.verb === v);
    });
    renderInventory();
    updateSentence();
  }

  function updateSentence(hoverName = '') {
    const verbLabels = {
      smart: 'Smart Action',
      look: 'Look at',
      talk: 'Talk to',
      pickup: 'Pick up',
      use: 'Use',
      open: 'Open',
      give: 'Give',
      combine: 'Combine'
    };
    let text = verbLabels[state.verb] || 'Action';
    if (state.selectedItem) {
      const prep = state.verb === 'give' ? 'to' : state.verb === 'combine' ? 'with' : 'on';
      text = `${verbLabels[state.verb === 'smart' ? 'use' : state.verb]} ${itemName(state.selectedItem)} ${prep} ${hoverName || '...'}`;
    } else if (hoverName) {
      text = `${text}: ${hoverName}`;
    } else {
      text = `${text} — click any highlighted character, prop, or inventory item.`;
    }
    dom.sentenceBar.textContent = text;
  }

  function updateBadges() {
    const f = state.flags;
    document.getElementById('badge-time').classList.toggle('done', f.CHRONO_UNLOCKED);
    document.getElementById('badge-seating').classList.toggle('done', f.FLAG_SEATING_FIXED);
    document.getElementById('badge-drinks').classList.toggle('done', f.FLAG_REFRESHMENTS_DELIVERED);
    document.getElementById('badge-charter').classList.toggle('done', f.FLAG_CHARTER_RETRIEVED);

    const pastYear = pack.city_metadata.eras.past_year;
    const presentYear = pack.city_metadata.eras.present_year;
    document.getElementById('nav-present_plaza').textContent = `${presentYear} Plaza`;
    document.getElementById('nav-present_alley').textContent = `${presentYear} Alley`;
    document.getElementById('nav-past_hub').textContent = `${f.CHRONO_UNLOCKED ? '⏱ ' : '🔒 '}${pastYear} Hub`;
    document.getElementById('nav-past_alley').textContent = `${f.CHRONO_UNLOCKED ? '⏱ ' : '🔒 '}${pastYear} Alley`;

    ['present_plaza', 'present_alley', 'past_hub', 'past_alley'].forEach(id => {
      const btn = document.getElementById(`nav-${id}`);
      btn.classList.toggle('active', state.screen === id);
      const isPast = id.startsWith('past_');
      btn.classList.toggle('locked', isPast && !f.CHRONO_UNLOCKED);
    });
  }

  function triggerChronoFlash() {
    if (!dom.chronoFlash) return;
    if (chronoFlashTimer) clearTimeout(chronoFlashTimer);
    dom.chronoFlash.classList.remove('active');
    void dom.chronoFlash.offsetWidth;
    dom.chronoFlash.classList.add('active');
    chronoFlashTimer = setTimeout(() => {
      dom.chronoFlash.classList.remove('active');
      chronoFlashTimer = null;
    }, 460);
  }

  function cancelWalk() {
    if (walkAnim && walkAnim.rafId) {
      cancelAnimationFrame(walkAnim.rafId);
    }
    walkAnim = null;
    sam.frame = 'idle';
  }

  function goToScreen(screenId, silent = false) {
    if (screenId.startsWith('past_') && !state.flags.CHRONO_UNLOCKED) {
      SFX.error();
      say('Sam', `The Chrono-Booth is locked! I need a physical ${pack.city_metadata.eras.past_year} artifact (${pack.city_metadata.anchor_item_name}) to jump back in time.`);
      return;
    }
    cancelWalk();
    const eraChanged = (state.screen.startsWith('past_') !== screenId.startsWith('past_'));
    state.screen = screenId;
    sam.screen = null;
    clearHotspotMagnifier();
    closeDialogue();
    SFX.setEra(screenId.startsWith('past_') ? 'past' : 'present');
    if (eraChanged) {
      triggerChronoFlash();
    }
    if (!silent) {
      if (eraChanged) SFX.warp();
      else SFX.click();
    }
    renderScene();
    updateBadges();

    if (screenId === 'past_hub' && !state.flags.SEEN_SHOWROOM_INTRO) {
      state.flags.SEEN_SHOWROOM_INTRO = true;
      queueLines(pack.dialogue.showroom_intro);
    }
    saveState();
  }

  function renderInventory() {
    dom.inventoryGrid.innerHTML = '';
    if (!state.inventory.length) {
      dom.inventoryGrid.innerHTML = '<div style="color:var(--text-muted);font-size:0.8rem;">Empty pockets.</div>';
      return;
    }
    state.inventory.forEach(id => {
      const it = pack.items[id];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'inv-item' + (state.selectedItem === id ? ' selected' : '');
      btn.innerHTML = `<span class="inv-icon">${it.icon}</span><span>${esc(it.name)}</span>`;
      btn.onmouseenter = () => updateSentence(it.name);
      btn.onmouseleave = () => updateSentence();
      btn.onclick = () => handleInventoryClick(id);
      dom.inventoryGrid.appendChild(btn);
    });
  }

  function handleInventoryClick(id) {
    SFX.click();
    if (state.verb === 'look') {
      say('Sam', pack.items[id].desc);
      return;
    }
    if (state.selectedItem && state.selectedItem !== id) {
      // Attempt combination
      const pair = [state.selectedItem, id].sort().join('+');
      if (pair === 'item_timken_bearing+item_timken_grease') {
        removeItem('item_timken_bearing');
        addItem('item_greased_bearing');
        state.selectedItem = null;
        setVerb('smart');
        say('Sam', `Nice! Coated the ${itemName('item_timken_bearing')} with ${itemName('item_timken_grease')} to make a ${itemName('item_greased_bearing')}!`);
        return;
      }
      SFX.error();
      say('Sam', `Combining ${itemName(state.selectedItem)} with ${itemName(id)} doesn't do anything useful.`);
      state.selectedItem = null;
      renderInventory();
      updateSentence();
      return;
    }
    state.selectedItem = state.selectedItem === id ? null : id;
    if (state.selectedItem && state.verb === 'smart') {
      dom.invHint.textContent = `Selected: ${itemName(id)} — click a scene target or another item`;
    } else {
      dom.invHint.textContent = 'Click an item to use or combine';
    }
    renderInventory();
    updateSentence();
  }

  // Safe Modal Logic
  function openSafeModal() {
    const safeInfo = pack.templates.FOUNDING_EVENT_NODE.historical_payload.locked_container;
    dom.safeModalTitle.textContent = `${safeInfo.name} (${safeInfo.local_connection})`;
    dom.safeModalDesc.textContent = state.flags.KNOWS_SAFE_COMBO
      ? `Estate Ledger Clue: Dial ${safeInfo.combination_code} (${safeInfo.combination_lore}).`
      : `Locked solid! Clue: "${safeInfo.combination_lore}." (Find the estate lockbox in ${pack.city_metadata.eras.present_year} to get the exact numbers!)`;
    dom.safeFeedback.textContent = '';
    updateSafeDialDisplay();
    dom.safeModal.classList.add('open');
  }

  function updateSafeDialDisplay() {
    safeDials.forEach((v, idx) => {
      document.getElementById(`dial-${idx}`).textContent = String(v).padStart(2, '0');
    });
  }

  function trySafeCombo() {
    const target = pack.templates.FOUNDING_EVENT_NODE.historical_payload.locked_container.combination_digits;
    if (safeDials[0] === target[0] && safeDials[1] === target[1] && safeDials[2] === target[2]) {
      dom.safeModal.classList.remove('open');
      setFlag('FLAG_CHARTER_RETRIEVED', true);
      addItem('item_blank_charter');
      updateBadges();
      renderScene();
      say('Sam', `CLICK! The ${pack.templates.FOUNDING_EVENT_NODE.historical_payload.locked_container.name} swings open! Grabbed the ${itemName('item_blank_charter')}!`);
      if (state.flags.FLAG_SEATING_FIXED && state.flags.FLAG_REFRESHMENTS_DELIVERED) {
        say('Sam', `Got the ${itemName('item_blank_charter')}! Everything is ready — hand it to ${pack.templates.FOUNDING_EVENT_NODE.historical_payload.host_npc.name} or ${pack.templates.FOUNDING_EVENT_NODE.historical_payload.vip_npcs[0].name}!`);
      }
    } else {
      SFX.error();
      dom.safeFeedback.textContent = 'CLUNK! Wrong combination — handle won\'t budge.';
    }
  }

  // Central Hotspot Interaction Router
  function handleHotspot(id) {
    const f = state.flags;
    const item = state.selectedItem;
    const v = state.verb;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const invFix = pack.templates.LOCAL_INVENTION_FIX.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;
    const founder = pack.templates.FOUNDER_RIPPLE_BLOCKER.historical_payload;

    closeDialogue();

    // Navigation hotspots
    if (id === 'exit_to_present_alley') return goToScreen('present_alley');
    if (id === 'exit_to_present_plaza') return goToScreen('present_plaza');
    if (id === 'exit_to_past_alley') return goToScreen('past_alley');
    if (id === 'exit_to_past_hub') return goToScreen('past_hub');

    // --- 2026 PLAZA ---
    if (id === 'chrono_booth') {
      if (v === 'look') {
        return say('Sam', `My makeshift Chrono-Booth powered by a ${meta.time_machine_core.historic_brand} chronometer. ${f.CHRONO_UNLOCKED ? 'Locked onto ' + meta.eras.past_year + '!' : 'Needs a ' + meta.eras.past_year + ' artifact to lock coordinates.'}`);
      }
      if (!f.CHRONO_UNLOCKED) {
        if (item === 'item_hupmobile_emblem' || (v === 'smart' && hasItem('item_hupmobile_emblem'))) {
          removeItem('item_hupmobile_emblem');
          setFlag('CHRONO_UNLOCKED', true);
          updateBadges();
          say('Narrator', `ZAP! The ${meta.anchor_item_name} snaps into the chronometer slot — jumping to ${hub.event_date}!`);
          return goToScreen('past_hub');
        }
        SFX.error();
        return say('Sam', `ERROR: INSERT ${meta.eras.past_year} ARTIFACT. Check ${biz.business_name} Alley for a genuine ${meta.eras.past_year} emblem!`);
      }
      return goToScreen(state.screen.startsWith('past_') ? 'present_plaza' : 'past_hub');
    }

    if (id === 'tour_guide') {
      SFX.click();
      return say(`${meta.tour_guide_org} Guide`, f.TIMELINE_RESTORED ? pack.dialogue.tour_guide.restored : pack.dialogue.tour_guide.glitched);
    }

    if (id === 'kiosk') {
      if (v === 'look') {
        return say('Sam', `A '${invFix.local_manufacturer.kiosk_label}' display celebrating ${invFix.local_manufacturer.founder_name}. There's a tray of free souvenir parts.`);
      }
      if (!f.HAS_TOOK_BEARING) {
        setFlag('HAS_TOOK_BEARING', true);
        addItem('item_timken_bearing');
        renderScene();
        return say('Sam', `Score! Pocketed a free ${itemName('item_timken_bearing')} from the ${invFix.local_manufacturer.company_name} kiosk.`);
      }
      return say('Sam', 'Already grabbed a souvenir part. Better leave some for the tourists.');
    }

    if (id === 'archive_lockbox') {
      if (!f.WORLD_TREE_MOVED) {
        SFX.error();
        return say('Sam', `${founder.present_blocked_prop.name}: ${founder.present_blocked_prop.blocker_description} If only someone had planted that ${founder.regional_tree_species} somewhere else back in ${meta.eras.past_year}!`);
      }
      setFlag('KNOWS_SAFE_COMBO', true);
      SFX.pickup();
      return say('Sam', `The lockbox is completely uncrushed! Inside ${hub.host_npc.name}'s ledger is the safe combination: ${hub.locked_container.combination_code} (${hub.locked_container.combination_lore})!`);
    }

    if (id === 'buckeye_tree') {
      return say('Sam', f.WORLD_TREE_MOVED
        ? `A majestic 100-year-old ${founder.regional_tree_species} standing harmlessly on the far side of the plaza.`
        : `A massive 100-year-old ${founder.regional_tree_species} whose roots are crushing the estate archive lockbox shut!`);
    }

    // --- 2026 ALLEY ---
    if (id === 'maintenance_cart') {
      if (!f.HAS_TOOK_GREASE) {
        setFlag('HAS_TOOK_GREASE', true);
        addItem('item_timken_grease');
        renderScene();
        return say('Sam', `Picked up a ${itemName('item_timken_grease')} from the maintenance cart. Great for rusted screws and vintage machinery.`);
      }
      return say('Sam', 'Nothing else useful on the street cart.');
    }

    if (id === 'shadowbox') {
      if (f.HAS_TOOK_EMBLEM) {
        return say('Sam', 'The shadowbox is empty—I already borrowed the brass emblem for the Chrono-Booth.');
      }
      if (!f.SHADOWBOX_GREASED) {
        if (item === 'item_timken_grease' || (v === 'smart' && hasItem('item_timken_grease'))) {
          setFlag('SHADOWBOX_GREASED', true);
          state.selectedItem = null;
          SFX.pickup();
          renderScene();
          return say('Sam', `Slathered ${itemName('item_timken_grease')} on the corroded shadowbox screws! Now I just need something flat like a quarter to unscrew them.`);
        }
        SFX.error();
        return say('Sam', `An outdoor shadowbox holding an original ${meta.anchor_item_name}, sealed tight by a century of rusted screws. Needs heavy lubricant.`);
      }
      if (item === 'item_quarter' || v === 'smart' || v === 'open' || v === 'pickup') {
        setFlag('HAS_TOOK_EMBLEM', true);
        state.selectedItem = null;
        addItem('item_hupmobile_emblem');
        renderScene();
        return say('Sam', `Unscrewed the greased frame with my ${itemName('item_quarter')} and grabbed the ${itemName('item_hupmobile_emblem')}! Back to the Chrono-Booth!`);
      }
      return say('Sam', 'The screws are greased—use my Pocket Quarter to unscrew the frame.');
    }

    if (id === 'historic_menu') {
      setFlag('KNOWS_SPEAKEASY_PASSWORD', true);
      SFX.pickup();
      return say('Narrator', `FRAMED MENU (${biz.business_name}, est. ${biz.established_year}): "${biz.present_clue_object.clue_text}"`);
    }

    // --- 1920 HUB ---
    if (id === 'ralph_hay') {
      if (item === 'item_blank_charter') {
        if (f.FLAG_SEATING_FIXED && f.FLAG_REFRESHMENTS_DELIVERED) {
          return triggerVictory();
        }
        return say(hub.host_npc.name, "You got the charter! Hold onto it until we have seating and cold drinks or these guys will still walk!");
      }
      return openRalphDialogue();
    }

    if (id === 'jim_thorpe') {
      const vip0 = hub.vip_npcs[0];
      if (item === 'item_blank_charter' && f.FLAG_SEATING_FIXED && f.FLAG_REFRESHMENTS_DELIVERED && !f.TIMELINE_RESTORED) {
        return triggerVictory();
      }
      if (!f.FLAG_REFRESHMENTS_DELIVERED && (item === 'item_beer_pail' || (v === 'smart' && hasItem('item_beer_pail')))) {
        removeItem('item_beer_pail');
        setFlag('FLAG_REFRESHMENTS_DELIVERED', true);
        state.selectedItem = null;
        SFX.pickup();
        updateBadges();
        renderScene();
        return say(vip0.name, pack.dialogue.jim_thorpe.on_beer);
      }
      SFX.click();
      return say(vip0.name, f.FLAG_REFRESHMENTS_DELIVERED ? pack.dialogue.jim_thorpe.after_beer : pack.dialogue.jim_thorpe.before_beer);
    }

    if (id === 'george_halas') {
      const vip1 = hub.vip_npcs[1];
      SFX.click();
      return say(vip1.name, f.FLAG_SEATING_FIXED ? pack.dialogue.george_halas.after_car : pack.dialogue.george_halas.before_car);
    }

    if (id === 'mechanic' || id === 'hupmobile') {
      if (f.FLAG_SEATING_FIXED) {
        return say('Sam', `The ${invFix.broken_prop_past.name} is gleaming right in the center of the room, giving the VIPs luxury running-board seating!`);
      }
      if (item === 'item_greased_bearing' || (v === 'smart' && hasItem('item_greased_bearing'))) {
        removeItem('item_greased_bearing');
        setFlag('FLAG_SEATING_FIXED', true);
        state.selectedItem = null;
        SFX.pickup();
        updateBadges();
        renderScene();
        return say(invFix.mechanic_name, pack.dialogue.mechanic.on_fix);
      }
      if (item === 'item_timken_bearing') {
        SFX.error();
        return say(invFix.mechanic_name, pack.dialogue.mechanic.need_grease);
      }
      SFX.click();
      return say(invFix.mechanic_name, pack.dialogue.mechanic.before_fix);
    }

    if (id === 'diebold_safe') {
      if (f.FLAG_CHARTER_RETRIEVED) {
        return say('Sam', `The ${hub.locked_container.name} is already cracked open and empty.`);
      }
      SFX.click();
      return openSafeModal();
    }

    if (id === 'shop_rag') {
      if (!f.HAS_TOOK_RAG) {
        setFlag('HAS_TOOK_RAG', true);
        addItem('item_oily_shop_rag');
        renderScene();
        return say('Sam', `Grabbed the ${itemName('item_oily_shop_rag')} off the counter.`);
      }
      return;
    }

    // --- 1920 ALLEY ---
    if (id === 'mop_pail') {
      if (!f.HAS_TOOK_PAIL) {
        setFlag('HAS_TOOK_PAIL', true);
        addItem('item_empty_mop_pail');
        renderScene();
        return say('Sam', `Picked up the ${itemName('item_empty_mop_pail')}. Clean enough for 1920 Prohibition logistics.`);
      }
      return;
    }

    if (id === 'speakeasy_door') {
      const gk = biz.past_gatekeeper;
      if (f.FLAG_REFRESHMENTS_DELIVERED || hasItem('item_beer_pail')) {
        return say(gk.name, pack.dialogue.bartender.after_pour);
      }
      if (!f.KNOWS_SPEAKEASY_PASSWORD) {
        SFX.error();
        return say(gk.name, pack.dialogue.bartender.no_password);
      }
      if (item === 'item_empty_mop_pail' || (v === 'smart' && hasItem('item_empty_mop_pail'))) {
        removeItem('item_empty_mop_pail');
        addItem('item_beer_pail');
        state.selectedItem = null;
        return say(gk.name, pack.dialogue.bartender.on_pour);
      }
      return say(gk.name, pack.dialogue.bartender.need_pail);
    }

    if (id === 'muddy_plate') {
      if (f.FLAG_PIN_CLEANED) {
        return say('Sam', `Gleaming in the dirt: "${founder.past_trigger_objects.revealed_object_name} — Official Town Boundary."`);
      }
      if (item === 'item_oily_shop_rag' || (v === 'smart' && hasItem('item_oily_shop_rag'))) {
        setFlag('FLAG_PIN_CLEANED', true);
        state.selectedItem = null;
        SFX.pickup();
        renderScene();
        return say('Sam', `Wiped away the mud with the ${itemName('item_oily_shop_rag')}! It's an official ${founder.past_trigger_objects.revealed_object_name}! Better tell the ${founder.past_trigger_objects.worker_name}!`);
      }
      return say('Sam', 'A dull metal plate half-buried in the mud right where the sapling is going. Too grimy to read—needs a rag.');
    }

    if (id === 'parks_worker') {
      const wName = founder.past_trigger_objects.worker_name;
      if (f.WORLD_TREE_MOVED) {
        return say(wName, pack.dialogue.parks_worker.after_pin);
      }
      if (f.FLAG_PIN_CLEANED) {
        setFlag('WORLD_TREE_MOVED', true);
        SFX.warp();
        renderScene();
        return say(wName, pack.dialogue.parks_worker.on_pin);
      }
      SFX.click();
      return say(wName, pack.dialogue.parks_worker.before_pin);
    }
  }

  // 3-Layer Adventure Stage Architecture (960x430)
  const INK = '#1A1625';

  function clamp(val, min, max) {
    return Math.min(max, Math.max(min, val));
  }

  function getScreenLayout(screenId) {
    const f = state.flags;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const invFix = pack.templates.LOCAL_INVENTION_FIX.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;
    const founder = pack.templates.FOUNDER_RIPPLE_BLOCKER.historical_payload;

    if (screenId === 'present_plaza') {
      return {
        samDefault: { x: 224, y: 356 },
        entities: [
          {
            id: 'chrono_booth',
            name: `Chrono-Booth (${meta.time_machine_core.historic_brand})`,
            x: 38, y: 196, w: 92, h: 156, standX: 150, standY: 354,
          },
          {
            id: 'tour_guide',
            name: `${meta.tour_guide_org} Tour Guide`,
            x: 334, y: 232, w: 64, h: 115, standX: 304, standY: 352,
          },
          {
            id: 'kiosk',
            name: `${invFix.local_manufacturer.kiosk_label} Kiosk`,
            x: 438, y: 210, w: 138, h: 134, standX: 507, standY: 356,
          },
          {
            id: 'archive_lockbox',
            name: founder.present_blocked_prop.name,
            x: 682, y: 298, w: 66, h: 50, standX: 650, standY: 356,
          },
          {
            id: 'buckeye_tree',
            name: `Giant ${founder.regional_tree_species}`,
            x: f.WORLD_TREE_MOVED ? 168 : 632,
            y: 162,
            w: f.WORLD_TREE_MOVED ? 156 : 168,
            h: 184,
            standX: f.WORLD_TREE_MOVED ? 246 : 608,
            standY: 354,
          },
          {
            id: 'exit_to_present_alley',
            name: `Walk to ${biz.business_name} Alley`,
            x: 822, y: 320, w: 116, h: 52, standX: 800, standY: 356,
          },
        ],
      };
    }

    if (screenId === 'present_alley') {
      return {
        samDefault: { x: 212, y: 360 },
        entities: [
          {
            id: 'exit_to_present_plaza',
            name: `Back to ${hub.modern_site_name}`,
            x: 20, y: 344, w: 126, h: 50, standX: 170, standY: 362,
          },
          {
            id: 'historic_menu',
            name: `Framed Historic Menu (${biz.established_year})`,
            x: 760, y: 120, w: 122, h: 94, standX: 734, standY: 354,
          },
          {
            id: 'shadowbox',
            name: `Rusted ${meta.eras.past_year} Shadowbox`,
            x: 274, y: 184, w: 112, h: 98, standX: 330, standY: 348,
          },
          {
            id: 'maintenance_cart',
            name: 'Street Maintenance Cart',
            x: 560, y: 262, w: 136, h: 88, standX: 530, standY: 354,
          },
        ],
      };
    }

    if (screenId === 'past_hub') {
      return {
        samDefault: { x: 292, y: 358 },
        entities: [
          {
            id: 'chrono_booth',
            name: `Return to ${meta.eras.present_year} Plaza`,
            x: 16, y: 208, w: 80, h: 140, standX: 112, standY: 354,
          },
          {
            id: 'shop_rag',
            name: itemName('item_oily_shop_rag'),
            x: 114, y: 298, w: 48, h: 36, standX: 138, standY: 348,
            visible: !f.HAS_TOOK_RAG,
          },
          {
            id: 'mechanic',
            name: invFix.mechanic_name,
            x: 186, y: 224, w: 64, h: 115, standX: 218, standY: 354,
          },
          {
            id: 'hupmobile',
            name: invFix.broken_prop_past.name,
            x: f.FLAG_SEATING_FIXED ? 352 : 332,
            y: 238,
            w: 184,
            h: 102,
            standX: f.FLAG_SEATING_FIXED ? 444 : 422,
            standY: 356,
          },
          {
            id: 'george_halas',
            name: hub.vip_npcs[1].name,
            x: 536, y: f.FLAG_SEATING_FIXED ? 216 : 224, w: 64, h: 115, standX: 568, standY: 356,
          },
          {
            id: 'jim_thorpe',
            name: hub.vip_npcs[0].name,
            x: 676, y: f.FLAG_SEATING_FIXED ? 216 : 224, w: 64, h: 115, standX: 708, standY: 356,
          },
          {
            id: 'ralph_hay',
            name: hub.host_npc.name,
            x: 746, y: 224, w: 64, h: 115, standX: 778, standY: 356,
          },
          {
            id: 'diebold_safe',
            name: hub.locked_container.name,
            x: 824, y: 204, w: 114, h: 132, standX: 804, standY: 352,
          },
          {
            id: 'exit_to_past_alley',
            name: `Walk to ${meta.eras.past_year} Back Alley`,
            x: 832, y: 348, w: 112, h: 48, standX: 814, standY: 362,
          },
        ],
      };
    }

    return {
      samDefault: { x: 248, y: 358 },
      entities: [
        {
          id: 'exit_to_past_hub',
          name: `Back to ${hub.venue_name}`,
          x: 18, y: 344, w: 122, h: 50, standX: 162, standY: 362,
        },
        {
          id: 'speakeasy_door',
          name: `${biz.business_name} Speakeasy Back Door`,
          x: 136, y: 162, w: 86, h: 174, standX: 244, standY: 350,
        },
        {
          id: 'mop_pail',
          name: itemName('item_empty_mop_pail'),
          x: 258, y: 292, w: 52, h: 52, standX: 284, standY: 352,
          visible: !f.HAS_TOOK_PAIL,
        },
        {
          id: 'muddy_plate',
          name: f.FLAG_PIN_CLEANED ? founder.past_trigger_objects.revealed_object_name : 'Muddy Metal Plate',
          x: 562, y: 334, w: 64, h: 38, standX: 540, standY: 356,
        },
        {
          id: 'parks_worker',
          name: founder.past_trigger_objects.worker_name,
          x: 720, y: 228, w: 64, h: 115, standX: 696, standY: 354,
        },
      ],
    };
  }

  function renderBackdrop(screenId) {
    const f = state.flags;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;

    if (screenId === 'present_plaza') {
      const lmName = f.TIMELINE_RESTORED
        ? meta.threatened_modern_landmark.real_name
        : meta.threatened_modern_landmark.glitched_name;
      const skyTop = f.TIMELINE_RESTORED ? '#2148a8' : '#3d1552';
      const skyMid = f.TIMELINE_RESTORED ? '#4c86d6' : '#7b2978';
      const skyBot = f.TIMELINE_RESTORED ? '#99d5f5' : '#de6cb6';

      return `
        <defs>
          <linearGradient id="plazaSky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${skyTop}" />
            <stop offset="55%" stop-color="${skyMid}" />
            <stop offset="100%" stop-color="${skyBot}" />
          </linearGradient>
          <linearGradient id="plazaWalk" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#76708a" />
            <stop offset="100%" stop-color="#4e495e" />
          </linearGradient>
        </defs>
        <rect width="960" height="430" fill="url(#plazaSky)" />
        <!-- Horizon Haze & Distant Cityscape -->
        <rect x="0" y="215" width="960" height="110" fill="rgba(255,255,255,0.06)" />
        <g stroke="${INK}" stroke-width="2">
          <rect x="0" y="148" width="92" height="177" fill="#231c3d" />
          <rect x="92" y="108" width="118" height="217" fill="#2d244d" />
          <rect x="210" y="168" width="100" height="157" fill="#352a59" />
          <rect x="655" y="156" width="102" height="169" fill="#322854" />
          <rect x="757" y="114" width="112" height="211" fill="#271f42" />
          <rect x="869" y="144" width="91" height="181" fill="#1e1736" />
        </g>
        <!-- Architectural Windows -->
        <g fill="rgba(245, 184, 46, 0.28)">
          <rect x="110" y="128" width="16" height="20" /><rect x="142" y="128" width="16" height="20" /><rect x="174" y="128" width="16" height="20" />
          <rect x="110" y="162" width="16" height="20" /><rect x="142" y="162" width="16" height="20" /><rect x="174" y="162" width="16" height="20" />
          <rect x="774" y="132" width="16" height="20" /><rect x="804" y="132" width="16" height="20" /><rect x="834" y="132" width="16" height="20" />
          <rect x="774" y="168" width="16" height="20" /><rect x="804" y="168" width="16" height="20" /><rect x="834" y="168" width="16" height="20" />
        </g>
        <!-- Threatened Modern Landmark Dome / Glitch -->
        <g transform="translate(335, 30)">
          ${f.TIMELINE_RESTORED
            ? `<ellipse cx="145" cy="116" rx="108" ry="60" fill="#f5b82e" stroke="${INK}" stroke-width="2.5" />
               <path d="M55,112 A90,48 0 0,1 235,112" fill="none" stroke="#fff3bf" stroke-width="3" opacity="0.7" />
               <rect x="37" y="112" width="216" height="72" fill="#e8e2d0" stroke="${INK}" stroke-width="2.5" />
               <rect x="37" y="112" width="216" height="14" fill="#d3cbb8" />
               <text x="145" y="96" text-anchor="middle" font-size="28">🏈</text>`
            : `<rect x="42" y="72" width="206" height="110" rx="10" fill="#d94884" stroke="${INK}" stroke-width="2.5" stroke-dasharray="8,5" />
               <rect x="52" y="82" width="186" height="90" rx="6" fill="#ff75ad" opacity="0.45" />
               <text x="145" y="122" text-anchor="middle" font-size="32">🏏</text>
               <text x="145" y="152" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">TEMPORAL GLITCH!</text>`}
          <rect x="0" y="168" width="290" height="30" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="2" />
          <text x="145" y="188" text-anchor="middle" fill="#f5b82e" font-size="12" font-weight="900">${esc(lmName.toUpperCase())}</text>
        </g>
        <!-- Streetlamps on Horizon -->
        <g stroke="${INK}" stroke-width="2">
          <rect x="314" y="218" width="6" height="107" fill="#3a3352" />
          <circle cx="317" cy="212" r="10" fill="#ffe08a" />
          <rect x="614" y="218" width="6" height="107" fill="#3a3352" />
          <circle cx="617" cy="212" r="10" fill="#ffe08a" />
        </g>
        <!-- Clearly Separated Sidewalk / Plaza Floor Plane (y = 325..430) -->
        <rect x="0" y="325" width="960" height="105" fill="url(#plazaWalk)" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="333" x2="960" y2="333" stroke="#9992ad" stroke-width="2" />
        <g stroke="#565069" stroke-width="1.5">
          <line x1="160" y1="333" x2="40" y2="430" />
          <line x1="320" y1="333" x2="230" y2="430" />
          <line x1="480" y1="333" x2="480" y2="430" />
          <line x1="640" y1="333" x2="730" y2="430" />
          <line x1="800" y1="333" x2="920" y2="430" />
          <line x1="0" y1="368" x2="960" y2="368" />
          <line x1="0" y1="402" x2="960" y2="402" />
        </g>
      `;
    }

    if (screenId === 'present_alley') {
      let bricks = '';
      for (let row = 0; row < 8; row += 1) {
        const yy = 44 + row * 34;
        const offset = (row % 2) * 32;
        for (let col = 0; col < 14; col += 1) {
          const xx = 42 + col * 64 + offset;
          if (xx < 880) {
            bricks += `<rect x="${xx}" y="${yy}" width="46" height="16" rx="2" fill="#782f2f" opacity="0.55" />`;
          }
        }
      }
      return `
        <defs>
          <linearGradient id="alleySky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#1d162b" />
            <stop offset="100%" stop-color="#3a284f" />
          </linearGradient>
          <linearGradient id="alleyFloor" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#595366" />
            <stop offset="100%" stop-color="#3c3747" />
          </linearGradient>
        </defs>
        <rect width="960" height="430" fill="url(#alleySky)" />
        <!-- Brick Tavern Wall -->
        <rect x="28" y="24" width="904" height="301" fill="#8f3d3d" stroke="${INK}" stroke-width="2" />
        <rect x="28" y="24" width="904" height="16" fill="#6b2b2b" stroke="${INK}" stroke-width="2" />
        ${bricks}
        <!-- Alley Pipes & Fire Escape Trim -->
        <rect x="336" y="40" width="14" height="285" fill="#463f54" stroke="${INK}" stroke-width="2" />
        <rect x="614" y="40" width="14" height="285" fill="#463f54" stroke="${INK}" stroke-width="2" />
        <!-- Business Signage -->
        <rect x="275" y="44" width="410" height="44" rx="8" fill="#171226" stroke="#f5b82e" stroke-width="2" />
        <text x="480" y="72" text-anchor="middle" fill="#f5b82e" font-size="18" font-weight="900">${esc(biz.business_name.toUpperCase())} — EST. ${esc(biz.established_year)}</text>
        <!-- Alley Lamp -->
        <g stroke="${INK}" stroke-width="2">
          <rect x="854" y="135" width="12" height="190" fill="#2e293d" />
          <circle cx="860" cy="128" r="14" fill="#ffe08a" />
        </g>
        <!-- Sidewalk / Alley Pavement (y = 325..430) -->
        <rect x="0" y="325" width="960" height="105" fill="url(#alleyFloor)" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="333" x2="960" y2="333" stroke="#7d768f" stroke-width="2" />
        <g stroke="#433e4f" stroke-width="1.5">
          <line x1="180" y1="333" x2="60" y2="430" />
          <line x1="380" y1="333" x2="310" y2="430" />
          <line x1="580" y1="333" x2="650" y2="430" />
          <line x1="780" y1="333" x2="900" y2="430" />
          <line x1="0" y1="376" x2="960" y2="376" />
        </g>
      `;
    }

    if (screenId === 'past_hub') {
      return `
        <defs>
          <linearGradient id="showroomWall" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#f0cfa0" />
            <stop offset="100%" stop-color="#d4a36a" />
          </linearGradient>
          <linearGradient id="showroomFloor" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#b86b24" />
            <stop offset="100%" stop-color="#874913" />
          </linearGradient>
        </defs>
        <rect width="960" height="325" fill="url(#showroomWall)" />
        <!-- Showroom Tall Arched Windows -->
        <g stroke="${INK}" stroke-width="2">
          <rect x="64" y="84" width="150" height="165" rx="8" fill="#bfe3f2" />
          <line x1="139" y1="84" x2="139" y2="249" />
          <line x1="64" y1="166" x2="214" y2="166" />
          <rect x="278" y="84" width="160" height="165" rx="8" fill="#bfe3f2" />
          <line x1="358" y1="84" x2="358" y2="249" />
          <line x1="278" y1="166" x2="438" y2="166" />
          <rect x="502" y="84" width="160" height="165" rx="8" fill="#bfe3f2" />
          <line x1="582" y1="84" x2="582" y2="249" />
          <line x1="502" y1="166" x2="662" y2="166" />
        </g>
        <!-- Wood Wainscot Trim -->
        <rect x="0" y="255" width="960" height="70" fill="#8f4d1e" stroke="${INK}" stroke-width="2" />
        <rect x="668" y="294" width="74" height="31" rx="3" fill="#6b3814" stroke="${INK}" stroke-width="2" />
        <!-- Showroom Banner -->
        <polygon points="245,16 715,12 708,62 252,66" fill="#8d1b3d" stroke="${INK}" stroke-width="2" />
        <text x="480" y="45" text-anchor="middle" fill="#f5b82e" font-size="15" font-weight="900">${esc(hub.venue_name.toUpperCase())} — ${esc(hub.event_date.toUpperCase())}</text>
        <!-- Showroom Floor Plane (y = 325..430) -->
        <rect x="0" y="325" width="960" height="105" fill="url(#showroomFloor)" stroke="${INK}" stroke-width="2" />
        <g stroke="#70380a" stroke-width="1.5">
          <line x1="160" y1="325" x2="30" y2="430" />
          <line x1="320" y1="325" x2="240" y2="430" />
          <line x1="480" y1="325" x2="480" y2="430" />
          <line x1="640" y1="325" x2="720" y2="430" />
          <line x1="800" y1="325" x2="930" y2="430" />
          <line x1="0" y1="358" x2="960" y2="358" />
          <line x1="0" y1="392" x2="960" y2="392" />
        </g>
      `;
    }

    // past_alley
    let oldBricks = '';
    for (let row = 0; row < 7; row += 1) {
      const yy = 42 + row * 38;
      const offset = (row % 2) * 34;
      for (let col = 0; col < 13; col += 1) {
        const xx = 42 + col * 68 + offset;
        if (xx < 880) {
          oldBricks += `<rect x="${xx}" y="${yy}" width="48" height="18" rx="2" fill="#632e20" opacity="0.5" />`;
        }
      }
    }
    return `
      <defs>
        <linearGradient id="pastAlleySky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#211913" />
          <stop offset="100%" stop-color="#423022" />
        </linearGradient>
        <linearGradient id="pastAlleyGround" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#695645" />
          <stop offset="100%" stop-color="#47382b" />
        </linearGradient>
      </defs>
      <rect width="960" height="430" fill="url(#pastAlleySky)" />
      <rect x="26" y="24" width="908" height="301" fill="#7d3f2e" stroke="${INK}" stroke-width="2" />
      <rect x="26" y="24" width="908" height="16" fill="#5e2d20" stroke="${INK}" stroke-width="2" />
      ${oldBricks}
      <!-- Vintage Alley Wall Sign & Lamppost -->
      <rect x="330" y="54" width="300" height="36" rx="6" fill="#2b1e14" stroke="#f5b82e" stroke-width="2" />
      <text x="480" y="77" text-anchor="middle" fill="#f5b82e" font-size="14" font-weight="900">${esc(meta.eras.past_year)} SERVICE ALLEY</text>
      <g stroke="${INK}" stroke-width="2">
        <rect x="846" y="138" width="10" height="187" fill="#2f261e" />
        <polygon points="838,138 864,138 858,116 844,116" fill="#ffe08a" />
      </g>
      <!-- Soil & Cobblestone Plane (y = 325..430) -->
      <rect x="0" y="325" width="960" height="105" fill="url(#pastAlleyGround)" stroke="${INK}" stroke-width="2" />
      <line x1="0" y1="333" x2="960" y2="333" stroke="#85705d" stroke-width="2" />
      <g stroke="#524234" stroke-width="1.5">
        <line x1="170" y1="333" x2="50" y2="430" />
        <line x1="370" y1="333" x2="300" y2="430" />
        <line x1="570" y1="333" x2="640" y2="430" />
        <line x1="770" y1="333" x2="890" y2="430" />
        <line x1="0" y1="376" x2="960" y2="376" />
      </g>
    `;
  }

  function renderCharacterSprite(opts) {
    const {
      shirt, shirtShade, hair, skin, skinShade, faceEmoji, label,
      hatColor = null, apron = false, badge = false, clipboard = false,
      offsetY = 0,
    } = opts;
    return `
      <ellipse cx="32" cy="110" rx="22" ry="5.5" fill="rgba(26,22,37,0.36)" />
      <g transform="translate(0, ${offsetY})">
        <!-- Legs -->
        <rect x="20" y="79" width="9" height="27" rx="3" fill="#262b44" stroke="${INK}" stroke-width="2" />
        <rect x="35" y="79" width="9" height="27" rx="3" fill="#1c2033" stroke="${INK}" stroke-width="2" />
        <!-- Shoes -->
        <rect x="17" y="101" width="13" height="7" rx="3" fill="#1a1625" stroke="${INK}" stroke-width="2" />
        <rect x="34" y="101" width="13" height="7" rx="3" fill="#1a1625" stroke="${INK}" stroke-width="2" />
        <!-- Torso (2-tone cel shaded) -->
        <rect x="16" y="43" width="32" height="40" rx="8" fill="${shirt}" stroke="${INK}" stroke-width="2" />
        <path d="M36,44 H42 A6,6 0 0,1 48,50 V76 A6,6 0 0,1 42,82 H36 Z" fill="${shirtShade}" />
        ${apron ? `<rect x="21" y="54" width="22" height="28" rx="3" fill="#e9ecef" stroke="${INK}" stroke-width="2" />` : ''}
        ${badge ? `<circle cx="24" cy="56" r="4" fill="#f5b82e" stroke="${INK}" stroke-width="1.5" />` : ''}
        <!-- Arms -->
        <rect x="10" y="47" width="8" height="25" rx="4" fill="${shirt}" stroke="${INK}" stroke-width="2" />
        <rect x="46" y="47" width="8" height="25" rx="4" fill="${shirtShade}" stroke="${INK}" stroke-width="2" />
        ${clipboard ? `<rect x="44" y="58" width="14" height="18" rx="2" fill="#f4f1de" stroke="${INK}" stroke-width="2" />` : ''}
        <!-- Head -->
        <circle cx="32" cy="26" r="16" fill="${skin}" stroke="${INK}" stroke-width="2" />
        <path d="M32,10 A16,16 0 0,1 32,42 A11,16 0 0,0 32,10 Z" fill="${skinShade}" opacity="0.45" />
        <path d="M16,22 Q32,7 48,22 Q45,10 32,10 Q19,10 16,22 Z" fill="${hair}" stroke="${INK}" stroke-width="2" />
        ${hatColor ? `<rect x="16" y="12" width="32" height="7" rx="3" fill="${hatColor}" stroke="${INK}" stroke-width="2" /><rect x="21" y="5" width="22" height="9" rx="3" fill="${hatColor}" stroke="${INK}" stroke-width="2" />` : ''}
        <text x="32" y="32" text-anchor="middle" font-size="13">${faceEmoji}</text>
      </g>
      <rect x="2" y="96" width="60" height="16" rx="4" fill="rgba(20,17,31,0.82)" />
      <text x="32" y="107" text-anchor="middle" fill="#f4f1de" font-size="9.5" font-weight="800">${esc(label)}</text>
    `;
  }

  function renderEntitySprite(ent) {
    const f = state.flags;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const invFix = pack.templates.LOCAL_INVENTION_FIX.historical_payload;
    const founder = pack.templates.FOUNDER_RIPPLE_BLOCKER.historical_payload;

    switch (ent.id) {
      case 'chrono_booth': {
        const unlocked = f.CHRONO_UNLOCKED;
        const isReturn = state.screen === 'past_hub';
        return `
          <ellipse cx="44" cy="${ent.h - 4}" rx="38" ry="6" fill="rgba(26,22,37,0.38)" />
          <rect x="6" y="10" width="${ent.w - 12}" height="${ent.h - 18}" rx="10" fill="#2b6cb0" stroke="${INK}" stroke-width="2" />
          <rect x="${ent.w - 28}" y="12" width="16" height="${ent.h - 22}" rx="6" fill="#1e4e8c" />
          <rect x="14" y="20" width="${ent.w - 28}" height="52" rx="6" fill="${unlocked ? '#48e5c2' : '#ff595e'}" stroke="${INK}" stroke-width="2" />
          <circle cx="${ent.w / 2}" cy="46" r="16" fill="rgba(26,22,37,0.22)" />
          <text x="${ent.w / 2}" y="53" text-anchor="middle" font-size="22">${unlocked ? '⏱️' : '🔒'}</text>
          <rect x="14" y="82" width="${ent.w - 28}" height="24" rx="4" fill="#171226" stroke="${INK}" stroke-width="2" />
          <text x="${ent.w / 2}" y="98" text-anchor="middle" fill="#f5b82e" font-size="10" font-weight="900">${isReturn ? 'TO ' + meta.eras.present_year : (unlocked ? 'JUMP ' + meta.eras.past_year : 'LOCKED')}</text>
          <rect x="20" y="114" width="${ent.w - 40}" height="10" rx="3" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
        `;
      }
      case 'tour_guide':
        return renderCharacterSprite({
          shirt: '#e94f8a', shirtShade: '#b83265', hair: '#4a2c2a',
          skin: '#ffd6a5', skinShade: '#eab676', faceEmoji: f.TIMELINE_RESTORED ? '😄' : '😱',
          label: 'Guide', badge: true, clipboard: true,
        });
      case 'mechanic':
        return renderCharacterSprite({
          shirt: '#2b59c3', shirtShade: '#1d3f8f', hair: '#3b2820',
          skin: '#ffd6a5', skinShade: '#eab676', faceEmoji: f.FLAG_SEATING_FIXED ? '😎' : '🔧',
          label: 'Mechanic', hatColor: '#3a404d', apron: true,
        });
      case 'ralph_hay':
        return renderCharacterSprite({
          shirt: '#7209b7', shirtShade: '#4f0582', hair: '#2d232e',
          skin: '#ffd6a5', skinShade: '#eab676', faceEmoji: f.TIMELINE_RESTORED ? '🥳' : '😅',
          label: hub.host_npc.name.split(' ')[0], hatColor: '#3a2d28',
        });
      case 'jim_thorpe':
        return renderCharacterSprite({
          shirt: '#b5179e', shirtShade: '#820f72', hair: '#1a1625',
          skin: '#e0a96d', skinShade: '#b88248', faceEmoji: f.FLAG_REFRESHMENTS_DELIVERED ? '🍺' : '😐',
          label: hub.vip_npcs[0].name.split(' ')[0], offsetY: f.FLAG_SEATING_FIXED ? -8 : 0,
        });
      case 'george_halas':
        return renderCharacterSprite({
          shirt: '#1d3557', shirtShade: '#122238', hair: '#2c221e',
          skin: '#ffd6a5', skinShade: '#eab676', faceEmoji: f.FLAG_SEATING_FIXED ? '😁' : '😤',
          label: hub.vip_npcs[1].name.split(' ')[0], offsetY: f.FLAG_SEATING_FIXED ? -8 : 0,
        });
      case 'parks_worker':
        return renderCharacterSprite({
          shirt: '#2b9348', shirtShade: '#1d6b33', hair: '#4a3525',
          skin: '#ffd6a5', skinShade: '#eab676', faceEmoji: f.WORLD_TREE_MOVED ? '🫡' : '🧑‍🌾',
          label: 'Parks', hatColor: '#c9973b',
        });
      case 'kiosk':
        return `
          <ellipse cx="69" cy="129" rx="58" ry="6" fill="rgba(26,22,37,0.36)" />
          <rect x="8" y="12" width="122" height="114" rx="8" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
          <rect x="106" y="14" width="22" height="110" rx="4" fill="#d99a16" />
          <rect x="16" y="20" width="106" height="40" rx="5" fill="#171226" stroke="${INK}" stroke-width="2" />
          <text x="69" y="36" text-anchor="middle" fill="#48e5c2" font-size="9.5" font-weight="900">MADE IN ${esc(meta.city_name.toUpperCase())}</text>
          <text x="69" y="51" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">${esc(invFix.local_manufacturer.company_name)}</text>
          <rect x="22" y="68" width="94" height="42" rx="6" fill="#fff3bf" stroke="${INK}" stroke-width="2" />
          <text x="69" y="96" text-anchor="middle" font-size="22">${f.HAS_TOOK_BEARING ? '✅' : '⚙️'}</text>
        `;
      case 'archive_lockbox':
        return `
          <ellipse cx="33" cy="46" rx="28" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="5" y="10" width="56" height="34" rx="5" fill="#5c677d" stroke="${INK}" stroke-width="2" />
          <rect x="44" y="12" width="15" height="30" rx="3" fill="#434b5c" />
          <rect x="25" y="22" width="16" height="11" rx="2" fill="${f.WORLD_TREE_MOVED ? '#69db7c' : '#f5b82e'}" stroke="${INK}" stroke-width="1.5" />
          ${f.WORLD_TREE_MOVED ? '<rect x="12" y="4" width="42" height="7" rx="2" fill="#f4f1de" stroke="' + INK + '" stroke-width="1.5" />' : ''}
        `;
      case 'buckeye_tree': {
        const cx = ent.w / 2;
        return `
          <ellipse cx="${cx}" cy="179" rx="56" ry="7" fill="rgba(26,22,37,0.36)" />
          <path d="M${cx - 12},160 Q${cx - 34},178 ${cx - 52},180 M${cx + 12},160 Q${cx + 34},178 ${cx + 52},180" stroke="#5c3a21" stroke-width="7" fill="none" stroke-linecap="round" />
          <rect x="${cx - 14}" y="82" width="28" height="90" rx="4" fill="#6f4518" stroke="${INK}" stroke-width="2" />
          <rect x="${cx + 2}" y="84" width="10" height="86" fill="#523210" />
          <circle cx="${cx}" cy="60" r="46" fill="#2b9348" stroke="${INK}" stroke-width="2" />
          <circle cx="${cx - 32}" cy="84" r="32" fill="#55a630" stroke="${INK}" stroke-width="2" />
          <circle cx="${cx + 32}" cy="84" r="32" fill="#237a3b" stroke="${INK}" stroke-width="2" />
          <rect x="${cx - 46}" y="52" width="92" height="18" rx="5" fill="rgba(20,17,31,0.82)" />
          <text x="${cx}" y="64" text-anchor="middle" fill="#a8f0c6" font-size="9.5" font-weight="900">${f.WORLD_TREE_MOVED ? 'MOVED TREE' : 'CRUSHING ROOTS'}</text>
        `;
      }
      case 'historic_menu':
        return `
          <rect x="4" y="4" width="114" height="86" rx="6" fill="#f4f1de" stroke="#f5b82e" stroke-width="3" />
          <rect x="4" y="4" width="114" height="86" rx="6" fill="none" stroke="${INK}" stroke-width="2" />
          <text x="61" y="25" text-anchor="middle" fill="${INK}" font-size="10.5" font-weight="900">HISTORIC MENU</text>
          <line x1="15" y1="33" x2="107" y2="33" stroke="#8d3b3b" stroke-width="2" />
          <text x="61" y="52" text-anchor="middle" fill="#4a1c5e" font-size="10" font-weight="800">${esc(meta.eras.past_year)} Lore</text>
          <text x="61" y="70" text-anchor="middle" fill="${INK}" font-size="9">Secret Password</text>
        `;
      case 'shadowbox':
        return `
          <rect x="4" y="4" width="104" height="90" rx="6" fill="#3a2f2d" stroke="${f.SHADOWBOX_GREASED ? '#48e5c2' : '#c96b2c'}" stroke-width="4" />
          <rect x="4" y="4" width="104" height="90" rx="6" fill="none" stroke="${INK}" stroke-width="2" />
          <rect x="15" y="15" width="82" height="60" rx="4" fill="#1f1a30" stroke="${INK}" stroke-width="2" />
          <text x="56" y="54" text-anchor="middle" font-size="28">${f.HAS_TOOK_EMBLEM ? '⬜' : '🛡️'}</text>
          <text x="56" y="88" text-anchor="middle" fill="#f4f1de" font-size="9" font-weight="900">${f.HAS_TOOK_EMBLEM ? 'EMPTY' : f.SHADOWBOX_GREASED ? 'GREASED' : 'RUSTED'}</text>
        `;
      case 'maintenance_cart':
        return `
          <ellipse cx="68" cy="83" rx="54" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="12" y="16" width="112" height="48" rx="6" fill="#ff9f1c" stroke="${INK}" stroke-width="2" />
          <rect x="94" y="18" width="28" height="44" rx="4" fill="#d97f09" />
          <circle cx="34" cy="70" r="12" fill="#171226" stroke="#f4f1de" stroke-width="2" />
          <circle cx="102" cy="70" r="12" fill="#171226" stroke="#f4f1de" stroke-width="2" />
          <text x="68" y="47" text-anchor="middle" font-size="24">${f.HAS_TOOK_GREASE ? '🧰' : '🛢️'}</text>
        `;
      case 'hupmobile':
        return `
          <ellipse cx="92" cy="96" rx="80" ry="6" fill="rgba(26,22,37,0.36)" />
          <g transform="${f.FLAG_SEATING_FIXED ? '' : 'rotate(-3 92 70)'}">
            <rect x="38" y="12" width="102" height="38" rx="8" fill="#9cc5a1" stroke="${INK}" stroke-width="2" />
            <rect x="50" y="18" width="35" height="22" rx="3" fill="#d8f3dc" stroke="${INK}" stroke-width="1.5" />
            <rect x="93" y="18" width="35" height="22" rx="3" fill="#d8f3dc" stroke="${INK}" stroke-width="1.5" />
            <rect x="10" y="42" width="164" height="36" rx="10" fill="#216869" stroke="${INK}" stroke-width="2" />
            <rect x="10" y="60" width="164" height="16" rx="6" fill="#17494a" />
            <rect x="24" y="72" width="136" height="10" rx="3" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
            <circle cx="44" cy="82" r="16" fill="#171226" stroke="#f4f1de" stroke-width="2.5" />
            <circle cx="140" cy="82" r="16" fill="#171226" stroke="${f.FLAG_SEATING_FIXED ? '#69db7c' : '#ff595e'}" stroke-width="3" />
            <text x="92" y="58" text-anchor="middle" fill="#fff" font-size="9.5" font-weight="900">${f.FLAG_SEATING_FIXED ? 'LUXURY SEATING' : 'JAMMED AXLE'}</text>
          </g>
        `;
      case 'diebold_safe':
        return `
          <ellipse cx="57" cy="127" rx="50" ry="6" fill="rgba(26,22,37,0.38)" />
          <rect x="8" y="8" width="98" height="116" rx="8" fill="#3a404d" stroke="${INK}" stroke-width="2" />
          <rect x="82" y="10" width="22" height="112" rx="4" fill="#272b35" />
          ${f.FLAG_CHARTER_RETRIEVED
            ? `<rect x="18" y="28" width="64" height="80" rx="4" fill="#14111f" stroke="${INK}" stroke-width="2" />
               <line x1="20" y1="68" x2="80" y2="68" stroke="#4f5666" stroke-width="2" />
               <text x="50" y="54" text-anchor="middle" font-size="18">🔓</text>`
            : `<rect x="18" y="26" width="74" height="84" rx="4" fill="#4f5666" stroke="${INK}" stroke-width="2" />
               <circle cx="55" cy="68" r="19" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
               <text x="55" y="74" text-anchor="middle" font-size="16">🔒</text>`}
          <text x="57" y="21" text-anchor="middle" fill="#f4f1de" font-size="8.5" font-weight="900">${esc(hub.locked_container.name.slice(0, 14).toUpperCase())}</text>
        `;
      case 'shop_rag':
        return `
          <ellipse cx="24" cy="32" rx="20" ry="4" fill="rgba(26,22,37,0.3)" />
          <rect x="4" y="4" width="40" height="26" rx="5" fill="#f4f1de" stroke="${INK}" stroke-width="2" />
          <text x="24" y="22" text-anchor="middle" font-size="16">🧻</text>
        `;
      case 'speakeasy_door':
        return `
          <ellipse cx="43" cy="170" rx="38" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="6" y="18" width="74" height="150" rx="5" fill="rgba(54,32,19,0.55)" stroke="${INK}" stroke-width="2" />
          <rect x="18" y="44" width="50" height="22" rx="4" fill="#14111f" stroke="#f5b82e" stroke-width="2" />
          <text x="43" y="61" text-anchor="middle" font-size="14">👀</text>
          <circle cx="69" cy="100" r="4.5" fill="#f5b82e" stroke="${INK}" stroke-width="1.5" />
          <rect x="5" y="0" width="76" height="16" rx="4" fill="#171226" stroke="#f5b82e" stroke-width="1.5" />
          <text x="43" y="11" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">SPEAKEASY</text>
        `;
      case 'mop_pail':
        return `
          <ellipse cx="26" cy="48" rx="22" ry="4.5" fill="rgba(26,22,37,0.36)" />
          <rect x="6" y="10" width="40" height="36" rx="6" fill="#adb5bd" stroke="${INK}" stroke-width="2" />
          <rect x="34" y="12" width="10" height="32" rx="3" fill="#868e96" />
          <text x="26" y="34" text-anchor="middle" font-size="20">🪣</text>
        `;
      case 'muddy_plate':
        return `
          <ellipse cx="32" cy="22" rx="28" ry="12" fill="${f.FLAG_PIN_CLEANED ? '#f5b82e' : '#3d2c1e'}" stroke="${INK}" stroke-width="2" />
          <text x="32" y="25" text-anchor="middle" fill="${f.FLAG_PIN_CLEANED ? INK : '#d6ccc2'}" font-size="9" font-weight="900">${f.FLAG_PIN_CLEANED ? founder.city_founder.founding_year + ' PIN' : 'MUD PLATE'}</text>
        `;
      default: {
        // Navigation Exit Signs
        const isBack = ent.id.endsWith('plaza') || ent.id.endsWith('hub');
        const fill = isBack ? '#48e5c2' : '#f5b82e';
        const shade = isBack ? '#2bb89a' : '#d99a16';
        const label = ent.id === 'exit_to_present_alley' ? 'ALLEY ➔'
          : ent.id === 'exit_to_present_plaza' ? '⬅ PLAZA'
          : ent.id === 'exit_to_past_alley' ? `${meta.eras.past_year} ALLEY ➔`
          : '⬅ HUB';
        return `
          <ellipse cx="${ent.w / 2}" cy="${ent.h - 2}" rx="${ent.w / 2 - 8}" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="2" y="2" width="${ent.w - 4}" height="${ent.h - 8}" rx="8" fill="${fill}" stroke="${INK}" stroke-width="2" />
          <rect x="4" y="${ent.h - 14}" width="${ent.w - 8}" height="6" rx="3" fill="${shade}" />
          <text x="${ent.w / 2}" y="${ent.h / 2 + 2}" text-anchor="middle" fill="${INK}" font-size="12" font-weight="900">${esc(label)}</text>
        `;
      }
    }
  }

  function renderSamPoseMarkup(frame) {
    const bob = frame === 'idle' ? 0 : -1.5;
    const leftLeg = frame === 'walk-1' ? 'rotate(-16 24 80)' : frame === 'walk-2' ? 'rotate(14 24 80)' : '';
    const rightLeg = frame === 'walk-1' ? 'rotate(14 38 80)' : frame === 'walk-2' ? 'rotate(-16 38 80)' : '';
    const leftArm = frame === 'walk-1' ? 'rotate(16 16 50)' : frame === 'walk-2' ? 'rotate(-14 16 50)' : '';
    const rightArm = frame === 'walk-1' ? 'rotate(-16 48 50)' : frame === 'walk-2' ? 'rotate(14 48 50)' : '';

    return `
      <ellipse cx="32" cy="110" rx="20" ry="5.5" fill="rgba(26,22,37,0.4)" />
      <g transform="translate(0, ${bob})">
        <!-- Satchel -->
        <rect x="11" y="54" width="12" height="22" rx="4" fill="#8f5319" stroke="${INK}" stroke-width="2" />
        <!-- Legs -->
        <g transform="${leftLeg}">
          <rect x="21" y="79" width="9" height="26" rx="3" fill="#2b3a67" stroke="${INK}" stroke-width="2" />
          <rect x="18" y="100" width="14" height="7" rx="3" fill="#f4f1de" stroke="${INK}" stroke-width="2" />
        </g>
        <g transform="${rightLeg}">
          <rect x="34" y="79" width="9" height="26" rx="3" fill="#1e294a" stroke="${INK}" stroke-width="2" />
          <rect x="33" y="100" width="14" height="7" rx="3" fill="#e94f8a" stroke="${INK}" stroke-width="2" />
        </g>
        <!-- Back Arm -->
        <g transform="${leftArm}">
          <rect x="12" y="47" width="8" height="24" rx="4" fill="#2aa88c" stroke="${INK}" stroke-width="2" />
        </g>
        <!-- Jacket Torso (2-tone cel shaded) -->
        <rect x="17" y="43" width="30" height="39" rx="8" fill="#48e5c2" stroke="${INK}" stroke-width="2" />
        <path d="M35,44 H41 A6,6 0 0,1 47,50 V75 A6,6 0 0,1 41,81 H35 Z" fill="#2bb89a" />
        <rect x="28" y="46" width="8" height="34" rx="2" fill="#171226" />
        <!-- Front Arm + Chrono Wristwatch -->
        <g transform="${rightArm}">
          <rect x="44" y="47" width="8" height="24" rx="4" fill="#48e5c2" stroke="${INK}" stroke-width="2" />
          <rect x="44" y="64" width="8" height="5" rx="1.5" fill="#f5b82e" stroke="${INK}" stroke-width="1.5" />
        </g>
        <!-- Head -->
        <circle cx="32" cy="26" r="15.5" fill="#ffd6a5" stroke="${INK}" stroke-width="2" />
        <path d="M16,22 Q24,6 42,12 Q49,15 47,23 Q34,14 16,22 Z" fill="#5c3317" stroke="${INK}" stroke-width="2" />
        <circle cx="37" cy="26" r="2.2" fill="${INK}" />
        <circle cx="28" cy="26" r="2.2" fill="${INK}" />
        <path d="M29,33 Q33,36 38,33" fill="none" stroke="${INK}" stroke-width="2" stroke-linecap="round" />
      </g>
    `;
  }

  function updateSamVisual() {
    const samEl = document.getElementById('sam-actor');
    if (!samEl) return;
    samEl.setAttribute('transform', `translate(${Math.round(sam.x - 32)}, ${Math.round(sam.y - 108)})`);
    const flipEl = samEl.querySelector('.sam-flip');
    if (flipEl) {
      flipEl.setAttribute('transform', sam.dir < 0 ? 'translate(64, 0) scale(-1, 1)' : '');
    }
    samEl.querySelectorAll('.sam-frame').forEach(el => {
      el.setAttribute('display', el.dataset.frame === sam.frame ? 'inline' : 'none');
    });
  }

  function renderPastAlleySapling() {
    if (state.screen !== 'past_alley') return '';
    const f = state.flags;
    const sx = f.WORLD_TREE_MOVED ? 420 : 615;
    return `
      <g class="sprite-entity" transform="translate(${sx - 34}, 218)">
        <ellipse cx="34" cy="112" rx="18" ry="4.5" fill="rgba(26,22,37,0.34)" />
        <line x1="34" y1="110" x2="34" y2="54" stroke="#6f4518" stroke-width="7" stroke-linecap="round" />
        <circle cx="34" cy="44" r="24" fill="#55a630" stroke="${INK}" stroke-width="2" />
        <rect x="-14" y="0" width="96" height="16" rx="4" fill="rgba(20,17,31,0.82)" />
        <text x="34" y="11" text-anchor="middle" fill="#a8f0c6" font-size="8.5" font-weight="900">${f.WORLD_TREE_MOVED ? 'REPLANTED SAPLING' : 'SAPLING'}</text>
      </g>
    `;
  }

  function renderHallOfFameDomeGlitch() {
    if (!pack || pack.pack_id !== 'us_oh_canton' || state.screen !== 'present_plaza' || state.flags.TIMELINE_RESTORED) {
      return '';
    }
    const glitchTitle = pack.city_metadata?.threatened_modern_landmark?.glitched_name || 'Pro Croquet Hall of Fame';
    return `
      <g id="dome-glitch-overlay" transform="translate(604, 62)">
        <defs>
          <pattern id="dome-scan-pat" width="8" height="6" patternUnits="userSpaceOnUse">
            <rect width="8" height="2" fill="rgba(72, 229, 194, 0.34)" />
            <rect y="3" width="8" height="1.5" fill="rgba(245, 184, 46, 0.28)" />
          </pattern>
        </defs>
        <g class="dome-glitch-overlay">
          <ellipse cx="68" cy="60" rx="64" ry="50" fill="url(#dome-scan-pat)" stroke="#48e5c2" stroke-width="2" stroke-dasharray="7,4" />
          <g class="dome-glitch-scanlines">
            <rect x="8" y="28" width="120" height="5" rx="2" fill="rgba(72, 229, 194, 0.48)" />
            <rect x="16" y="46" width="106" height="4" rx="2" fill="rgba(245, 184, 46, 0.48)" />
            <rect x="10" y="64" width="116" height="5" rx="2" fill="rgba(233, 79, 138, 0.38)" />
          </g>
          <!-- Croquet Mallet Hologram Icon -->
          <g transform="translate(52, 20)">
            <line x1="14" y1="6" x2="14" y2="34" stroke="#f5b82e" stroke-width="3.5" stroke-linecap="round" />
            <rect x="4" y="30" width="20" height="8" rx="3" fill="#48e5c2" stroke="${INK}" stroke-width="1.8" />
            <circle cx="28" cy="34" r="4.5" fill="#e94f8a" stroke="${INK}" stroke-width="1.5" />
          </g>
          <rect x="-18" y="88" width="172" height="22" rx="5" fill="rgba(20, 17, 31, 0.92)" stroke="#f5b82e" stroke-width="1.8" />
          <text x="68" y="103" text-anchor="middle" fill="#48e5c2" font-size="9.5" font-weight="900">${esc(glitchTitle.toUpperCase())}</text>
        </g>
      </g>
    `;
  }

  function renderScene() {
    const scr = pack.screens[state.screen];
    dom.sceneTitle.textContent = scr.title;
    dom.sceneSub.textContent = scr.subtitle;

    const layout = getScreenLayout(state.screen);
    if (sam.screen !== state.screen) {
      sam.x = layout.samDefault.x;
      sam.y = layout.samDefault.y;
      sam.dir = 1;
      sam.frame = 'idle';
      sam.screen = state.screen;
    }

    const visibleEntities = layout.entities.filter(e => e.visible !== false);

    // Layer 0: Attempt WebP background plate, fallback to procedural SVG backdrop
    const plateUrl = `./assets/packs/${pack.pack_id}/bg_${state.screen}.webp`;
    if (dom.bgPlateImg) {
      dom.bgPlateImg.dataset.expectedSrc = plateUrl;
      dom.bgPlateImg.onload = () => {
        if (dom.bgPlateImg.dataset.expectedSrc !== plateUrl) return;
        dom.bgPlateImg.classList.add('loaded');
        const backdrop = document.getElementById('layer-0-backdrop');
        if (backdrop) backdrop.style.display = 'none';
      };
      dom.bgPlateImg.onerror = () => {
        if (dom.bgPlateImg.dataset.expectedSrc !== plateUrl) return;
        dom.bgPlateImg.classList.remove('loaded');
        const backdrop = document.getElementById('layer-0-backdrop');
        if (backdrop) backdrop.style.display = '';
      };
      dom.bgPlateImg.classList.remove('loaded');
      dom.bgPlateImg.src = plateUrl;
    }

    // Layer 1: Scaled sprites + Walking Sam
    const propSpritesHtml = visibleEntities
      .map(ent => `<g class="sprite-entity" data-sprite-id="${ent.id}" transform="translate(${ent.x}, ${ent.y})">${renderEntitySprite(ent)}</g>`)
      .join('\n');

    const samHtml = `
      <g id="sam-actor" class="sprite-entity" transform="translate(${Math.round(sam.x - 32)}, ${Math.round(sam.y - 108)})">
        <g class="sam-flip" transform="${sam.dir < 0 ? 'translate(64, 0) scale(-1, 1)' : ''}">
          <g class="sam-frame" data-frame="idle" display="${sam.frame === 'idle' ? 'inline' : 'none'}">${renderSamPoseMarkup('idle')}</g>
          <g class="sam-frame" data-frame="walk-1" display="${sam.frame === 'walk-1' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-1')}</g>
          <g class="sam-frame" data-frame="walk-2" display="${sam.frame === 'walk-2' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-2')}</g>
        </g>
      </g>
    `;

    // Layer 2: Invisible SVG hitbox polygons/rects from exact (x, y, w, h) bounds
    const hotspotsHtml = visibleEntities
      .map(ent => `<rect class="hotspot" data-id="${ent.id}" data-name="${esc(ent.name)}" x="${ent.x}" y="${ent.y}" width="${ent.w}" height="${ent.h}" rx="6" />`)
      .join('\n');

    dom.sceneSvg.innerHTML = `
      <g id="layer-0-backdrop">${renderBackdrop(state.screen)}</g>
      <g id="layer-1-sprites">
        ${renderHallOfFameDomeGlitch()}
        ${renderPastAlleySapling()}
        ${propSpritesHtml}
        ${samHtml}
      </g>
      <g id="layer-2-hotspots">
        ${hotspotsHtml}
      </g>
    `;

    // Bind Layer 2 hotspot listeners + Walking Sam interaction timing
    const entityById = Object.fromEntries(visibleEntities.map(e => [e.id, e]));
    dom.sceneSvg.querySelectorAll('.hotspot').forEach(el => {
      const id = el.dataset.id;
      const spriteEl = dom.sceneSvg.querySelector(`[data-sprite-id="${id}"]`);
      el.addEventListener('mouseenter', () => {
        el.classList.add('hovered');
        if (spriteEl) spriteEl.classList.add('hovered');
        updateSentence(el.dataset.name);
      });
      el.addEventListener('mouseleave', () => {
        el.classList.remove('hovered');
        if (spriteEl) spriteEl.classList.remove('hovered');
        updateSentence();
      });
      el.addEventListener('click', () => {
        const ent = entityById[id];
        if (!ent) return handleHotspot(id);

        const tx = clamp(ent.standX ?? (ent.x + ent.w / 2), 48, 912);
        const ty = clamp(ent.standY ?? 354, 330, 365);
        const entCx = ent.x + ent.w / 2;

        // Second click on same walking target snaps immediately
        if (walkAnim && walkAnim.targetId === id) {
          cancelWalk();
          sam.x = tx;
          sam.y = ty;
          sam.dir = entCx < sam.x ? -1 : 1;
          updateSamVisual();
          return handleHotspot(id);
        }

        const dist = Math.hypot(tx - sam.x, ty - sam.y);
        if (dist < 18) {
          cancelWalk();
          sam.dir = entCx < sam.x ? -1 : 1;
          updateSamVisual();
          return handleHotspot(id);
        }

        cancelWalk();
        const startX = sam.x;
        const startY = sam.y;
        const duration = clamp((dist / 290) * 1000, 180, 820);
        const startTime = performance.now();
        sam.dir = tx < startX ? -1 : 1;

        const step = (now) => {
          const t = Math.min(1, (now - startTime) / duration);
          sam.x = startX + (tx - startX) * t;
          sam.y = startY + (ty - startY) * t;
          sam.frame = Math.floor((now - startTime) / 115) % 2 === 0 ? 'walk-1' : 'walk-2';
          updateSamVisual();

          if (t < 1) {
            walkAnim.rafId = requestAnimationFrame(step);
          } else {
            walkAnim = null;
            sam.x = tx;
            sam.y = ty;
            sam.dir = entCx < sam.x ? -1 : 1;
            sam.frame = 'idle';
            updateSamVisual();
            handleHotspot(id);
          }
        };

        walkAnim = { targetId: id, rafId: requestAnimationFrame(step) };
      });
    });
  }

  function giveHint() {
    SFX.click();
    const f = state.flags;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;
    if (!f.CHRONO_UNLOCKED) {
      return say('Hint', `Go to the 2026 Alley, grab the ${itemName('item_timken_grease')} from the cart, use it on the rusted shadowbox, unscrew it with your Pocket Quarter, and insert the emblem into the Chrono-Booth!`);
    }
    if (!f.FLAG_SEATING_FIXED) {
      return say('Hint', `Grab the souvenir part from the 2026 Plaza Kiosk, COMBINE it with your ${itemName('item_timken_grease')}, then give the greased part to the ${pack.templates.LOCAL_INVENTION_FIX.historical_payload.mechanic_name} in 1920.`);
    }
    if (!f.FLAG_REFRESHMENTS_DELIVERED) {
      return say('Hint', `Read the Framed Historic Menu in the 2026 Alley for the speakeasy password, grab the Empty Tin Mop Pail in the 1920 Alley, knock on the Speakeasy Door, and bring the cold pail to ${hub.vip_npcs[0].name}!`);
    }
    if (!f.FLAG_CHARTER_RETRIEVED) {
      return say('Hint', `Pick up the Oily Shop Rag in 1920, wipe the muddy plate in the 1920 Alley, talk to the Parks Worker to move the tree, then open the uncrushed Archive Lockbox in 2026 to get the safe code (${hub.locked_container.combination_code})!`);
    }
    if (!f.TIMELINE_RESTORED) {
      return say('Hint', `You have everything! Talk to ${hub.host_npc.name} or give the charter to ${hub.vip_npcs[0].name} to save history!`);
    }
    return say('Hint', `Timeline restored! Try switching cities in the top dropdown (e.g., Akron) to see the exact same engine run on a new JSON pack!`);
  }

  function clearHotspotMagnifier() {
    if (magnifyTimer) {
      clearTimeout(magnifyTimer);
      magnifyTimer = null;
    }
    dom.sceneSvg.classList.remove('magnified');
    dom.btnMagnify.classList.remove('active');
    dom.hotspotOverlay.innerHTML = '';
  }

  function triggerHotspotMagnifier() {
    SFX.click();
    clearHotspotMagnifier();
    const stageRect = dom.stageWrapper.getBoundingClientRect();
    if (!stageRect.width || !stageRect.height) return;

    dom.sceneSvg.classList.add('magnified');
    dom.btnMagnify.classList.add('active');

    dom.sceneSvg.querySelectorAll('.hotspot').forEach(el => {
      const rect = el.getBoundingClientRect();
      if (!rect.width && !rect.height) return;
      const cx = rect.left + rect.width / 2 - stageRect.left;
      const cy = rect.top + rect.height / 2 - stageRect.top;
      const xPct = Math.min(88, Math.max(12, (cx / stageRect.width) * 100));
      const yPct = Math.min(88, Math.max(16, (cy / stageRect.height) * 100));

      const tag = document.createElement('span');
      tag.className = 'hotspot-tag';
      tag.textContent = el.dataset.name || el.dataset.id;
      tag.style.left = `${xPct}%`;
      tag.style.top = `${yPct}%`;
      dom.hotspotOverlay.appendChild(tag);
    });

    magnifyTimer = setTimeout(clearHotspotMagnifier, 3000);
  }

  function closeMobileMenu() {
    dom.toolbarControls.classList.remove('open');
    dom.btnMenuToggle.setAttribute('aria-expanded', 'false');
  }

  function toggleMobileMenu() {
    SFX.click();
    const isOpen = dom.toolbarControls.classList.toggle('open');
    dom.btnMenuToggle.setAttribute('aria-expanded', String(isOpen));
  }

  function openResetModal() {
    if (!pack) return;
    SFX.click();
    closeMobileMenu();
    dom.resetModalDesc.textContent = `Clear saved progress for ${pack.city_metadata.city_name} (${pack.pack_id}) and restart from the beginning? Progress saved for other cities will not be affected.`;
    dom.resetModal.classList.add('open');
  }

  function resetActivePack() {
    if (!pack) return;
    SFX.click();
    try {
      localStorage.removeItem(getSaveKey(pack.pack_id));
    } catch (err) {
      console.warn('Unable to clear saved progress:', err);
    }
    dom.resetModal.classList.remove('open');
    bootPack(pack, { skipLoad: true });
  }

  async function copyDebugState() {
    if (!pack || !state) return;
    SFX.click();
    const snapshot = {
      ...buildSavePayload(),
      verb: state.verb,
      selectedItem: state.selectedItem,
    };
    const text = JSON.stringify(snapshot, null, 2);
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) {
      copied = false;
    }
    if (!copied) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      ta.style.top = '0';
      dom.jsonModal.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      try {
        copied = document.execCommand('copy');
      } catch (_) {
        copied = false;
      }
      dom.jsonModal.removeChild(ta);
    }
    if (copyFeedbackTimer) clearTimeout(copyFeedbackTimer);
    dom.copyDebugFeedback.textContent = copied
      ? 'Debug state copied to clipboard!'
      : 'Copy blocked by browser; check console or permissions.';
    copyFeedbackTimer = setTimeout(() => {
      dom.copyDebugFeedback.textContent = '';
    }, 2500);
  }

  function bootPack(loadedPack, options = {}) {
    pack = loadedPack;
    cancelWalk();
    sam.screen = null;
    clearHotspotMagnifier();
    closeDialogue();
    const loaded = options.skipLoad
      ? { state: createFreshState(), restored: false }
      : loadSavedState(loadedPack);
    state = loaded.state;
    SFX.setEra(state.screen.startsWith('past_') ? 'past' : 'present');
    safeDials = [0, 0, 0];
    dom.corsBanner.classList.remove('show');
    dom.brandTitle.textContent = `CHRONO-${pack.city_metadata.city_name.toUpperCase()}`;
    dom.brandSub.textContent = `${pack.city_metadata.act_title} (${pack.pack_id}.json)`;
    dom.jsonViewer.textContent = JSON.stringify(pack, null, 2);
    renderInventory();
    renderScene();
    updateBadges();
    setVerb('smart');
    if (loaded.restored) {
      const scrTitle = pack.screens[state.screen]?.title || state.screen;
      say('Narrator', `Resumed saved ${pack.city_metadata.city_name} progress in ${scrTitle}.`);
    } else {
      say('Narrator', pack.dialogue.intro_banner);
    }
  }

  async function loadPackByUrl(url) {
    try {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      bootPack(data);
    } catch (err) {
      console.error('Failed to fetch city pack:', err);
      dom.corsBanner.classList.add('show');
      say('Narrator', `Could not fetch ${url}. If running from file://, start a local server or click "Load JSON Pack" above to select packs/us_oh_canton.json.`);
    }
  }

  async function init() {
    // Unlock procedural Web Audio ambient/SFX safely on first user gesture
    const unlockOnce = () => {
      SFX.unlock();
      window.removeEventListener('pointerdown', unlockOnce);
      window.removeEventListener('keydown', unlockOnce);
    };
    window.addEventListener('pointerdown', unlockOnce, { passive: true });
    window.addEventListener('keydown', unlockOnce, { passive: true });

    // Wire up UI controls
    dom.verbGrid.querySelectorAll('.verb-btn').forEach(btn => {
      btn.onclick = () => {
        SFX.click();
        setVerb(btn.dataset.verb);
      };
    });

    dom.mobileVerbStrip.querySelectorAll('.mobile-verb-btn').forEach(btn => {
      btn.onclick = () => {
        SFX.click();
        const nextVerb = state.verb === btn.dataset.verb ? 'smart' : btn.dataset.verb;
        setVerb(nextVerb);
      };
    });

    dom.btnMenuToggle.onclick = toggleMobileMenu;
    dom.btnMagnify.onclick = triggerHotspotMagnifier;

    ['present_plaza', 'present_alley', 'past_hub', 'past_alley'].forEach(id => {
      document.getElementById(`nav-${id}`).onclick = () => goToScreen(id);
    });

    document.getElementById('btn-hint').onclick = giveHint;
    document.getElementById('btn-hint-mobile').onclick = giveHint;
    document.getElementById('btn-reset').onclick = openResetModal;
    document.getElementById('btn-close-reset').onclick = () => dom.resetModal.classList.remove('open');
    document.getElementById('btn-cancel-reset').onclick = () => dom.resetModal.classList.remove('open');
    document.getElementById('btn-confirm-reset').onclick = resetActivePack;
    document.getElementById('btn-sfx').onclick = (e) => {
      const on = SFX.toggle();
      e.target.textContent = `SFX: ${on ? 'ON' : 'OFF'}`;
    };

    document.getElementById('btn-inspect-json').onclick = () => {
      closeMobileMenu();
      dom.copyDebugFeedback.textContent = '';
      dom.jsonModal.classList.add('open');
    };
    document.getElementById('btn-copy-debug-state').onclick = copyDebugState;
    document.getElementById('btn-close-json').onclick = () => dom.jsonModal.classList.remove('open');
    document.getElementById('btn-close-safe').onclick = () => dom.safeModal.classList.remove('open');
    document.getElementById('btn-try-safe').onclick = trySafeCombo;
    document.getElementById('btn-close-victory').onclick = () => dom.victoryModal.classList.remove('open');
    document.getElementById('btn-play-again').onclick = () => {
      dom.victoryModal.classList.remove('open');
      if (pack) resetActivePack();
    };

    document.querySelectorAll('[data-dial]').forEach(btn => {
      btn.onclick = () => {
        SFX.click();
        const idx = Number(btn.dataset.dial);
        const delta = Number(btn.dataset.delta);
        safeDials[idx] = (safeDials[idx] + delta + 100) % 100;
        updateSafeDialDisplay();
      };
    });

    dom.customPackInput.onchange = (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const parsed = JSON.parse(reader.result);
          bootPack(parsed);
        } catch (err) {
          alert('Invalid JSON file: ' + err.message);
        }
      };
      reader.readAsText(file);
    };

    // Load manifest & default pack (or ?pack= query param)
    const params = new URLSearchParams(window.location.search);
    const requestedPack = params.get('pack');

    try {
      const res = await fetch('./packs/manifest.json');
      if (!res.ok) throw new Error('Manifest load failed');
      const manifest = await res.json();
      dom.packSelector.innerHTML = '';
      manifest.packs.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.file;
        opt.textContent = p.label;
        if ((requestedPack && p.pack_id === requestedPack) || (!requestedPack && p.pack_id === manifest.default_pack)) {
          opt.selected = true;
        }
        dom.packSelector.appendChild(opt);
      });
      dom.packSelector.onchange = () => {
        closeMobileMenu();
        loadPackByUrl(`./${dom.packSelector.value}`);
      };
      await loadPackByUrl(`./${dom.packSelector.value}`);
    } catch (err) {
      // Fallback directly to us_oh_canton.json if manifest missing
      await loadPackByUrl('./packs/us_oh_canton.json');
    }
  }

  return { init };
})();

window.addEventListener('DOMContentLoaded', Engine.init);
