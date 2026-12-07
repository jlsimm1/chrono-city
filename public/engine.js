/**
 * CHRONO-CITY Adventure Engine (v1.0)
 * Data-driven SCUMM-style point-and-click engine that dynamically loads
 * any City Pack JSON conforming to packs/schema-v1.json.
 */

const SFX = (() => {
  let ctx = null;
  let enabled = true;

  function ensure() {
    if (!enabled) return null;
    if (!ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) ctx = new AudioCtx();
    }
    if (ctx && ctx.state === 'suspended') ctx.resume();
    return ctx;
  }

  function tone(freq, dur, type = 'square', vol = 0.06, delay = 0) {
    const c = ensure();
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
    toggle() {
      enabled = !enabled;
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
      tone(220, 0.09, 'sine', 0.07, 0);
      tone(440, 0.09, 'sine', 0.07, 0.07);
      tone(880, 0.12, 'sine', 0.07, 0.14);
      tone(660, 0.16, 'triangle', 0.06, 0.24);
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

  const dom = {
    corsBanner: document.getElementById('cors-banner'),
    brandTitle: document.getElementById('brand-title'),
    brandSub: document.getElementById('brand-sub'),
    toolbarControls: document.getElementById('toolbar-controls'),
    btnMenuToggle: document.getElementById('btn-menu-toggle'),
    packSelector: document.getElementById('pack-selector'),
    customPackInput: document.getElementById('custom-pack-input'),
    stageWrapper: document.getElementById('stage-wrapper'),
    sceneSvg: document.getElementById('scene-svg'),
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

  function goToScreen(screenId, silent = false) {
    if (screenId.startsWith('past_') && !state.flags.CHRONO_UNLOCKED) {
      SFX.error();
      say('Sam', `The Chrono-Booth is locked! I need a physical ${pack.city_metadata.eras.past_year} artifact (${pack.city_metadata.anchor_item_name}) to jump back in time.`);
      return;
    }
    const eraChanged = (state.screen.startsWith('past_') !== screenId.startsWith('past_'));
    state.screen = screenId;
    clearHotspotMagnifier();
    closeDialogue();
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

  // Dynamic Cartoon SVG Renderer
  function renderScene() {
    const f = state.flags;
    const scr = pack.screens[state.screen];
    dom.sceneTitle.textContent = scr.title;
    dom.sceneSub.textContent = scr.subtitle;

    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const invFix = pack.templates.LOCAL_INVENTION_FIX.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;
    const founder = pack.templates.FOUNDER_RIPPLE_BLOCKER.historical_payload;

    let svg = '';

    if (state.screen === 'present_plaza') {
      const lmName = f.TIMELINE_RESTORED
        ? meta.threatened_modern_landmark.real_name
        : meta.threatened_modern_landmark.glitched_name;
      const skyTop = f.TIMELINE_RESTORED ? '#2b59c3' : '#4a1c5e';
      const skyBot = f.TIMELINE_RESTORED ? '#85c7f2' : '#d65db1';

      svg = `
        <defs>
          <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${skyTop}" />
            <stop offset="100%" stop-color="${skyBot}" />
          </linearGradient>
        </defs>
        <rect width="960" height="430" fill="url(#sky)" />
        <!-- City Skyline -->
        <polygon points="0,280 0,140 95,125 130,280" fill="#231c3d" />
        <polygon points="120,280 140,100 240,110 250,280" fill="#2e254f" />
        <polygon points="690,280 710,120 820,105 840,280" fill="#271f42" />
        <polygon points="830,280 850,145 960,135 960,280" fill="#1e1736" />

        <!-- Threatened Modern Landmark Dome / Glitch -->
        <g transform="translate(320, 46)">
          ${f.TIMELINE_RESTORED
            ? `<ellipse cx="160" cy="140" rx="115" ry="70" fill="#f5b82e" stroke="#1b1429" stroke-width="5"/>
               <rect x="45" y="135" width="230" height="80" fill="#e8e2d0" stroke="#1b1429" stroke-width="4"/>
               <text x="160" y="115" text-anchor="middle" font-size="32">🏈</text>`
            : `<rect x="40" y="90" width="240" height="120" rx="12" fill="#ff6b9d" stroke="#1b1429" stroke-width="5" stroke-dasharray="10,6"/>
               <text x="160" y="140" text-anchor="middle" font-size="38">🏏</text>
               <text x="160" y="172" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">TEMPORAL GLITCH!</text>`}
          <rect x="10" y="185" width="300" height="34" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="3"/>
          <text x="160" y="207" text-anchor="middle" fill="#f5b82e" font-size="14" font-weight="900">${esc(lmName.toUpperCase())}</text>
        </g>

        <!-- Plaza Ground -->
        <polygon points="0,275 960,275 960,430 0,430" fill="#706b82" stroke="#1b1429" stroke-width="4" />
        <line x1="0" y1="330" x2="960" y2="330" stroke="#575266" stroke-width="3" />

        <!-- Chrono-Booth -->
        <g class="hotspot" data-id="chrono_booth" data-name="Chrono-Booth (${esc(meta.time_machine_core.historic_brand)})">
          <rect x="65" y="180" width="102" height="185" rx="10" fill="#3a86ff" stroke="#14111f" stroke-width="5"/>
          <rect x="80" y="198" width="72" height="72" rx="6" fill="${f.CHRONO_UNLOCKED ? '#48e5c2' : '#ff595e'}" stroke="#14111f" stroke-width="3"/>
          <text x="116" y="242" text-anchor="middle" font-size="30">${f.CHRONO_UNLOCKED ? '⏱️' : '🔒'}</text>
          <rect x="75" y="282" width="82" height="24" rx="4" fill="#171226"/>
          <text x="116" y="298" text-anchor="middle" fill="#f5b82e" font-size="11" font-weight="900">${f.CHRONO_UNLOCKED ? 'JUMP ' + meta.eras.past_year : 'LOCKED'}</text>
        </g>

        <!-- Tour Guide -->
        <g class="hotspot" data-id="tour_guide" data-name="${esc(meta.tour_guide_org)} Tour Guide">
          <ellipse cx="265" cy="368" rx="28" ry="10" fill="rgba(0,0,0,0.35)"/>
          <rect x="246" y="268" width="38" height="86" rx="12" fill="#e94f8a" stroke="#14111f" stroke-width="4"/>
          <circle cx="265" cy="244" r="22" fill="#ffd6a5" stroke="#14111f" stroke-width="4"/>
          <rect x="278" y="286" width="22" height="28" fill="#f4f1de" stroke="#14111f" stroke-width="3"/>
          <text x="265" y="250" text-anchor="middle" font-size="16">${f.TIMELINE_RESTORED ? '😄' : '😱'}</text>
          <text x="265" y="392" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">Tour Guide</text>
        </g>

        <!-- Made in City Kiosk -->
        <g class="hotspot" data-id="kiosk" data-name="${esc(invFix.local_manufacturer.kiosk_label)} Kiosk">
          <rect x="385" y="220" width="155" height="145" rx="8" fill="#f5b82e" stroke="#14111f" stroke-width="5"/>
          <rect x="396" y="232" width="133" height="50" rx="4" fill="#171226"/>
          <text x="462" y="253" text-anchor="middle" fill="#48e5c2" font-size="11" font-weight="900">MADE IN ${esc(meta.city_name.toUpperCase())}</text>
          <text x="462" y="272" text-anchor="middle" fill="#f5b82e" font-size="11" font-weight="900">${esc(invFix.local_manufacturer.company_name)}</text>
          <rect x="405" y="294" width="115" height="44" rx="5" fill="#fff3bf" stroke="#14111f" stroke-width="3"/>
          <text x="462" y="322" text-anchor="middle" font-size="22">${f.HAS_TOOK_BEARING ? '✅' : '⚙️'}</text>
        </g>

        <!-- Archive Lockbox -->
        <g class="hotspot" data-id="archive_lockbox" data-name="${esc(founder.present_blocked_prop.name)}">
          <rect x="655" y="318" width="90" height="58" rx="6" fill="#5c677d" stroke="#14111f" stroke-width="4"/>
          <rect x="688" y="338" width="24" height="16" rx="3" fill="#f5b82e" stroke="#14111f" stroke-width="2"/>
          <text x="700" y="394" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">Archive Lockbox</text>
        </g>

        <!-- Giant Regional Tree (Moves via Past Ripple!) -->
        <g class="hotspot" data-id="buckeye_tree" data-name="Giant ${esc(founder.regional_tree_species)}" transform="translate(${f.WORLD_TREE_MOVED ? -495 : 0}, 0)">
          <path d="M685,345 Q665,375 640,380 M715,345 Q735,375 760,380" stroke="#5c3a21" stroke-width="10" fill="none" stroke-linecap="round"/>
          <rect x="682" y="220" width="38" height="135" fill="#6f4518" stroke="#14111f" stroke-width="4"/>
          <circle cx="700" cy="185" r="68" fill="#2b9348" stroke="#14111f" stroke-width="5"/>
          <circle cx="655" cy="215" r="46" fill="#55a630" stroke="#14111f" stroke-width="4"/>
          <circle cx="748" cy="215" r="46" fill="#55a630" stroke="#14111f" stroke-width="4"/>
          <text x="700" y="192" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">${f.WORLD_TREE_MOVED ? 'MOVED TREE!' : 'CRUSHING ROOTS!'}</text>
        </g>

        <!-- Exit Sign to Alley -->
        <g class="hotspot" data-id="exit_to_present_alley" data-name="Walk to ${esc(biz.business_name)} Alley">
          <rect x="830" y="305" width="115" height="52" rx="8" fill="#f5b82e" stroke="#14111f" stroke-width="4"/>
          <text x="887" y="328" text-anchor="middle" fill="#14111f" font-size="13" font-weight="900">TO ALLEY ➔</text>
          <text x="887" y="346" text-anchor="middle" fill="#14111f" font-size="10" font-weight="800">${esc(biz.business_name)}</text>
        </g>
      `;
    } else if (state.screen === 'present_alley') {
      svg = `
        <rect width="960" height="430" fill="#2b213a" />
        <!-- Brick Tavern Wall -->
        <rect x="40" y="25" width="880" height="280" fill="#8d3b3b" stroke="#14111f" stroke-width="5"/>
        <rect x="260" y="42" width="440" height="48" rx="8" fill="#171226" stroke="#f5b82e" stroke-width="4"/>
        <text x="480" y="72" text-anchor="middle" fill="#f5b82e" font-size="20" font-weight="900">${esc(biz.business_name.toUpperCase())} — EST. ${esc(biz.established_year)}</text>

        <!-- Alley Pavement -->
        <rect x="0" y="305" width="960" height="125" fill="#4f4a5c" stroke="#14111f" stroke-width="4"/>

        <!-- Framed Historic Menu -->
        <g class="hotspot" data-id="historic_menu" data-name="Framed Historic Menu (${esc(biz.established_year)})">
          <rect x="130" y="122" width="180" height="135" rx="6" fill="#f4f1de" stroke="#f5b82e" stroke-width="6"/>
          <text x="220" y="152" text-anchor="middle" fill="#14111f" font-size="13" font-weight="900">HISTORIC MENU</text>
          <line x1="150" y1="164" x2="290" y2="164" stroke="#8d3b3b" stroke-width="3"/>
          <text x="220" y="190" text-anchor="middle" fill="#4a1c5e" font-size="12" font-weight="800">1920 Speakeasy Lore</text>
          <text x="220" y="216" text-anchor="middle" fill="#14111f" font-size="11">Click to read secret</text>
          <text x="220" y="234" text-anchor="middle" fill="#14111f" font-size="11">Prohibition password!</text>
        </g>

        <!-- Rusted 1920 Shadowbox -->
        <g class="hotspot" data-id="shadowbox" data-name="Rusted ${meta.eras.past_year} Shadowbox">
          <rect x="425" y="130" width="150" height="120" rx="6" fill="#3a2f2d" stroke="${f.SHADOWBOX_GREASED ? '#48e5c2' : '#c96b2c'}" stroke-width="6"/>
          <rect x="442" y="146" width="116" height="88" fill="#1f1a30" stroke="#14111f" stroke-width="3"/>
          <text x="500" y="200" text-anchor="middle" font-size="38">${f.HAS_TOOK_EMBLEM ? '⬜' : '🛡️'}</text>
          <text x="500" y="270" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">${f.HAS_TOOK_EMBLEM ? 'Empty Shadowbox' : f.SHADOWBOX_GREASED ? 'Greased! Use Quarter' : 'Rusted Shadowbox'}</text>
        </g>

        <!-- Maintenance Cart -->
        <g class="hotspot" data-id="maintenance_cart" data-name="Street Maintenance Cart">
          <rect x="680" y="255" width="150" height="82" rx="8" fill="#ff9f1c" stroke="#14111f" stroke-width="4"/>
          <circle cx="710" cy="348" r="16" fill="#171226" stroke="#f4f1de" stroke-width="3"/>
          <circle cx="800" cy="348" r="16" fill="#171226" stroke="#f4f1de" stroke-width="3"/>
          <text x="755" y="305" text-anchor="middle" font-size="30">${f.HAS_TOOK_GREASE ? '🧰' : '🛢️'}</text>
          <text x="755" y="384" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">${f.HAS_TOOK_GREASE ? 'Maintenance Cart' : 'Cart (+Bearing Grease)'}</text>
        </g>

        <!-- Exit back to Plaza -->
        <g class="hotspot" data-id="exit_to_present_plaza" data-name="Back to ${esc(hub.modern_site_name)}">
          <rect x="24" y="340" width="145" height="52" rx="8" fill="#48e5c2" stroke="#14111f" stroke-width="4"/>
          <text x="96" y="371" text-anchor="middle" fill="#14111f" font-size="13" font-weight="900">⬅ BACK TO PLAZA</text>
        </g>
      `;
    } else if (state.screen === 'past_hub') {
      svg = `
        <!-- Wacky 1920 Showroom Interior -->
        <rect width="960" height="430" fill="#d9a05b" />
        <polygon points="0,0 960,0 960,275 0,275" fill="#e6be8a" stroke="#14111f" stroke-width="4"/>
        <!-- Checkered Showroom Floor -->
        <polygon points="0,275 960,275 960,430 0,430" fill="#b5651d" stroke="#14111f" stroke-width="4"/>
        <line x1="0" y1="325" x2="960" y2="325" stroke="#8a4710" stroke-width="3"/>
        <line x1="0" y1="378" x2="960" y2="378" stroke="#8a4710" stroke-width="3"/>

        <!-- Banner -->
        <polygon points="180,22 780,12 770,68 190,74" fill="#8d1b3d" stroke="#14111f" stroke-width="4"/>
        <text x="480" y="49" text-anchor="middle" fill="#f5b82e" font-size="17" font-weight="900">${esc(hub.venue_name.toUpperCase())} — ${esc(hub.event_date.toUpperCase())}</text>

        <!-- Diebold Safe -->
        <g class="hotspot" data-id="diebold_safe" data-name="${esc(hub.locked_container.name)}">
          <rect x="745" y="135" width="135" height="150" rx="10" fill="#3a404d" stroke="#14111f" stroke-width="5"/>
          <circle cx="812" cy="208" r="28" fill="${f.FLAG_CHARTER_RETRIEVED ? '#69db7c' : '#f5b82e'}" stroke="#14111f" stroke-width="4"/>
          <text x="812" y="216" text-anchor="middle" font-size="22">${f.FLAG_CHARTER_RETRIEVED ? '🔓' : '🔒'}</text>
          <text x="812" y="158" text-anchor="middle" fill="#f4f1de" font-size="11" font-weight="900">${esc(hub.locked_container.name.toUpperCase())}</text>
        </g>

        <!-- Jammed / Fixed 1920 Hupmobile -->
        <g class="hotspot" data-id="hupmobile" data-name="${esc(invFix.broken_prop_past.name)}" transform="translate(${f.FLAG_SEATING_FIXED ? 210 : 0}, 0)">
          <rect x="40" y="195" width="245" height="90" rx="16" fill="#216869" stroke="#14111f" stroke-width="5"/>
          <rect x="85" y="150" width="145" height="52" rx="10" fill="#9cc5a1" stroke="#14111f" stroke-width="4"/>
          <!-- Wide Running Board -->
          <rect x="52" y="276" width="220" height="16" rx="4" fill="#f5b82e" stroke="#14111f" stroke-width="3"/>
          <circle cx="95" cy="296" r="28" fill="#171226" stroke="#f4f1de" stroke-width="4"/>
          <circle cx="235" cy="296" r="28" fill="#171226" stroke="${f.FLAG_SEATING_FIXED ? '#69db7c' : '#ff595e'}" stroke-width="5"/>
          <text x="162" y="248" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">${f.FLAG_SEATING_FIXED ? 'ROLLING LUXURY SEATING!' : 'JAMMED AXLE!'}</text>
        </g>

        <!-- Showroom Mechanic -->
        <g class="hotspot" data-id="mechanic" data-name="${esc(invFix.mechanic_name)}">
          <rect x="288" y="268" width="40" height="72" rx="10" fill="#2b59c3" stroke="#14111f" stroke-width="4"/>
          <circle cx="308" cy="246" r="20" fill="#ffd6a5" stroke="#14111f" stroke-width="4"/>
          <text x="308" y="252" text-anchor="middle" font-size="15">${f.FLAG_SEATING_FIXED ? '😎' : '🔧'}</text>
          <text x="308" y="360" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">${esc(invFix.mechanic_name)}</text>
        </g>

        <!-- Ralph Hay (Host) -->
        <g class="hotspot" data-id="ralph_hay" data-name="${esc(hub.host_npc.name)}">
          <rect x="620" y="232" width="48" height="106" rx="12" fill="#7209b7" stroke="#14111f" stroke-width="4"/>
          <circle cx="644" cy="206" r="24" fill="#ffd6a5" stroke="#14111f" stroke-width="4"/>
          <text x="644" y="214" text-anchor="middle" font-size="18">😅</text>
          <text x="644" y="358" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">${esc(hub.host_npc.name)}</text>
        </g>

        <!-- Jim Thorpe (VIP 1) -->
        <g class="hotspot" data-id="jim_thorpe" data-name="${esc(hub.vip_npcs[0].name)}">
          <rect x="520" y="${f.FLAG_SEATING_FIXED ? 215 : 238}" width="48" height="102" rx="12" fill="#b5179e" stroke="#14111f" stroke-width="4"/>
          <circle cx="544" cy="${f.FLAG_SEATING_FIXED ? 190 : 213}" r="24" fill="#e0a96d" stroke="#14111f" stroke-width="4"/>
          <text x="544" y="${f.FLAG_SEATING_FIXED ? 198 : 221}" text-anchor="middle" font-size="18">${f.FLAG_REFRESHMENTS_DELIVERED ? '🍺' : '😐'}</text>
          <text x="544" y="362" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">${esc(hub.vip_npcs[0].name)}</text>
        </g>

        <!-- George Halas (VIP 2) -->
        <g class="hotspot" data-id="george_halas" data-name="${esc(hub.vip_npcs[1].name)}">
          <rect x="420" y="${f.FLAG_SEATING_FIXED ? 215 : 244}" width="46" height="96" rx="12" fill="#1d3557" stroke="#14111f" stroke-width="4"/>
          <circle cx="443" cy="${f.FLAG_SEATING_FIXED ? 190 : 219}" r="23" fill="#ffd6a5" stroke="#14111f" stroke-width="4"/>
          <text x="443" y="${f.FLAG_SEATING_FIXED ? 198 : 227}" text-anchor="middle" font-size="18">${f.FLAG_SEATING_FIXED ? '😁' : '😤'}</text>
          <text x="443" y="362" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">${esc(hub.vip_npcs[1].name)}</text>
        </g>

        <!-- Oily Shop Rag on Counter -->
        ${!f.HAS_TOOK_RAG ? `
          <g class="hotspot" data-id="shop_rag" data-name="${esc(itemName('item_oily_shop_rag'))}">
            <rect x="695" y="295" width="46" height="32" rx="6" fill="#f4f1de" stroke="#14111f" stroke-width="3"/>
            <text x="718" y="317" text-anchor="middle" font-size="20">🧻</text>
            <text x="718" y="344" text-anchor="middle" fill="#fff" font-size="11" font-weight="900">Shop Rag</text>
          </g>
        ` : ''}

        <!-- Portal back to 2026 & Exit to 1920 Alley -->
        <g class="hotspot" data-id="chrono_booth" data-name="Return to ${meta.eras.present_year} Plaza">
          <rect x="16" y="355" width="150" height="50" rx="8" fill="#3a86ff" stroke="#14111f" stroke-width="4"/>
          <text x="91" y="385" text-anchor="middle" fill="#fff" font-size="13" font-weight="900">⏱ JUMP TO ${meta.eras.present_year}</text>
        </g>
        <g class="hotspot" data-id="exit_to_past_alley" data-name="Walk to ${meta.eras.past_year} Back Alley">
          <rect x="795" y="355" width="148" height="50" rx="8" fill="#f5b82e" stroke="#14111f" stroke-width="4"/>
          <text x="869" y="385" text-anchor="middle" fill="#14111f" font-size="13" font-weight="900">${meta.eras.past_year} ALLEY ➔</text>
        </g>
      `;
    } else if (state.screen === 'past_alley') {
      svg = `
        <rect width="960" height="430" fill="#2c241b" />
        <!-- 1920 Brick Alley Wall -->
        <rect x="30" y="24" width="900" height="270" fill="#7a3e2e" stroke="#14111f" stroke-width="5"/>
        <rect x="0" y="294" width="960" height="136" fill="#594a3c" stroke="#14111f" stroke-width="4"/>

        <!-- Prohibition Speakeasy Door -->
        <g class="hotspot" data-id="speakeasy_door" data-name="${esc(biz.business_name)} Speakeasy Back Door">
          <rect x="115" y="95" width="135" height="200" rx="6" fill="#3b2618" stroke="#14111f" stroke-width="5"/>
          <rect x="150" y="135" width="65" height="28" rx="4" fill="#14111f" stroke="#f5b82e" stroke-width="3"/>
          <text x="182" y="155" text-anchor="middle" font-size="18">👀</text>
          <text x="182" y="82" text-anchor="middle" fill="#f5b82e" font-size="13" font-weight="900">SPEAKEASY DOOR</text>
        </g>

        <!-- Empty Tin Mop Pail -->
        ${!f.HAS_TOOK_PAIL ? `
          <g class="hotspot" data-id="mop_pail" data-name="${esc(itemName('item_empty_mop_pail'))}">
            <rect x="290" y="268" width="64" height="56" rx="8" fill="#adb5bd" stroke="#14111f" stroke-width="4"/>
            <text x="322" y="304" text-anchor="middle" font-size="26">🪣</text>
            <text x="322" y="344" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">Tin Mop Pail</text>
          </g>
        ` : ''}

        <!-- Muddy Plate / Founder Survey Pin -->
        <g class="hotspot" data-id="muddy_plate" data-name="${f.FLAG_PIN_CLEANED ? esc(founder.past_trigger_objects.revealed_object_name) : 'Muddy Metal Plate'}">
          <ellipse cx="645" cy="356" rx="48" ry="18" fill="${f.FLAG_PIN_CLEANED ? '#f5b82e' : '#3d2c1e'}" stroke="#14111f" stroke-width="4"/>
          <text x="645" y="361" text-anchor="middle" fill="${f.FLAG_PIN_CLEANED ? '#14111f' : '#d6ccc2'}" font-size="11" font-weight="900">${f.FLAG_PIN_CLEANED ? founder.city_founder.founding_year + ' PIN!' : 'MUDDY PLATE'}</text>
        </g>

        <!-- Sapling (Moves across alley once founder pin shown!) -->
        <g transform="translate(${f.WORLD_TREE_MOVED ? -215 : 0}, 0)">
          <line x1="690" y1="340" x2="690" y2="270" stroke="#6f4518" stroke-width="8" stroke-linecap="round"/>
          <circle cx="690" cy="255" r="28" fill="#55a630" stroke="#14111f" stroke-width="4"/>
          <text x="690" y="220" text-anchor="middle" fill="#a8f0c6" font-size="11" font-weight="900">${f.WORLD_TREE_MOVED ? 'REPLANTED SAPLING' : 'BUCKEYE SAPLING'}</text>
        </g>

        <!-- Parks Worker -->
        <g class="hotspot" data-id="parks_worker" data-name="${esc(founder.past_trigger_objects.worker_name)}">
          <rect x="745" y="242" width="48" height="96" rx="12" fill="#2b9348" stroke="#14111f" stroke-width="4"/>
          <circle cx="769" cy="216" r="23" fill="#ffd6a5" stroke="#14111f" stroke-width="4"/>
          <text x="769" y="224" text-anchor="middle" font-size="18">${f.WORLD_TREE_MOVED ? '🫡' : '🧑‍🌾'}</text>
          <text x="769" y="358" text-anchor="middle" fill="#fff" font-size="12" font-weight="900">Parks Worker</text>
        </g>

        <!-- Exit back to 1920 Hub -->
        <g class="hotspot" data-id="exit_to_past_hub" data-name="Back to ${esc(hub.venue_name)}">
          <rect x="24" y="350" width="165" height="50" rx="8" fill="#48e5c2" stroke="#14111f" stroke-width="4"/>
          <text x="106" y="380" text-anchor="middle" fill="#14111f" font-size="13" font-weight="900">⬅ BACK TO HUB</text>
        </g>
      `;
    }

    dom.sceneSvg.innerHTML = svg;

    // Bind hotspot listeners
    dom.sceneSvg.querySelectorAll('.hotspot').forEach(el => {
      el.addEventListener('mouseenter', () => updateSentence(el.dataset.name));
      el.addEventListener('mouseleave', () => updateSentence());
      el.addEventListener('click', () => handleHotspot(el.dataset.id));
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
    clearHotspotMagnifier();
    closeDialogue();
    const loaded = options.skipLoad
      ? { state: createFreshState(), restored: false }
      : loadSavedState(loadedPack);
    state = loaded.state;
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
