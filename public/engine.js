/**
 * CHRONO-CITY Adventure Engine (v1.0)
 * Data-driven retro point-and-click engine that dynamically loads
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
  const SAVE_VERSION = 2;
  const SAVE_KEY_PREFIX = 'chrono_city_save_v1::';
  const WALK_SPEED_PX_PER_SEC = 155;
  const WALK_FRAME_INTERVAL_MS = 115;
  const DEFAULT_WALK_BOX = { minX: 48, maxX: 912, minY: 325, maxY: 410 };

  let pack = null;
  let packMeta = null;
  let state = null;
  let speechQueue = [];
  let safeDials = [0, 0, 0];
  let magnifyTimer = null;
  let copyFeedbackTimer = null;
  let chronoFlashTimer = null;
  let walkRippleTimer = null;
  let walkAnim = null;
  let blinkTimer = null;
  let talkAnimTimer = null;
  let talkClearTimer = null;
  let spriteManifest = { shared: [], packs: {}, props: {}, scales: {} };
  let previewActId = null;
  let bannerDismissed = false;
  let historyFilter = 'all';
  let activeSafeMode = 'act1_diebold';
  let manifestPacks = [];
  let bgPlateLoadToken = 0;
  const BETA_LOG_MAX = 25;
  const betaEventLog = [];
  const sam = { x: 224, y: 356, dir: 1, frame: 'idle', screen: null };

  const dom = {
    corsBanner: document.getElementById('cors-banner'),
    brandTitle: document.getElementById('brand-title'),
    brandSub: document.getElementById('brand-sub'),
    toolbarControls: document.getElementById('toolbar-controls'),
    btnMenuToggle: document.getElementById('btn-menu-toggle'),
    packSelector: document.getElementById('pack-selector'),
    actSelector: document.getElementById('act-selector'),
    actBanner: document.getElementById('act-banner'),
    actBannerText: document.getElementById('act-banner-text'),
    btnActBannerAction: document.getElementById('btn-act-banner-action'),
    btnActBannerDismiss: document.getElementById('btn-act-banner-dismiss'),
    chronoDial: document.getElementById('chrono-dial'),
    locationPills: document.getElementById('location-pills'),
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
    btnSmartToggle: document.getElementById('btn-smart-toggle'),
    smartToggleBadge: document.getElementById('smart-toggle-badge'),
    verbGrid: document.getElementById('verb-grid'),
    mobileVerbStrip: document.getElementById('mobile-verb-strip'),
    inventoryGrid: document.getElementById('inventory-grid'),
    invHint: document.getElementById('inv-hint'),
    safeModal: document.getElementById('safe-modal'),
    safeModalTitle: document.getElementById('safe-modal-title'),
    safeModalDesc: document.getElementById('safe-modal-desc'),
    safeFeedback: document.getElementById('safe-feedback'),
    jsonModal: document.getElementById('json-modal'),
    jsonActStatus: document.getElementById('json-act-status'),
    jsonViewer: document.getElementById('json-viewer'),
    copyDebugFeedback: document.getElementById('copy-debug-feedback'),
    mapModal: document.getElementById('map-modal'),
    streetMapSvg: document.getElementById('street-map-svg'),
    mapTooltip: document.getElementById('map-tooltip'),
    historyModal: document.getElementById('history-modal'),
    historyProgressText: document.getElementById('history-progress-text'),
    historyProgressFill: document.getElementById('history-progress-fill'),
    historyFilters: document.getElementById('history-filters'),
    historyCardsGrid: document.getElementById('history-cards-grid'),
    historyBadge: document.getElementById('history-badge'),
    historyBadgeMobile: document.getElementById('history-badge-mobile'),
    cityLauncherModal: document.getElementById('city-launcher-modal'),
    cityLauncherGrid: document.getElementById('city-launcher-grid'),
    betaModal: document.getElementById('beta-modal'),
    betaCategory: document.getElementById('beta-category'),
    betaNote: document.getElementById('beta-note'),
    betaPreview: document.getElementById('beta-preview'),
    betaStatus: document.getElementById('beta-feedback-status'),
    resetModal: document.getElementById('reset-modal'),
    resetModalDesc: document.getElementById('reset-modal-desc'),
    victoryModal: document.getElementById('victory-modal'),
    victoryHeading: document.getElementById('victory-heading'),
    victorySummary: document.getElementById('victory-summary'),
    victoryStats: document.getElementById('victory-stats'),
    victoryHook: document.getElementById('victory-hook'),
  };

  function createFreshState(meta = packMeta) {
    const presentYear = meta?.presentYear || 2026;
    const defaultAct = meta?.acts?.[0]?.act_id || 'act_1';
    const defaultScreen = meta?.acts?.[0]?.default_screen || 'present_plaza';
    return {
      currentAct: defaultAct,
      currentEra: presentYear,
      screen: defaultScreen,
      smartMode: true,
      manualVerb: 'look',
      verb: 'smart',
      selectedItem: null,
      inventory: ['item_quarter'],
      unlockedCards: [],
      seenCards: [],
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
        VISITED_PRESENT_PLAZA: true,
        VISITED_PRESENT_ALLEY: false,
        VISITED_PAST_HUB: false,
        VISITED_PAST_ALLEY: false,
        ACT2_GOT_OIL_CAN: false,
        ACT2_GOT_SILVER_DOLLAR: false,
        ACT2_GOT_SOAPBOX: false,
        ACT2_GOT_BROOMSTICK: false,
        ACT2_PAID_AULTMAN: false,
        ACT2_GOT_LINEN_FILTER: false,
        ACT2_GOT_AMBER_STAR: false,
        ACT2_ORGAN_LIFT_FREED: false,
        ACT2_GOT_BEARING_1898: false,
        ACT2_STAR_TEMPLATE_PLACED: false,
        ACT2_CART_FIXED: false,
        ACT2_GOT_MOTOR: false,
        ACT2_KNOWS_HOOVER_CODE: false,
        ACT2_GOT_WIRING_DIAGRAM: false,
        ACT2_COMPLETED: false,
        FLAG_ACT2_COMPLETE: false,
        VISITED_ACT2_HOOVER_2026: false,
        VISITED_ACT2_ZOLLINGER_1907: false,
        VISITED_ACT2_AULTMAN_1907: false,
        VISITED_ACT2_PALACE_1926: false,
        VISITED_ACT2_MONUMENT_1907: false,
        VISITED_ACT2_MONUMENT_2026: false,
        ACT3_GOT_CARNATION: false,
        ACT3_MCKINLEY_FLOWER: false,
        ACT3_GOT_CHRONO_GEAR: false,
        ACT3_SYNCED_BELL: false,
        ACT3_GOT_SEAL_TOKEN: false,
        ACT3_CONCIERGE_AUTHORIZED: false,
        ACT3_GOT_ENSHRINEMENT_LEDGER: false,
        ACT3_GOT_COIN: false,
        ACT3_JUKEBOX_PLAYED: false,
        ACT3_GOT_BURGER_VOUCHER: false,
        ACT3_GOT_VIP_KEY: false,
        ACT3_CHARTER_LOCKED: false,
        ACT3_BID_BOOTH_OPEN: false,
        ACT3_GOT_BID_BRIEFCASE: false,
        ACT3_PLACED_SEAL: false,
        ACT3_PLACED_BRIEFCASE: false,
        ACT3_COMPLETED: false,
        VISITED_ACT3_HOF_2026: false,
        VISITED_ACT3_FRONT_PORCH_1896: false,
        VISITED_ACT3_DUEBER_1925: false,
        VISITED_ACT3_MCKINLEY_HOTEL_2026: false,
        VISITED_ACT3_GEORGES_1963: false,
        VISITED_ACT3_GEORGES_2026: false,
        VISITED_ACT3_HOF_1963: false,
        VISITED_ACT3_FUTURE_2126: false,
      }
    };
  }

  function normalizePack(rawPack) {
    const eras = rawPack.city_metadata?.eras || { present_year: 2026, past_year: 1920 };
    const presentYear = eras.present_year || 2026;
    const pastYear = eras.past_year || (Array.isArray(eras.past_years) ? eras.past_years[0] : 1920);
    const isV2 = rawPack.schema_version === 2 && Array.isArray(rawPack.screens);

    const screensById = {};
    if (isV2) {
      rawPack.screens.forEach(s => {
        screensById[s.screen_id] = s;
      });
    } else {
      const rawScreens = rawPack.screens || {};
      const v1Defs = [
        { id: 'present_plaza', era: presentYear, node: 'node_centennial_plaza' },
        { id: 'present_alley', era: presentYear, node: 'node_benders_tavern' },
        { id: 'past_hub', era: pastYear, node: 'node_auto_row_showroom' },
        { id: 'past_alley', era: pastYear, node: 'node_benders_tavern' },
      ];
      v1Defs.forEach(d => {
        const entry = rawScreens[d.id] || { title: d.id, subtitle: '' };
        screensById[d.id] = {
          screen_id: d.id,
          era: d.era,
          title: entry.title,
          subtitle: entry.subtitle || '',
          bg_asset: entry.bg_asset || null,
          map_node_id: d.node,
          exits: [],
          entities: null,
        };
      });
    }

    const acts = Array.isArray(rawPack.acts) && rawPack.acts.length
      ? rawPack.acts
      : [{
          act_id: 'act_1',
          act_number: 1,
          title: rawPack.city_metadata?.act_title || 'Act 1',
          subtitle: rawPack.city_metadata?.subtitle || '',
          default_screen: 'present_plaza',
          available_eras: [presentYear, pastYear],
          screens: Object.keys(screensById),
          completion_flag: 'TIMELINE_RESTORED',
          next_act_id: null,
          locked: false,
        }];

    const actsById = Object.fromEntries(acts.map(a => [a.act_id, a]));
    const hub = rawPack.templates?.FOUNDING_EVENT_NODE?.historical_payload;
    const biz = rawPack.templates?.LONGEST_RUNNING_BIZ_CLUE?.historical_payload;
    const mapNodes = Array.isArray(rawPack.map_nodes) && rawPack.map_nodes.length
      ? rawPack.map_nodes
      : [
          {
            node_id: 'node_centennial_plaza',
            label: hub?.modern_site_name || 'Main Plaza',
            district: rawPack.city_metadata?.city_name || 'Downtown',
            x: 495, y: 228, act_number: 1,
            era_screens: { [String(presentYear)]: 'present_plaza' },
            unlock_flag: null, glitch_flag: '!TIMELINE_RESTORED', restored_flag: 'TIMELINE_RESTORED',
            description: 'Modern plaza hub.',
          },
          {
            node_id: 'node_benders_tavern',
            label: biz?.business_name || 'Historic Alley',
            district: biz?.street_address || 'Historic District',
            x: 405, y: 326, act_number: 1,
            era_screens: { [String(presentYear)]: 'present_alley', [String(pastYear)]: 'past_alley' },
            unlock_flag: null, glitch_flag: '!FLAG_REFRESHMENTS_DELIVERED', restored_flag: 'FLAG_REFRESHMENTS_DELIVERED',
            description: 'Historic tavern alley.',
          },
          {
            node_id: 'node_auto_row_showroom',
            label: hub?.venue_name || '1920 Hub',
            district: `${pastYear} Historic Site`,
            x: 605, y: 224, act_number: 1,
            era_screens: { [String(pastYear)]: 'past_hub' },
            unlock_flag: 'CHRONO_UNLOCKED', glitch_flag: '!TIMELINE_RESTORED', restored_flag: 'TIMELINE_RESTORED',
            description: 'Past founding hub.',
          },
        ];

    const historyCards = Array.isArray(rawPack.history_cards) ? rawPack.history_cards : [];

    return {
      isV2,
      presentYear,
      pastYear,
      acts,
      actsById,
      screensById,
      mapNodes,
      historyCards,
    };
  }

  function visitedFlagForScreen(screenId) {
    return `VISITED_${String(screenId || '').toUpperCase()}`;
  }

  function evalCondition(expr, flagsObj = state?.flags) {
    if (!expr) return true;
    const f = flagsObj || {};
    if (expr.startsWith('!')) {
      return !Boolean(f[expr.slice(1)]);
    }
    return Boolean(f[expr]);
  }

  function getActiveAct() {
    if (!packMeta) return null;
    return packMeta.actsById[state?.currentAct] || packMeta.acts[0];
  }

  function getSaveKey(packId) {
    return `${SAVE_KEY_PREFIX}${packId}`;
  }

  function buildSavePayload() {
    return {
      save_version: SAVE_VERSION,
      pack_id: pack.pack_id,
      updated_at: new Date().toISOString(),
      current_act: state.currentAct,
      current_era: state.currentEra,
      screen: state.screen,
      inventory: state.inventory.slice(),
      flags: { ...state.flags },
      unlocked_cards: state.unlockedCards.slice(),
      seen_cards: state.seenCards.slice(),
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

  function loadSavedState(loadedPack, meta) {
    const fresh = createFreshState(meta);
    if (!loadedPack || !loadedPack.pack_id) {
      return { state: fresh, restored: false, migrated: false };
    }
    try {
      const raw = localStorage.getItem(getSaveKey(loadedPack.pack_id));
      if (!raw) return { state: fresh, restored: false, migrated: false };
      const saved = JSON.parse(raw);
      if (!saved || typeof saved !== 'object') return { state: fresh, restored: false, migrated: false };
      if (saved.pack_id && saved.pack_id !== loadedPack.pack_id) {
        return { state: fresh, restored: false, migrated: false };
      }

      const isV1Save = !saved.save_version || saved.save_version === 1;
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

      const validScreens = meta.screensById || {};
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

      mergedFlags[visitedFlagForScreen(mergedScreen)] = true;
      if (isV1Save && mergedFlags.SEEN_SHOWROOM_INTRO) {
        mergedFlags.VISITED_PAST_HUB = true;
      }
      if (mergedFlags.ACT2_COMPLETED || mergedFlags.FLAG_ACT2_COMPLETE) {
        mergedFlags.ACT2_COMPLETED = true;
        mergedFlags.FLAG_ACT2_COMPLETE = true;
      }

      const screenEra = validScreens[mergedScreen]?.era;
      const mergedEra = typeof screenEra === 'number'
        ? screenEra
        : (typeof saved.current_era === 'number' ? saved.current_era : fresh.currentEra);
      const ownerAct = meta.acts.find(a => Array.isArray(a.screens) && a.screens.includes(mergedScreen));
      const mergedAct = (ownerAct && !ownerAct.locked)
        ? ownerAct.act_id
        : (typeof saved.current_act === 'string' && meta.actsById[saved.current_act] && !meta.actsById[saved.current_act].locked)
          ? saved.current_act
          : fresh.currentAct;

      const validCardIds = new Set(meta.historyCards.map(c => c.card_id));
      const unlockedSet = new Set(
        Array.isArray(saved.unlocked_cards)
          ? saved.unlocked_cards.filter(id => validCardIds.has(id))
          : []
      );
      meta.historyCards.forEach(card => {
        if (evalCondition(card.unlock_flag, mergedFlags)) {
          unlockedSet.add(card.card_id);
        }
      });
      const unlockedCards = Array.from(unlockedSet);

      const seenCards = Array.isArray(saved.seen_cards)
        ? saved.seen_cards.filter(id => unlockedSet.has(id))
        : (isV1Save ? [] : unlockedCards.slice());

      return {
        state: {
          ...fresh,
          currentAct: mergedAct,
          currentEra: mergedEra,
          screen: mergedScreen,
          inventory: mergedInventory,
          flags: mergedFlags,
          unlockedCards,
          seenCards,
        },
        restored: true,
        migrated: isV1Save,
      };
    } catch (err) {
      console.warn('Invalid saved progress; starting fresh:', err);
      return { state: fresh, restored: false, migrated: false };
    }
  }

  function evaluateHistoryCards(options = {}) {
    if (!packMeta || !state) return;
    let newlyUnlocked = 0;
    packMeta.historyCards.forEach(card => {
      if (!state.unlockedCards.includes(card.card_id) && evalCondition(card.unlock_flag)) {
        state.unlockedCards.push(card.card_id);
        newlyUnlocked += 1;
      }
    });
    updateHistoryBadges();
    if (newlyUnlocked > 0 && !options.skipSave) {
      saveState();
    }
  }

  function updateHistoryBadges() {
    if (!state || !dom.historyBadge || !dom.historyBadgeMobile) return;
    const total = packMeta?.historyCards?.length || 0;
    const seenSet = new Set(state.seenCards);
    const unreadCount = total > 0
      ? state.unlockedCards.filter(id => !seenSet.has(id)).length
      : 0;
    [dom.historyBadge, dom.historyBadgeMobile].forEach(el => {
      if (!el) return;
      if (unreadCount > 0) {
        el.textContent = `+${unreadCount}`;
        el.style.display = 'inline-flex';
      } else {
        el.style.display = 'none';
      }
    });
  }

  function setFlag(flagName, value = true) {
    state.flags[flagName] = value;
    evaluateHistoryCards({ skipSave: true });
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
    syncTalkingSpeaker(sp, line.text);
  }

  function stopTalkAnimation() {
    if (talkAnimTimer) {
      clearInterval(talkAnimTimer);
      talkAnimTimer = null;
    }
    if (talkClearTimer) {
      clearTimeout(talkClearTimer);
      talkClearTimer = null;
    }
    document.querySelectorAll('.char-rig.is-talking').forEach(el => {
      el.classList.remove('is-talking');
      el.setAttribute('data-active-mouth', '0');
    });
  }

  function findSpeakerRig(speaker) {
    const sp = String(speaker || '').trim().toLowerCase();
    if (!sp || sp === 'narrator') return null;
    if (sp === 'sam') return document.querySelector('#sam-actor .char-rig');
    const rigs = Array.from(document.querySelectorAll('#layer-1-sprites .char-rig[data-speaker-keys]'));
    for (const rig of rigs) {
      const keys = (rig.dataset.speakerKeys || '').toLowerCase().split('|').filter(Boolean);
      if (keys.some(k => sp === k || sp.includes(k) || k.includes(sp))) {
        return rig;
      }
    }
    return null;
  }

  function syncTalkingSpeaker(speaker, text) {
    stopTalkAnimation();
    const rig = findSpeakerRig(speaker);
    if (!rig) return;
    rig.classList.add('is-talking');
    const frames = ['1', '2', '1', '0', '2', '1'];
    let idx = 0;
    rig.setAttribute('data-active-mouth', frames[0]);
    talkAnimTimer = setInterval(() => {
      if (!rig.isConnected) {
        stopTalkAnimation();
        return;
      }
      idx = (idx + 1) % frames.length;
      rig.setAttribute('data-active-mouth', frames[idx]);
    }, 115);
    const duration = clamp(String(text || '').length * 42, 1100, 4600);
    talkClearTimer = setTimeout(stopTalkAnimation, duration);
  }

  function scheduleNextBlinkLoop() {
    if (blinkTimer) clearTimeout(blinkTimer);
    const delay = 2500 + Math.floor(Math.random() * 3000);
    blinkTimer = setTimeout(() => {
      const rigs = Array.from(document.querySelectorAll('#layer-1-sprites .char-rig'));
      if (rigs.length > 0) {
        const chosen = rigs[Math.floor(Math.random() * rigs.length)];
        chosen.classList.add('blinking');
        setTimeout(() => {
          if (chosen.isConnected) chosen.classList.remove('blinking');
        }, 140);
      }
      scheduleNextBlinkLoop();
    }, delay);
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
      const hasAct2 = Boolean(packMeta?.actsById?.act_2 && !packMeta.actsById.act_2.locked);
      const btnAct2 = document.getElementById('btn-victory-act2');
      if (btnAct2) {
        btnAct2.style.display = hasAct2 ? 'inline-flex' : 'none';
      }
      const btnAct3 = document.getElementById('btn-victory-act3');
      if (btnAct3) btnAct3.style.display = 'none';
      const btnHist = document.getElementById('btn-victory-history');
      if (btnHist) btnHist.style.display = (!hasAct2 && packMeta?.historyCards?.length > 0) ? 'inline-flex' : 'none';
      if (dom.victoryStats) {
        if (!hasAct2 && packMeta?.historyCards?.length > 0) {
          dom.victoryStats.textContent = `Total Acts Completed: 1 / 1  •  Real History Cards Unlocked: ${state.unlockedCards.length} / ${packMeta.historyCards.length}`;
          dom.victoryStats.style.display = 'block';
        } else {
          dom.victoryStats.style.display = 'none';
        }
      }
      const btnReplay = document.getElementById('btn-play-again');
      if (btnReplay) btnReplay.textContent = 'Replay Act 1';
      dom.victoryModal.classList.add('open');
    });
  }

  function triggerAct2Victory() {
    setFlag('ACT2_COMPLETED', true);
    setFlag('FLAG_ACT2_COMPLETE', true);
    [
      'item_tin_soapbox',
      'item_electric_motor',
      'item_broomstick_handle',
      'item_linen_filter',
      'item_hoover_wiring_diagram',
    ].forEach(removeItem);
    SFX.fanfare();
    updateBadges();
    const isCanton = pack.pack_id === 'us_oh_canton';
    const act2Obj = packMeta?.actsById?.act_2;
    const cityName = pack.city_metadata?.city_name || 'City';
    const lines = pack.dialogue?.act2?.victory || [
      { speaker: 'Narrator', text: `Act 2 Complete! ${cityName}'s timeline is restored and Act 3 is unlocked!` },
    ];
    queueLines(lines, () => {
      const returnScreen = packMeta.screensById?.act2_hoover_2026 ? 'act2_hoover_2026' : (act2Obj?.default_screen || 'present_plaza');
      goToScreen(returnScreen, true);
      dom.victoryHeading.textContent = isCanton
        ? 'Act 2 Complete: The 1907 Dust Crisis Solved!'
        : `${act2Obj?.title || 'Act 2 Complete'} — Restored!`;
      dom.victorySummary.textContent = isCanton
        ? 'Spangler\'s 1907 Electric Suction Sweeper cleared the dust storm and restored the 2026 Hoover Historical Center from "Canton Manual Broom & Feather-Duster Emporium"!'
        : `Timeline anomaly resolved across ${cityName}! ${act2Obj?.subtitle || 'All Act 2 historical anchors are preserved.'}`;
      dom.victoryHook.textContent = packMeta?.actsById?.act_3?.teaser || `Act 3 is now unlocked for ${cityName}!`;
      const hasAct3 = Boolean(packMeta?.actsById?.act_3 && !packMeta.actsById.act_3.locked);
      const btnAct2 = document.getElementById('btn-victory-act2');
      if (btnAct2) btnAct2.style.display = 'none';
      const btnAct3 = document.getElementById('btn-victory-act3');
      if (btnAct3) {
        btnAct3.style.display = hasAct3 ? 'inline-flex' : 'none';
      }
      const btnHist = document.getElementById('btn-victory-history');
      if (btnHist) {
        btnHist.style.display = (!hasAct3 && packMeta?.historyCards?.length > 0) ? 'inline-flex' : 'none';
      }
      if (dom.victoryStats) {
        if (!hasAct3 && packMeta?.historyCards?.length > 0) {
          dom.victoryStats.textContent = `Total Acts Completed: 2 / 2  •  Real History Cards Unlocked: ${state.unlockedCards.length} / ${packMeta.historyCards.length}`;
          dom.victoryStats.style.display = 'block';
        } else {
          dom.victoryStats.style.display = 'none';
        }
      }
      const btnReplay = document.getElementById('btn-play-again');
      if (btnReplay) btnReplay.textContent = 'Replay Adventure';
      dom.victoryModal.classList.add('open');
    });
  }

  function triggerAct3Victory() {
    setFlag('ACT3_COMPLETED', true);
    removeItem('item_presidential_seal_token');
    removeItem('item_canton_bid_briefcase');
    SFX.fanfare();
    evaluateHistoryCards({ skipSave: true });
    updateBadges();
    const isCanton = pack.pack_id === 'us_oh_canton';
    const act3Obj = packMeta?.actsById?.act_3;
    const cityName = pack.city_metadata?.city_name || 'City';
    const lines = pack.dialogue?.act3?.victory || [
      { speaker: 'Narrator', text: `CHRONO-${cityName.toUpperCase()} COMPLETE! All 3 acts and timelines are restored!` },
    ];
    queueLines(lines, () => {
      const finaleScreen = packMeta.screensById?.act3_future_2126
        ? 'act3_future_2126'
        : (packMeta.screensById?.act3_future_finale ? 'act3_future_finale' : (act3Obj?.default_screen || 'present_plaza'));
      goToScreen(finaleScreen, true);
      const unlocked = state.unlockedCards.length;
      const total = packMeta?.historyCards?.length ?? 0;
      const actsCompleted = [
        Boolean(state.flags.TIMELINE_RESTORED),
        Boolean(state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED),
        Boolean(state.flags.ACT3_COMPLETED),
      ].filter(Boolean).length;
      dom.victoryHeading.textContent = isCanton
        ? 'Chrono-Canton Victory — All 3 Acts Restored!'
        : `Chrono-${cityName} Victory — All ${packMeta?.acts?.length || 3} Acts Restored!`;
      dom.victorySummary.textContent = isCanton
        ? 'From McKinley\'s 1896 Front Porch, Spangler\'s 1907 Sweeper, and 1920 Auto Row to 1925 Dueber-Hampden, 1963 Hall of Fame Opening Day, George\'s Lounge, and 2126 Future Canton—every era shines intact!'
        : `Every historical era across ${cityName} is synchronized and preserved from founding origins through 2126!`;
      if (dom.victoryStats) {
        dom.victoryStats.textContent = `Total Acts Completed: ${actsCompleted} / ${packMeta?.acts?.length || 3}  •  Real History Cards Unlocked: ${unlocked} / ${total}`;
        dom.victoryStats.style.display = 'block';
      }
      const remaining = Math.max(0, total - unlocked);
      dom.victoryHook.textContent = remaining > 0
        ? `${remaining} Real History Card${remaining === 1 ? '' : 's'} left to discover! Open the Real History Notebook or travel any era via the Downtown Street Map.`
        : `100% Real History Mastered (${unlocked} / ${total})! ${cityName}'s timeline is permanently preserved.`;
      const btnAct2 = document.getElementById('btn-victory-act2');
      if (btnAct2) btnAct2.style.display = 'none';
      const btnAct3 = document.getElementById('btn-victory-act3');
      if (btnAct3) btnAct3.style.display = 'none';
      const btnHist = document.getElementById('btn-victory-history');
      if (btnHist) btnHist.style.display = 'inline-flex';
      const btnReplay = document.getElementById('btn-play-again');
      if (btnReplay) btnReplay.textContent = 'Replay Full Adventure';
      dom.victoryModal.classList.add('open');
    });
  }

  function syncSmartToggleUi() {
    const isOn = Boolean(state?.smartMode);
    if (dom.btnSmartToggle) {
      dom.btnSmartToggle.classList.toggle('active', isOn);
      dom.btnSmartToggle.setAttribute('aria-pressed', String(isOn));
    }
    if (dom.smartToggleBadge) {
      dom.smartToggleBadge.textContent = isOn ? 'ON' : 'OFF';
    }
  }

  function setSmartMode(enabled, opts = {}) {
    state.smartMode = Boolean(enabled);
    if (opts.verb && opts.verb !== 'smart') {
      state.manualVerb = opts.verb;
    }
    syncSmartToggleUi();
    setVerb(state.smartMode ? 'smart' : (opts.verb || state.manualVerb || 'look'));
  }

  function setVerb(v) {
    state.verb = v;
    if (v !== 'smart') {
      state.manualVerb = v;
    }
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
    } else if (state.smartMode) {
      text = 'Smart Mode ON — click any character, prop, or inventory item.';
    } else {
      text = `${text} — select any character, prop, or inventory item.`;
    }
    dom.sentenceBar.textContent = text;
  }

  function isActUnlocked(actObj) {
    if (!actObj) return false;
    if (actObj.act_number === 1) return true;
    if (actObj.act_number === 2) return !actObj.locked && Boolean(state.flags.TIMELINE_RESTORED);
    if (actObj.act_number === 3) return !actObj.locked && Boolean(state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED);
    return !actObj.locked;
  }

  function switchToAct(actId, opts = {}) {
    const actObj = packMeta?.actsById?.[actId];
    if (!actObj) return;
    if (actObj.locked) {
      previewActId = actId;
      bannerDismissed = false;
      renderActSelector();
      updateBadges();
      return;
    }
    previewActId = null;
    bannerDismissed = false;
    state.currentAct = actId;
    renderActSelector();
    const targetScreen = actObj.default_screen || actObj.screens?.[0];
    if (targetScreen && packMeta.screensById[targetScreen]) {
      goToScreen(targetScreen, Boolean(opts.silent));
      if (actId === 'act_2' && pack.dialogue?.act2?.intro_banner && !(state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED)) {
        say('Narrator', pack.dialogue.act2.intro_banner);
      } else if (actId === 'act_3' && pack.dialogue?.act3?.intro_banner && !state.flags.ACT3_COMPLETED) {
        say('Narrator', pack.dialogue.act3.intro_banner);
      }
    } else {
      updateBadges();
    }
  }

  function updateBadges() {
    const f = state.flags;
    const isAct2 = state.currentAct === 'act_2';
    const isAct3 = state.currentAct === 'act_3';
    const bTime = document.getElementById('badge-time');
    const bSeat = document.getElementById('badge-seating');
    const bDrink = document.getElementById('badge-drinks');
    const bChart = document.getElementById('badge-charter');

    if (isAct3) {
      if (pack?.pack_id === 'us_oh_canton') {
        bTime.textContent = 'A: Porch';
        bSeat.textContent = 'B: Hotel';
        bDrink.textContent = 'C: George\'s';
        bChart.textContent = 'D: Finale';
        bTime.classList.toggle('done', f.ACT3_GOT_SEAL_TOKEN);
        bSeat.classList.toggle('done', f.ACT3_GOT_ENSHRINEMENT_LEDGER);
        bDrink.classList.toggle('done', f.ACT3_GOT_VIP_KEY);
        bChart.classList.toggle('done', f.ACT3_COMPLETED);
      } else {
        bTime.textContent = 'Coords';
        bSeat.textContent = 'Origin Seal';
        bDrink.textContent = 'Beacon';
        bChart.textContent = 'Finale';
        bTime.classList.toggle('done', Boolean(f.ACT3_DECODED_COORDS));
        bSeat.classList.toggle('done', Boolean(f.ACT3_GOT_SEAL_TOKEN));
        bDrink.classList.toggle('done', Boolean(f.ACT3_GOT_BID_BRIEFCASE));
        bChart.classList.toggle('done', Boolean(f.ACT3_COMPLETED));
      }
    } else if (isAct2) {
      if (pack?.pack_id === 'us_oh_canton') {
        bTime.textContent = 'A: Aultman';
        bSeat.textContent = 'B: Organ/Cart';
        bDrink.textContent = 'C: 19-08-08';
        bChart.textContent = 'D: Sweeper';
        bTime.classList.toggle('done', f.ACT2_GOT_LINEN_FILTER);
        bSeat.classList.toggle('done', f.ACT2_GOT_MOTOR);
        bDrink.classList.toggle('done', f.ACT2_GOT_WIRING_DIAGRAM);
        bChart.classList.toggle('done', f.ACT2_COMPLETED);
      } else {
        bTime.textContent = 'Cipher';
        bSeat.textContent = 'Blueprint';
        bDrink.textContent = 'Vault Key';
        bChart.textContent = 'Restored';
        bTime.classList.toggle('done', Boolean(f.ACT2_KNOWS_HOOVER_CODE));
        bSeat.classList.toggle('done', Boolean(f.ACT2_GOT_RELIC_A));
        bDrink.classList.toggle('done', Boolean(f.ACT2_GOT_LINEN_FILTER));
        bChart.classList.toggle('done', Boolean(f.ACT2_COMPLETED || f.FLAG_ACT2_COMPLETE));
      }
    } else {
      bTime.textContent = 'Chrono-Lock';
      bSeat.textContent = 'Seating';
      bDrink.textContent = 'Refreshments';
      bChart.textContent = 'Charter';
      bTime.classList.toggle('done', f.CHRONO_UNLOCKED);
      bSeat.classList.toggle('done', f.FLAG_SEATING_FIXED);
      bDrink.classList.toggle('done', f.FLAG_REFRESHMENTS_DELIVERED);
      bChart.classList.toggle('done', f.FLAG_CHARTER_RETRIEVED);
    }

    if (dom.brandSub && pack) {
      const actTitle = getActiveAct()?.title || pack.city_metadata.act_title;
      dom.brandSub.textContent = `${actTitle} (${pack.pack_id}.json)`;
    }
    renderChronoDial();
    renderLocationPills();
    updateActBanner();
    updateJsonActStatus();
    updateHistoryBadges();
  }

  function isEraUnlocked(era, actObj) {
    if (actObj?.locked) return false;
    if (actObj?.act_id === 'act_2' || actObj?.act_id === 'act_3') return true;
    if (era === packMeta.presentYear) return true;
    return Boolean(state.flags.CHRONO_UNLOCKED);
  }

  function findScreenForEra(targetEra) {
    const activeAct = getActiveAct();
    const actScreens = (activeAct?.screens || []).map(id => packMeta.screensById[id]).filter(Boolean);
    const currentScreenObj = packMeta.screensById[state.screen];
    if (currentScreenObj?.map_node_id) {
      const node = packMeta.mapNodes.find(n => n.node_id === currentScreenObj.map_node_id);
      const mapped = node?.era_screens?.[String(targetEra)];
      if (mapped && packMeta.screensById[mapped]) return mapped;
    }
    const wantAlley = state.screen.includes('alley');
    const matchAlley = actScreens.find(s => s.era === targetEra && s.screen_id.includes('alley') === wantAlley);
    if (matchAlley) return matchAlley.screen_id;
    const firstInEra = actScreens.find(s => s.era === targetEra);
    return firstInEra ? firstInEra.screen_id : null;
  }

  function renderChronoDial() {
    if (!dom.chronoDial || !packMeta) return;
    const displayAct = previewActId ? (packMeta.actsById[previewActId] || getActiveAct()) : getActiveAct();
    const eras = displayAct?.available_eras || [packMeta.presentYear, packMeta.pastYear];
    dom.chronoDial.innerHTML = '';
    eras.forEach(era => {
      const unlocked = isEraUnlocked(era, displayAct);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'era-btn'
        + (!displayAct?.locked && state.currentEra === era ? ' active' : '')
        + (!unlocked ? ' locked' : '');
      btn.dataset.era = String(era);
      btn.textContent = `${unlocked ? '⏱' : '🔒'} ${era}`;
      btn.onclick = () => {
        if (displayAct?.locked) {
          SFX.error();
          return say('Sam', `${displayAct.title} (${era}) is coming soon!`);
        }
        if (!unlocked) {
          SFX.error();
          return say('Sam', `The ${era} Chrono-Dial setting is locked! Find a ${packMeta.pastYear} artifact (${pack.city_metadata.anchor_item_name}) first.`);
        }
        if (state.currentEra === era) return;
        const targetScreen = findScreenForEra(era);
        if (targetScreen) goToScreen(targetScreen);
      };
      dom.chronoDial.appendChild(btn);
    });
  }

  function renderLocationPills() {
    if (!dom.locationPills || !packMeta) return;
    const f = state.flags;
    const activeAct = getActiveAct();
    const screenIds = activeAct?.screens?.length ? activeAct.screens : ['present_plaza', 'present_alley', 'past_hub', 'past_alley'];
    const shortNames = {
      present_plaza: `${packMeta.presentYear} Plaza`,
      present_alley: `${packMeta.presentYear} Alley`,
      past_hub: `${packMeta.pastYear} Hub`,
      past_alley: `${packMeta.pastYear} Alley`,
      act2_hoover_2026: '2026 Hoover',
      act2_zollinger_1907: '1907 Zollinger',
      act2_aultman_1907: '1907 Aultman',
      act2_palace_1926: '1926 Palace',
      act2_monument_1907: '1907 Steps',
      act2_monument_2026: '2026 Rotunda',
      act3_hof_2026: '2026 Busts',
      act3_front_porch_1896: '1896 Porch',
      act3_dueber_1925: '1925 Watch',
      act3_mckinley_hotel_2026: '2026 Hotel',
      act3_georges_1963: '1963 George\'s',
      act3_georges_2026: '2026 George\'s',
      act3_hof_1963: '1963 HOF',
      act3_future_2126: '2126 Future',
    };
    dom.locationPills.innerHTML = '';
    screenIds.forEach(id => {
      const scr = packMeta.screensById[id];
      if (!scr) return;
      const isLocked = activeAct?.act_id === 'act_1' && scr.era < packMeta.presentYear && !f.CHRONO_UNLOCKED;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.id = `nav-${id}`;
      btn.dataset.screen = id;
      btn.className = 'loc-btn' + (state.screen === id ? ' active' : '') + (isLocked ? ' locked' : '');
      const label = scr.short_label || shortNames[id] || scr.title;
      btn.textContent = isLocked ? `🔒 ${label}` : (scr.era < packMeta.presentYear ? `⏱ ${label}` : label);
      btn.onclick = () => goToScreen(id);
      dom.locationPills.appendChild(btn);
    });
  }

  function renderActSelector() {
    if (!dom.actSelector || !packMeta) return;
    dom.actSelector.innerHTML = '';
    packMeta.acts.forEach(act => {
      const opt = document.createElement('option');
      opt.value = act.act_id;
      const unlocked = isActUnlocked(act);
      opt.textContent = act.locked ? `🔒 ${act.title}` : (unlocked ? act.title : `🔒 ${act.title}`);
      const selectedId = previewActId || state.currentAct;
      if (act.act_id === selectedId) opt.selected = true;
      dom.actSelector.appendChild(opt);
    });
  }

  function updateActBanner() {
    if (!dom.actBanner || !packMeta) return;
    const previewAct = previewActId ? packMeta.actsById[previewActId] : null;
    if (previewAct && previewAct.locked) {
      dom.actBanner.style.display = 'flex';
      dom.actBannerText.innerHTML = `<strong>${esc(previewAct.title)}</strong> — ${esc(previewAct.teaser || previewAct.subtitle)} (Eras: ${previewAct.available_eras.join(', ')})`;
      dom.btnActBannerAction.textContent = `Return to Act ${state.currentAct === 'act_2' ? 2 : 1}`;
      dom.btnActBannerAction.onclick = () => {
        previewActId = null;
        renderActSelector();
        updateBadges();
      };
      return;
    }

    if (state.currentAct === 'act_1' && state.flags.TIMELINE_RESTORED && !bannerDismissed) {
      const act2 = packMeta.actsById.act_2;
      dom.actBanner.style.display = 'flex';
      dom.actBannerText.innerHTML = `<strong>Act 1 Complete!</strong> ${esc(act2?.teaser || pack.act2_hook)}`;
      if (act2 && !act2.locked) {
        dom.btnActBannerAction.textContent = 'Start Act 2 ▶';
        dom.btnActBannerAction.onclick = () => switchToAct('act_2');
      } else {
        dom.btnActBannerAction.textContent = 'Inspect JSON';
        dom.btnActBannerAction.onclick = () => dom.jsonModal.classList.add('open');
      }
      return;
    }

    if (state.currentAct === 'act_2' && (state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED) && !bannerDismissed) {
      const act3 = packMeta.actsById.act_3;
      dom.actBanner.style.display = 'flex';
      dom.actBannerText.innerHTML = `<strong>Act 2 Complete!</strong> ${esc(act3?.teaser || 'Act 3 unlocked!')}`;
      if (act3 && !act3.locked) {
        dom.btnActBannerAction.textContent = 'Start Act 3 ▶';
        dom.btnActBannerAction.onclick = () => switchToAct('act_3');
      } else {
        dom.btnActBannerAction.textContent = 'Inspect JSON';
        dom.btnActBannerAction.onclick = () => dom.jsonModal.classList.add('open');
      }
      return;
    }

    if (state.currentAct === 'act_3' && state.flags.ACT3_COMPLETED && !bannerDismissed) {
      const cityName = pack.city_metadata?.city_name || 'City';
      dom.actBanner.style.display = 'flex';
      dom.actBannerText.innerHTML = `<strong>Chrono-${esc(cityName)} Complete!</strong> All ${packMeta.acts.length} acts restored — ${state.unlockedCards.length} / ${packMeta.historyCards.length} Real History Cards unlocked.`;
      dom.btnActBannerAction.textContent = 'History Notebook 📖';
      dom.btnActBannerAction.onclick = openHistoryModal;
      return;
    }

    dom.actBanner.style.display = 'none';
  }

  function updateJsonActStatus() {
    if (!dom.jsonActStatus || !packMeta || !state) return;
    const act = getActiveAct();
    const totalCards = packMeta.historyCards.length;
    const unlockedCount = state.unlockedCards.length;
    const act2Done = state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED;
    const totalActs = packMeta.acts.length || 1;
    const restoredCount = [
      state.flags.TIMELINE_RESTORED,
      packMeta.actsById?.act_2 ? act2Done : false,
      packMeta.actsById?.act_3 ? state.flags.ACT3_COMPLETED : false,
    ].filter(Boolean).length;
    dom.jsonActStatus.textContent = `Schema v${packMeta.isV2 ? 2 : 1} | Active Act: ${act?.act_id || state.currentAct} (${act?.available_eras?.join('/')}) | Era: ${state.currentEra} | History: ${unlockedCount}/${totalCards} | Acts Restored: ${restoredCount}/${totalActs}`;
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
    const scr = packMeta.screensById[screenId];
    if (!scr) return;
    const ownerAct = packMeta.acts.find(a => Array.isArray(a.screens) && a.screens.includes(screenId));
    if (ownerAct && ownerAct.act_id !== state.currentAct) {
      state.currentAct = ownerAct.act_id;
      renderActSelector();
    }
    if (state.currentAct === 'act_1' && scr.era < packMeta.presentYear && !state.flags.CHRONO_UNLOCKED) {
      SFX.error();
      say('Sam', `The Chrono-Booth is locked! I need a physical ${packMeta.pastYear} artifact (${pack.city_metadata.anchor_item_name}) to jump back in time.`);
      return;
    }
    cancelWalk();
    stopTalkAnimation();
    const prevEra = state.currentEra;
    const nextEra = scr.era;
    const eraChanged = prevEra !== nextEra;
    state.screen = screenId;
    state.currentEra = nextEra;
    state.flags[visitedFlagForScreen(screenId)] = true;
    sam.screen = null;
    clearHotspotMagnifier();
    closeDialogue();
    closeAllModals();
    SFX.setEra(nextEra < packMeta.presentYear ? 'past' : 'present');
    if (eraChanged) {
      triggerChronoFlash();
    }
    if (!silent) {
      if (eraChanged) SFX.warp();
      else SFX.click();
    }
    renderScene();
    evaluateHistoryCards({ skipSave: true });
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
        setVerb(state.smartMode ? 'smart' : (state.manualVerb || 'look'));
        say('Sam', `Nice! Coated the ${itemName('item_timken_bearing')} with ${itemName('item_timken_grease')} to make a ${itemName('item_greased_bearing')}!`);
        return;
      }
      const recipe = (pack.combine_recipes || []).find(r =>
        Array.isArray(r.items) && r.items.slice().sort().join('+') === pair
      );
      if (recipe && recipe.result && pack.items?.[recipe.result]) {
        recipe.items.forEach(ri => removeItem(ri));
        addItem(recipe.result);
        state.selectedItem = null;
        setVerb(state.smartMode ? 'smart' : (state.manualVerb || 'look'));
        say('Sam', recipe.text || `Combined items into ${itemName(recipe.result)}!`);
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

  // Safe Modal Logic (Act 1 Diebold Safe & Act 2 Hoover Patent Archive Safe)
  function openSafeModal(mode = 'act1_diebold') {
    activeSafeMode = mode;
    safeDials = [0, 0, 0];
    if (mode === 'act2_hoover') {
      dom.safeModalTitle.textContent = 'Hoover Patent Archive Safe (North Canton)';
      dom.safeModalDesc.textContent = state.flags.ACT2_KNOWS_HOOVER_CODE
        ? 'Skylight Beam Code: Dial 19-08-08 (1908 Hoover suction sweeper patent & founding).'
        : 'Locked solid! Focus the 45-star skylight beam in the 2026 McKinley Monument Rotunda to reveal the 6-digit Hoover Archive Code.';
    } else {
      const safeInfo = pack.templates.FOUNDING_EVENT_NODE.historical_payload.locked_container;
      dom.safeModalTitle.textContent = `${safeInfo.name} (${safeInfo.local_connection})`;
      dom.safeModalDesc.textContent = state.flags.KNOWS_SAFE_COMBO
        ? `Estate Ledger Clue: Dial ${safeInfo.combination_code} (${safeInfo.combination_lore}).`
        : `Locked solid! Clue: "${safeInfo.combination_lore}." (Find the estate lockbox in ${pack.city_metadata.eras.present_year} to get the exact numbers!)`;
    }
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
    if (activeSafeMode === 'act2_hoover') {
      if (safeDials[0] === 19 && safeDials[1] === 8 && safeDials[2] === 8) {
        dom.safeModal.classList.remove('open');
        setFlag('ACT2_GOT_WIRING_DIAGRAM', true);
        addItem('item_hoover_wiring_diagram');
        updateBadges();
        renderScene();
        return say('Sam', `CLICK! The Hoover Patent Archive Safe swings open! Grabbed the ${itemName('item_hoover_wiring_diagram')}!`);
      }
      SFX.error();
      dom.safeFeedback.textContent = 'CLUNK! Wrong combination — handle won\'t budge.';
      return;
    }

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

    // Data-driven exits and declarative entity actions (compiled expansion acts)
    const activeScreenObj = packMeta?.screensById?.[state.screen];
    const dynExit = (activeScreenObj?.exits || []).find(ex => ex.entity_id === id);
    if (dynExit) return goToScreen(dynExit.target_screen);

    const dynEnt = (activeScreenObj?.entities || []).find(e => e.entity_id === id);
    if (dynEnt?.action) {
      return handleDeclarativeAction(dynEnt.action, item, v, f);
    }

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

    if (id === 'croquet_dome_glitch') {
      SFX.click();
      const lm = meta.threatened_modern_landmark;
      return say('Sam', `A flickering temporal anomaly over the dome: "${lm?.glitched_name || 'Pro Croquet Hall of Fame'}"! Somebody rewrote ${hub.host_npc.name}'s ${meta.eras.past_year} meeting — I have to get back to Auto Row and restore ${lm?.real_name || 'the Pro Football Hall of Fame'}!`);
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

    // --- ACT 2: THE 1907 DUST CRISIS ---
    if (id === 'act2_exit_to_monument_2026') return goToScreen('act2_monument_2026');
    if (id === 'act2_exit_to_aultman') return goToScreen('act2_aultman_1907');
    if (id === 'act2_exit_to_monument_1907') return goToScreen('act2_monument_1907');
    if (id === 'act2_exit_to_zollinger_from_mon') return goToScreen('act2_zollinger_1907');
    if (id === 'act2_exit_to_hoover_2026') return goToScreen('act2_hoover_2026');

    if (id === 'act2_museum_docent') {
      SFX.click();
      const dlg = pack.dialogue?.act2?.museum_docent || {};
      return say('Hoover Docent', f.ACT2_COMPLETED ? dlg.restored : dlg.glitched);
    }

    if (id === 'act2_hoover_display') {
      return say('Sam', f.ACT2_COMPLETED
        ? 'Restored! A gleaming 1908 Hoover Model O Electric Suction Sweeper sits proudly on its velvet pedestal.'
        : 'Temporal Glitch! The sign reads "Canton Manual Broom & Feather-Duster Emporium" — every vacuum turned into straw brooms!');
    }

    if (id === 'act2_hoover_archive_safe') {
      if (f.ACT2_GOT_WIRING_DIAGRAM) {
        return say('Sam', 'The Hoover Patent Archive Safe is already open—I retrieved the motor wiring diagram.');
      }
      SFX.click();
      return openSafeModal('act2_hoover');
    }

    if (id === 'act2_oil_can') {
      if (!f.ACT2_GOT_OIL_CAN) {
        setFlag('ACT2_GOT_OIL_CAN', true);
        addItem('item_oil_can');
        renderScene();
        return say('Sam', `Grabbed the ${itemName('item_oil_can')} by Zollinger's furnace. Great for seized machinery!`);
      }
      return;
    }

    if (id === 'act2_lost_found_bin') {
      if (!f.ACT2_GOT_SILVER_DOLLAR) {
        setFlag('ACT2_GOT_SILVER_DOLLAR', true);
        addItem('item_silver_dollar');
        renderScene();
        return say('Sam', `Found an ${itemName('item_silver_dollar')} tucked inside Zollinger's lost-and-found bin!`);
      }
      return say('Sam', 'Nothing else left in the lost-and-found bin.');
    }

    if (id === 'act2_soapbox_shelf') {
      if (!f.ACT2_GOT_SOAPBOX) {
        setFlag('ACT2_GOT_SOAPBOX', true);
        addItem('item_tin_soapbox');
        addItem('item_soapbox_tray');
        renderScene();
        return say('Sam', `Grabbed a ${itemName('item_tin_soapbox')} for the sweeper chassis plus a ${itemName('item_soapbox_tray')}!`);
      }
      return say('Sam', 'Already grabbed the tin soapbox housing and spare tray.');
    }

    if (id === 'act2_broomstick_rack') {
      if (!f.ACT2_GOT_BROOMSTICK) {
        setFlag('ACT2_GOT_BROOMSTICK', true);
        addItem('item_broomstick_handle');
        renderScene();
        return say('Sam', `Picked up a sturdy ${itemName('item_broomstick_handle')} leaning against the basement wall.`);
      }
      return;
    }

    if (id === 'act2_spangler') {
      const dlg = pack.dialogue?.act2?.spangler || {};
      SFX.click();
      if (f.ACT2_COMPLETED) return say('James Murray Spangler', dlg.on_victory);
      const hasAll = hasItem('item_tin_soapbox') && hasItem('item_electric_motor') && hasItem('item_broomstick_handle') && hasItem('item_linen_filter') && hasItem('item_hoover_wiring_diagram');
      if (hasAll) {
        return say('James Murray Spangler', 'You have every single component! Bring them to the assembly workbench right next to me!');
      }
      const anyProgress = f.ACT2_GOT_LINEN_FILTER || f.ACT2_GOT_MOTOR || f.ACT2_GOT_WIRING_DIAGRAM;
      return say('James Murray Spangler', anyProgress ? dlg.greeting_progress : dlg.greeting_default);
    }

    if (id === 'act2_workbench') {
      if (f.ACT2_COMPLETED) {
        return say('Sam', 'The prototype Electric Suction Sweeper is running like a dream!');
      }
      const reqs = [
        ['item_tin_soapbox', 'Tin Soapbox Housing'],
        ['item_electric_motor', 'Electric Fan Motor'],
        ['item_broomstick_handle', 'Broomstick Handle'],
        ['item_linen_filter', 'Sterilized Linen Pillowcase Filter'],
        ['item_hoover_wiring_diagram', 'Hoover Motor Wiring Diagram'],
      ];
      const missing = reqs.filter(([reqId]) => !hasItem(reqId)).map(([, label]) => label);
      if (missing.length === 0) {
        state.selectedItem = null;
        return triggerAct2Victory();
      }
      SFX.error();
      return say('Sam', `Still missing parts for Spangler's suction sweeper: ${missing.join(', ')}.`);
    }

    if (id === 'act2_intake_ledger') {
      if (f.ACT2_PAID_AULTMAN) {
        return say('Sam', 'The $1-a-day Aultman intake ledger is already paid and stamped.');
      }
      if (item === 'item_silver_dollar' || (v === 'smart' && hasItem('item_silver_dollar'))) {
        removeItem('item_silver_dollar');
        setFlag('ACT2_PAID_AULTMAN', true);
        state.selectedItem = null;
        SFX.pickup();
        renderScene();
        return say('Sam', 'Paid the $1-a-day intake fee with the 1890s Silver Dollar! Now talk to the Aultman student nurse for a sterilized linen filter.');
      }
      return say('Sam', 'Aultman Hospital 1907 intake ledger: "$1-a-day ward fee." Needs an 1890s Silver Dollar (or trade a tin soapbox tray to the nurse).');
    }

    if (id === 'act2_student_nurse') {
      if (f.ACT2_GOT_LINEN_FILTER) {
        return say('Student Nurse', 'That sterilized cotton-linen pillowcase from Emily B. Lewis\'s supply room will filter dust like magic!');
      }
      if (f.ACT2_PAID_AULTMAN) {
        setFlag('ACT2_GOT_LINEN_FILTER', true);
        addItem('item_linen_filter');
        updateBadges();
        return say('Student Nurse', 'Saw your $1-a-day stamp on the ledger! Here is one crisp Sterilized Linen Pillowcase Filter from Emily B. Lewis\'s Aultman School of Nursing.');
      }
      if (item === 'item_silver_dollar' || (v === 'smart' && hasItem('item_silver_dollar'))) {
        removeItem('item_silver_dollar');
        setFlag('ACT2_PAID_AULTMAN', true);
        setFlag('ACT2_GOT_LINEN_FILTER', true);
        state.selectedItem = null;
        addItem('item_linen_filter');
        updateBadges();
        return say('Student Nurse', 'Thank you for the $1-a-day silver dollar! Here is a Sterilized Linen Pillowcase Filter for Mr. Spangler!');
      }
      if (item === 'item_soapbox_tray' || (v === 'smart' && hasItem('item_soapbox_tray'))) {
        removeItem('item_soapbox_tray');
        setFlag('ACT2_GOT_LINEN_FILTER', true);
        state.selectedItem = null;
        addItem('item_linen_filter');
        updateBadges();
        return say('Student Nurse', 'Ooh, a brand-new enameled tin soapbox tray from Zollinger\'s! Trade accepted—here is a Sterilized Linen Pillowcase Filter!');
      }
      SFX.click();
      return say('Student Nurse', 'Welcome to Aultman Hospital (est. 1892)! Stamp the $1-a-day intake ledger with a Silver Dollar—or trade me a Spare Tin Soapbox Tray—for a sterilized linen pillowcase filter.');
    }

    if (id === 'act2_linen_cabinet') {
      return say('Sam', 'Glass-front Aultman supply cabinet stacked with sterilized hospital linens and apothecary bottles.');
    }

    if (id === 'act2_stagehand') {
      SFX.click();
      return say('Palace Stagehand', f.ACT2_ORGAN_LIFT_FREED
        ? 'Listen to that Kilgen Wonder Organ hum! Opening night 1926 is saved!'
        : 'Welcome to the 1926 Canton Palace Theatre! Our Kilgen Wonder Organ lift is jammed tight in the orchestra pit—needs machine oil on the bearing housing!');
    }

    if (id === 'act2_star_gel') {
      if (!f.ACT2_GOT_AMBER_STAR) {
        setFlag('ACT2_GOT_AMBER_STAR', true);
        addItem('item_amber_star');
        renderScene();
        return say('Sam', `Grabbed the ${itemName('item_amber_star')} from the stage lighting tray!`);
      }
      return;
    }

    if (id === 'act2_organ_lift') {
      if (f.ACT2_ORGAN_LIFT_FREED) {
        return say('Sam', 'The Kilgen Wonder Organ hydraulic lift rises smoothly under the starry Palace ceiling.');
      }
      if (item === 'item_oil_can' || (v === 'smart' && hasItem('item_oil_can'))) {
        removeItem('item_oil_can');
        setFlag('ACT2_ORGAN_LIFT_FREED', true);
        setFlag('ACT2_GOT_BEARING_1898', true);
        state.selectedItem = null;
        addItem('item_bearing_1898');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Sam', `Oiled the seized lift gears! The Kilgen Wonder Organ rises with a warm chord and drops a spare ${itemName('item_bearing_1898')}!`);
      }
      SFX.error();
      return say('Sam', 'The Kilgen Wonder Organ hydraulic lift is stuck in the pit—needs a Machine Oil Can to free the drive bearing.');
    }

    if (id === 'act2_drafting_table') {
      if (f.ACT2_STAR_TEMPLATE_PLACED) {
        return say('Sam', 'The amber glass star template is seated in Magonigle\'s 1907 skylight blueprints. Check the 2026 Monument Rotunda!');
      }
      if (item === 'item_amber_star' || (v === 'smart' && hasItem('item_amber_star'))) {
        removeItem('item_amber_star');
        setFlag('ACT2_STAR_TEMPLATE_PLACED', true);
        state.selectedItem = null;
        SFX.pickup();
        renderScene();
        return say('Sam', 'Slipped the Amber Glass Star Template into Harold Van Buren Magonigle\'s 1907 skylight blueprints! Jump to the 2026 Monument Rotunda to see the aligned beam!');
      }
      return say('Sam', 'Architect Harold Van Buren Magonigle\'s 1907 skylight blueprints—there is a star-shaped optical calibration slot missing an Amber Glass Star Template.');
    }

    if (id === 'act2_mason') {
      SFX.click();
      return say('Master Mason', f.ACT2_CART_FIXED
        ? 'That 1898 Timken bearing rolled that electric fan motor straight up all 108 granite steps!'
        : 'We\'re prepping McKinley National Memorial for the Sept 30, 1907 dedication! That wooden handcart at the foot of the 108 steps snapped its axle bearing.');
    }

    if (id === 'act2_jammed_handcart') {
      if (f.ACT2_CART_FIXED) {
        return say('Sam', 'The wooden handcart rolled smoothly up the 108 steps—motor already delivered!');
      }
      if (item === 'item_bearing_1898' || (v === 'smart' && hasItem('item_bearing_1898'))) {
        removeItem('item_bearing_1898');
        setFlag('ACT2_CART_FIXED', true);
        setFlag('ACT2_GOT_MOTOR', true);
        state.selectedItem = null;
        addItem('item_electric_motor');
        updateBadges();
        renderScene();
        return say('Sam', `Fitted the ${itemName('item_bearing_1898')} onto the jammed handcart, hauled the crate up the 108 steps, and collected the ${itemName('item_electric_motor')}!`);
      }
      SFX.error();
      return say('Sam', 'A heavy boxed Electric Fan Motor sits on a jammed wooden handcart at the foot of the 108 steps. Needs a sturdy Timken roller bearing.');
    }

    if (id === 'act2_rotunda_ranger') {
      SFX.click();
      return say('Park Ranger', f.ACT2_KNOWS_HOOVER_CODE
        ? 'Whoa! That golden star beam from the 1976 45-star skylight is projecting "19-08-08" onto the marble floor!'
        : 'Look up at the 1976 Bicentennial 45-star stained-glass skylight! Legend says Magonigle hid a prism alignment slot in his 1907 blueprints.');
    }

    if (id === 'act2_sarcophagus') {
      return say('Sam', 'Twin green Milford granite sarcophagi of President William McKinley and First Lady Ida Saxton McKinley beneath the 75-foot rotunda dome.');
    }

    if (id === 'act2_skylight_beam') {
      if (!f.ACT2_STAR_TEMPLATE_PLACED) {
        SFX.error();
        return say('Sam', 'Sunlight filters softly through the 45-star stained-glass skylight, but one star prism is misaligned in the 1907 blueprints back at Monument Hill.');
      }
      setFlag('ACT2_KNOWS_HOOVER_CODE', true);
      SFX.pickup();
      renderScene();
      return say('Narrator', 'GOLDEN BEAM FOCUSED! The 45-star skylight projects a crisp number onto the rotunda floor: HOOVER ARCHIVE CODE 19-08-08!');
    }

    if (id.startsWith('act3_')) {
      return handleAct3Hotspot(id, item, v, f);
    }
  }

  function handleDeclarativeAction(act, item, v, f) {
    const type = act.type;
    if (type === 'chrono_cycle') {
      const activeAct = getActiveAct();
      const eras = activeAct?.available_eras || [];
      if (!eras.length) return;
      const curIdx = eras.indexOf(state.currentEra);
      const nextEra = eras[(curIdx + 1) % eras.length];
      const tgt = findScreenForEra(nextEra);
      if (tgt) return goToScreen(tgt);
      return;
    }
    if (type === 'dialogue') {
      SFX.click();
      const isRestored = Boolean(act.restored_flag && evalCondition(act.restored_flag));
      return say(act.speaker || 'Narrator', isRestored ? (act.restored_text || act.text) : act.text);
    }
    if (type === 'set_flag') {
      if (f[act.flag]) {
        SFX.click();
        return say(act.speaker || 'Sam', act.already_text || act.text);
      }
      setFlag(act.flag, true);
      SFX.pickup();
      updateBadges();
      renderScene();
      return say(act.speaker || 'Sam', act.text);
    }
    if (type === 'pickup') {
      if (!f[act.flag]) {
        setFlag(act.flag, true);
        addItem(act.item_id);
        updateBadges();
        renderScene();
        return say(act.speaker || 'Sam', act.text);
      }
      return;
    }
    if (type === 'exchange') {
      if (act.sets_flag && f[act.sets_flag]) {
        SFX.click();
        return say('Sam', act.done_text || 'Already completed.');
      }
      if (act.requires_flag && !evalCondition(act.requires_flag)) {
        SFX.error();
        return say('Sam', act.missing_flag_text || 'Missing prerequisite clue.');
      }
      if (act.requires_item && !(item === act.requires_item || (v === 'smart' && hasItem(act.requires_item)))) {
        SFX.error();
        return say('Sam', act.missing_item_text || `Needs ${itemName(act.requires_item)}.`);
      }
      if (act.consumes_item) removeItem(act.consumes_item);
      if (act.gives_item) addItem(act.gives_item);
      if (act.sets_flag) setFlag(act.sets_flag, true);
      state.selectedItem = null;
      SFX.fanfare();
      updateBadges();
      renderScene();
      return say('Sam', act.success_text || 'Success!');
    }
    if (type === 'complete_act') {
      const alreadyDone = act.act_number === 3
        ? Boolean(f.ACT3_COMPLETED)
        : Boolean(f.ACT2_COMPLETED || f.FLAG_ACT2_COMPLETE);
      if (alreadyDone) {
        if (act.act_number === 3) return triggerAct3Victory();
        SFX.click();
        return say('Sam', act.done_text || act.success_text || 'Timeline already restored for this act!');
      }
      const reqs = act.requires_items || [];
      const hasAll = reqs.every(id => hasItem(id));
      if (!hasAll) {
        SFX.error();
        return say('Sam', act.missing_text || 'Still missing required artifacts.');
      }
      (act.consumes_items || []).forEach(id => removeItem(id));
      (act.sets_flags || []).forEach(fl => setFlag(fl, true));
      state.selectedItem = null;
      if (act.act_number === 3) return triggerAct3Victory();
      return triggerAct2Victory();
    }
  }

  function handleAct3Hotspot(id, item, v, f) {
    // Exits
    const exitMap = {
      act3_exit_to_hotel_from_hof: 'act3_mckinley_hotel_2026',
      act3_exit_to_georges_2026_from_hof: 'act3_georges_2026',
      act3_exit_to_dueber: 'act3_dueber_1925',
      act3_exit_to_porch: 'act3_front_porch_1896',
      act3_exit_to_hof_2026: 'act3_hof_2026',
      act3_exit_to_georges_2026: 'act3_georges_2026',
      act3_exit_to_hof_1963: 'act3_hof_1963',
      act3_exit_to_mckinley_hotel: 'act3_mckinley_hotel_2026',
      act3_exit_to_hof_2026_from_georges: 'act3_hof_2026',
      act3_exit_to_georges_1963: 'act3_georges_1963',
      act3_exit_back_2026_hof: 'act3_hof_2026',
    };
    if (exitMap[id]) return goToScreen(exitMap[id]);

    // Branch A — 1896 Front Porch & 1925 Dueber-Hampden Watch Works
    if (id === 'act3_carnation_garden') {
      if (!f.ACT3_GOT_CARNATION) {
        setFlag('ACT3_GOT_CARNATION', true);
        addItem('item_scarlet_carnation');
        renderScene();
        return say('Sam', `Picked a vibrant ${itemName('item_scarlet_carnation')} from McKinley's 1896 Market Ave porch garden!`);
      }
      return say('Sam', 'McKinley\'s famous scarlet carnation garden—Ohio\'s future state flower blooms crimson along the picket fence.');
    }

    if (id === 'act3_mckinley_1896') {
      const dlg = pack.dialogue?.act3?.mckinley_1896 || {};
      if (f.ACT3_MCKINLEY_FLOWER) {
        SFX.click();
        return say('William McKinley', f.ACT3_GOT_SEAL_TOKEN
          ? 'The B&O Railroad delegation bell is right on time! Take that Presidential Seal Token forward to Market Ave S!'
          : (dlg.after_flower || 'Sync the B&O Railroad delegation bell with a Dueber-Hampden chronometer gear!'));
      }
      if (item === 'item_scarlet_carnation' || (v === 'smart' && hasItem('item_scarlet_carnation'))) {
        removeItem('item_scarlet_carnation');
        setFlag('ACT3_MCKINLEY_FLOWER', true);
        state.selectedItem = null;
        SFX.pickup();
        updateBadges();
        renderScene();
        return say('William McKinley', dlg.on_flower || 'Thank you! Now help sync the B&O delegation bell using a 1925 Dueber-Hampden Railway Chronometer Gear!');
      }
      SFX.click();
      return say('William McKinley', dlg.before_flower || 'I misplaced my lucky scarlet carnation right before the next train delegation arrives!');
    }

    if (id === 'act3_watchmaker') {
      SFX.click();
      return say('Master Watchmaker', f.ACT3_GOT_CHRONO_GEAR
        ? 'That calibrated 23-jewel Dueber-Hampden Railway Chronometer Gear keeps time tighter than any watch in Washington—five years before the 1930 overseas sale!'
        : 'Welcome to 1925 Dueber-Hampden Watch Works on West Tuscarawas! Founded in Canton in 1888—five years before our machinery sells overseas in 1930. Step up to the bench to calibrate a Railway Chronometer Gear!');
    }

    if (id === 'act3_export_crate') {
      SFX.click();
      return say('Sam', 'Shipping manifest stamped "Dueber-Hampden Watch Works — Est. Canton 1888." In 1930, this entire precision watch factory will be sold overseas!');
    }

    if (id === 'act3_watchmaker_bench') {
      if (f.ACT3_GOT_CHRONO_GEAR) {
        return say('Sam', 'Already calibrated a Dueber-Hampden Railway Chronometer Gear on this precision watchmaker bench.');
      }
      setFlag('ACT3_GOT_CHRONO_GEAR', true);
      addItem('item_chrono_gear');
      SFX.pickup();
      updateBadges();
      renderScene();
      return say('Sam', `Calibrated a gleaming ${itemName('item_chrono_gear')} at 1925 Dueber-Hampden Watch Works! Time to sync the 1896 B&O delegation bell!`);
    }

    if (id === 'act3_bo_bell') {
      if (f.ACT3_GOT_SEAL_TOKEN) {
        return say('Sam', 'The 1896 B&O Railroad delegation bell chimes smoothly on Canton Dueber-Hampden time!');
      }
      if (!f.ACT3_MCKINLEY_FLOWER) {
        SFX.error();
        return say('Sam', 'William McKinley still needs his lucky Scarlet Carnation pinned to his lapel before ringing in the 1896 B&O delegation!');
      }
      if (item === 'item_chrono_gear' || (v === 'smart' && hasItem('item_chrono_gear'))) {
        removeItem('item_chrono_gear');
        setFlag('ACT3_SYNCED_BELL', true);
        setFlag('ACT3_GOT_SEAL_TOKEN', true);
        state.selectedItem = null;
        addItem('item_presidential_seal_token');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Narrator', `DONG! Synced the 1896 B&O Railroad delegation bell! Governor McKinley rewards Sam with the ${itemName('item_presidential_seal_token')}!`);
      }
      SFX.error();
      return say('Sam', 'The 1896 B&O Railroad delegation bell gear is warped—needs a precision Railway Chronometer Gear from 1925 Dueber-Hampden Watch Works.');
    }

    // Branch B — McKinley Grand Hotel (320 Market Ave S)
    if (id === 'act3_concierge_desk') {
      if (f.ACT3_GOT_ENSHRINEMENT_LEDGER) {
        return say('Hotel Concierge', 'Enjoy inspecting that 1963 Charter Enshrinement Guest Ledger! Our Market Ave S lobby loves welcoming Hall of Fame legends right down the street from Bender\'s.');
      }
      if (item === 'item_presidential_seal_token' || (v === 'smart' && (hasItem('item_presidential_seal_token') || f.ACT3_PLACED_SEAL))) {
        setFlag('ACT3_CONCIERGE_AUTHORIZED', true);
        state.selectedItem = null;
        SFX.pickup();
        renderScene();
        const viaPedestal = !hasItem('item_presidential_seal_token') && f.ACT3_PLACED_SEAL;
        return say('Hotel Concierge', viaPedestal
          ? 'Our temporal registry just verified your 1896 Presidential Seal Token already socketed on the 2126 Chrono-Pedestal! I have popped open the Concierge Brass Vault so you can claim the 1963 Charter Enshrinement Guest Ledger!'
          : 'Whoa—an authentic 1896 Presidential Seal Token! Just like our early-1900s McKinley Hotel bellhop ledger specifies, I have popped open the Concierge Brass Vault so you can claim the 1963 Charter Enshrinement Guest Ledger!');
      }
      SFX.click();
      return say('Hotel Concierge', 'Welcome to 320 Market Ave S! We blend our 1986 McKinley Grand presidential lobby with today\'s football-themed DoubleTree—carrying forward Canton\'s early-1900s McKinley Hotel keycard tradition just a block from Bender\'s. Present a Presidential Seal Token to open our vault!');
    }

    if (id === 'act3_concierge_safe') {
      if (f.ACT3_GOT_ENSHRINEMENT_LEDGER) {
        return say('Sam', 'The McKinley Grand Concierge Brass Vault is unlocked—I already retrieved the 1963 Charter Enshrinement Guest Ledger.');
      }
      if (f.ACT3_CONCIERGE_AUTHORIZED || f.ACT3_PLACED_SEAL || item === 'item_presidential_seal_token' || (v === 'smart' && hasItem('item_presidential_seal_token'))) {
        setFlag('ACT3_CONCIERGE_AUTHORIZED', true);
        setFlag('ACT3_GOT_ENSHRINEMENT_LEDGER', true);
        state.selectedItem = null;
        addItem('item_charter_ledger');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Sam', `Verified VIP seal clearance! Unlocked the vault and retrieved the ${itemName('item_charter_ledger')}!`);
      }
      SFX.error();
      return say('Sam', 'The Concierge Brass Vault is locked—present McKinley\'s Presidential Seal Token at the concierge desk (or directly on the vault) first.');
    }

    if (id === 'act3_hotel_exhibit') {
      SFX.click();
      return say('Sam', 'Hospitality display: From early-1900s McKinley Hotel brass bellhop keycards to the 1986 McKinley Grand Hotel and modern football-themed DoubleTree—320 Market Ave S anchors downtown a block from Bender\'s Tavern.');
    }

    // Branch C — 1963 & 2026 George's Lounge
    if (id === 'act3_george_lungociu') {
      const dlg = pack.dialogue?.act3?.george_1963 || {};
      SFX.click();
      return say('George Lungociu', f.ACT3_JUKEBOX_PLAYED
        ? (dlg.after_jukebox || 'Redeem that 1963 Vintage Diner Stub in 2026 George\'s Lounge!')
        : (dlg.greeting || 'Welcome to George\'s Lounge, founded 1959! Grab a coin from the bar bowl for my classic jukebox!'));
    }

    if (id === 'act3_vintage_coin_bowl') {
      if (!f.ACT3_GOT_COIN) {
        setFlag('ACT3_GOT_COIN', true);
        addItem('item_vintage_coin');
        renderScene();
        return say('Sam', `Picked up a gleaming ${itemName('item_vintage_coin')} beside Annie's roast beef counter!`);
      }
      return;
    }

    if (id === 'act3_classic_jukebox') {
      if (f.ACT3_JUKEBOX_PLAYED) {
        return say('Sam', 'George Lungociu\'s classic jukebox is still humming the September 7, 1963 victory anthem!');
      }
      const hasCoin = item === 'item_vintage_coin' || item === 'item_quarter'
        || (v === 'smart' && (hasItem('item_vintage_coin') || hasItem('item_quarter')));
      if (hasCoin) {
        if (item === 'item_vintage_coin' || (v === 'smart' && hasItem('item_vintage_coin'))) {
          removeItem('item_vintage_coin');
          setFlag('ACT3_GOT_COIN', true);
        }
        setFlag('ACT3_JUKEBOX_PLAYED', true);
        state.selectedItem = null;
        addItem('item_diner_stub');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Narrator', `♪ CLICK-WHIRR-SPIN! ♪ The classic jukebox blasts the Sept 7, 1963 charter-class victory record and prints a ${itemName('item_diner_stub')}!`);
      }
      SFX.error();
      return say('Sam', 'George Lungociu\'s classic 1963 jukebox needs a vintage coin from the bar counter.');
    }

    if (id === 'act3_arts_bartender' || id === 'act3_burger_board') {
      if (f.ACT3_GOT_BURGER_VOUCHER) {
        return say('Arts District Chef', '229 Cleveland Ave NW — "Where Burgers Are Art!" Bring that Burger-of-the-Month Voucher back to 1963 George\'s Lounge for the VIP celebration table!');
      }
      if (item === 'item_diner_stub' || (v === 'smart' && hasItem('item_diner_stub'))) {
        removeItem('item_diner_stub');
        setFlag('ACT3_GOT_BURGER_VOUCHER', true);
        state.selectedItem = null;
        addItem('item_burger_voucher');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Arts District Chef', `Whoa—an original Sept 7, 1963 George Lungociu Diner Stub! Here is our golden ${itemName('item_burger_voucher')} from 229 Cleveland Ave NW!`);
      }
      SFX.click();
      return say('Arts District Chef', 'Welcome to 2026 George\'s Lounge in the Canton Arts District—where burgers are art! Show me a 1963 Vintage Diner Stub from George\'s opening-night celebration to claim an Arts District Burger-of-the-Month Voucher!');
    }

    if (id === 'act3_celebration_table') {
      if (f.ACT3_GOT_VIP_KEY) {
        return say('Sam', 'Everyone at William E. Umstattd\'s 1963 celebration table is raving about that future Arts District Burger-of-the-Month!');
      }
      if (item === 'item_burger_voucher' || (v === 'smart' && hasItem('item_burger_voucher'))) {
        removeItem('item_burger_voucher');
        setFlag('ACT3_GOT_VIP_KEY', true);
        state.selectedItem = null;
        addItem('item_vip_brass_key');
        SFX.fanfare();
        updateBadges();
        renderScene();
        return say('Sam', `Traded the Arts District Burger-of-the-Month Voucher at the 1963 celebration table and claimed William E. Umstattd's ${itemName('item_vip_brass_key')}!`);
      }
      SFX.click();
      return say('Sam', 'Empty burger plates sit around Timken Co. chairman William E. Umstattd\'s VIP table, beside a gleaming VIP Booth Brass Key. They would happily trade it for a future Arts District Burger-of-the-Month Voucher!');
    }

    // Branch D — 1963 HOF Opening Day, 2026 Bust Gallery & 2126 Finale
    if (id === 'act3_curator_1963') {
      SFX.click();
      return say('1963 Historian', f.ACT3_GOT_BID_BRIEFCASE
        ? 'All 17 charter Hall of Famers are locked in and Canton\'s 1961 Bid Briefcase is secure! Jump to 2026 Bust Gallery and 2126 Future Canton!'
        : 'Welcome to September 7, 1963 Opening Day! Lock in the 17-member charter class at the podium with the Guest Ledger, and unlock Umstattd\'s Bid Booth with the VIP Brass Key!');
    }

    if (id === 'act3_charter_podium') {
      if (f.ACT3_CHARTER_LOCKED) {
        if (f.ACT3_BID_BOOTH_OPEN && !f.ACT3_GOT_BID_BRIEFCASE) {
          setFlag('ACT3_GOT_BID_BRIEFCASE', true);
          addItem('item_canton_bid_briefcase');
          SFX.fanfare();
          updateBadges();
          renderScene();
          return say('Narrator', `Both charter and booth seals aligned! Collected the ${itemName('item_canton_bid_briefcase')}! The 2026 Bust Gallery static clears completely!`);
        }
        return say('Sam', 'The September 7, 1963 inaugural 17-member Charter Class roster (Thorpe, Halas, Baugh, Grange, Nagurski...) is permanently locked in!');
      }
      if (item === 'item_charter_ledger' || (v === 'smart' && hasItem('item_charter_ledger'))) {
        removeItem('item_charter_ledger');
        setFlag('ACT3_CHARTER_LOCKED', true);
        state.selectedItem = null;
        if (f.ACT3_BID_BOOTH_OPEN) {
          setFlag('ACT3_GOT_BID_BRIEFCASE', true);
          addItem('item_canton_bid_briefcase');
          SFX.fanfare();
          updateBadges();
          renderScene();
          return say('Narrator', `CHARTER LOCKED & BOOTH OPEN! Retrieved the ${itemName('item_canton_bid_briefcase')}! Static clears in 2026!`);
        }
        SFX.pickup();
        updateBadges();
        renderScene();
        return say('Sam', 'Placed the 1963 Charter Enshrinement Guest Ledger onto the Opening Day podium! Now open William E. Umstattd\'s 1961 Bid Booth with the VIP Booth Brass Key!');
      }
      SFX.error();
      return say('Sam', 'The Sept 7, 1963 Charter Class Podium is missing its 1963 Charter Enshrinement Guest Ledger from McKinley Grand Hotel.');
    }

    if (id === 'act3_timken_bid_booth') {
      if (f.ACT3_GOT_BID_BRIEFCASE) {
        return say('Sam', 'Timken Co. chairman William E. Umstattd\'s 1961 Bid Booth is open—I already secured the 1961 Canton Bid Briefcase.');
      }
      if (f.ACT3_BID_BOOTH_OPEN) {
        if (f.ACT3_CHARTER_LOCKED) {
          setFlag('ACT3_GOT_BID_BRIEFCASE', true);
          addItem('item_canton_bid_briefcase');
          SFX.fanfare();
          updateBadges();
          renderScene();
          return say('Narrator', `Recovered Canton\'s ${itemName('item_canton_bid_briefcase')}! The 2026 Bust Gallery snaps crystal clear!`);
        }
        return say('Sam', 'The Bid Booth brass latch is unlocked! Lock the 1963 Charter Enshrinement Guest Ledger onto the Opening Day podium right beside it to release the 1961 Bid Briefcase!');
      }
      if (item === 'item_vip_brass_key' || (v === 'smart' && hasItem('item_vip_brass_key'))) {
        removeItem('item_vip_brass_key');
        setFlag('ACT3_BID_BOOTH_OPEN', true);
        state.selectedItem = null;
        if (f.ACT3_CHARTER_LOCKED) {
          setFlag('ACT3_GOT_BID_BRIEFCASE', true);
          addItem('item_canton_bid_briefcase');
          SFX.fanfare();
          updateBadges();
          renderScene();
          return say('Narrator', `UNLOCKED! With the 17-member charter locked in, Timken Co.\'s booth reveals the ${itemName('item_canton_bid_briefcase')}! The 2026 Bust Gallery clears of all static!`);
        }
        SFX.pickup();
        renderScene();
        return say('Sam', 'Unlocked Umstattd\'s Bid Booth with the VIP Booth Brass Key! Lock in the 1963 Charter Class Ledger on the podium to release the 1961 Canton Bid Briefcase!');
      }
      SFX.error();
      return say('Sam', 'William E. Umstattd & Timken Co.\'s 1961 NFL Bid Booth is locked tight—needs the VIP Booth Brass Key from 1963 George\'s Lounge.');
    }

    if (id === 'act3_hof_archivist') {
      SFX.click();
      return say('HOF Archivist', f.ACT3_GOT_BID_BRIEFCASE
        ? 'Incredible! Every charter bronze bust gleams beneath the fluted dome—crystal clear! Take McKinley\'s Presidential Seal Token and the 1961 Bid Briefcase forward to 2126 Future Canton!'
        : 'Temporal static is scrambling the 17 inaugural charter busts inside our fluted dome! Head back to 1896 Front Porch, 1925 Dueber-Hampden, McKinley Grand Hotel, George\'s Lounge (1963 & 2026), and September 7, 1963 Opening Day!');
    }

    if (id === 'act3_bronze_bust_row') {
      SFX.click();
      return say('Sam', f.ACT3_GOT_BID_BRIEFCASE
        ? 'Bronze busts of the 17-member 1963 Charter Class—Jim Thorpe, George Halas, Red Grange, Sammy Baugh, Bronko Nagurski—shine bright in Canton!'
        : 'Flickering static distorts the bronze pedestals inside the fluted football dome! Restore the 1963 Charter Class & 1961 Bid Briefcase first.');
    }

    if (id === 'act3_future_docent') {
      SFX.click();
      return say('2126 Skybridge Guide', f.ACT3_COMPLETED
        ? 'Triple Crown synchronized! Canton shines across every century from 1805 and 1896 through 2126!'
        : 'Welcome to 2126 Future Canton! Place your restored artifacts (Presidential Seal Token & 1961 Canton Bid Briefcase) onto the Tricentennial Chrono-Pedestal!');
    }

    if (id === 'act3_chrono_pedestal') {
      if (f.ACT3_COMPLETED) {
        return triggerAct3Victory();
      }
      const placedSealNow = item === 'item_presidential_seal_token' || (v === 'smart' && hasItem('item_presidential_seal_token'));
      const placedBriefcaseNow = item === 'item_canton_bid_briefcase' || (v === 'smart' && hasItem('item_canton_bid_briefcase'));

      if (placedSealNow) {
        removeItem('item_presidential_seal_token');
        setFlag('ACT3_PLACED_SEAL', true);
      }
      if (placedBriefcaseNow) {
        removeItem('item_canton_bid_briefcase');
        setFlag('ACT3_PLACED_BRIEFCASE', true);
      }
      state.selectedItem = null;

      if (state.flags.ACT3_PLACED_SEAL && state.flags.ACT3_PLACED_BRIEFCASE) {
        return triggerAct3Victory();
      }
      if (placedSealNow || placedBriefcaseNow) {
        SFX.pickup();
        renderScene();
        const stillNeed = state.flags.ACT3_PLACED_SEAL ? itemName('item_canton_bid_briefcase') : itemName('item_presidential_seal_token');
        return say('Sam', `Artifact socketed onto the Chrono-Pedestal! Still need the ${stillNeed} to seal Canton\'s Triple Crown!`);
      }
      SFX.error();
      return say('Sam', 'The 2126 Tricentennial Chrono-Pedestal awaits both restored anchor artifacts: McKinley\'s Presidential Seal Token (1896/1925) and Canton\'s 1961 Bid Briefcase (1963).');
    }
  }

  // 3-Layer Adventure Stage Architecture (960x430)
  const INK = '#1A1625';

  function clamp(val, min, max) {
    return Math.min(max, Math.max(min, val));
  }

  function getScreenLayout(screenId) {
    const f = state.flags;
    const scr = packMeta?.screensById?.[screenId];
    if (scr && Array.isArray(scr.entities)) {
      const entities = [];
      scr.entities.forEach(rawEnt => {
        if (rawEnt.visible_if && !evalCondition(rawEnt.visible_if)) return;
        let resolved = { ...rawEnt };
        if (rawEnt.state_overrides) {
          Object.entries(rawEnt.state_overrides).forEach(([flagName, patch]) => {
            if (f[flagName]) {
              resolved = { ...resolved, ...patch };
            }
          });
        }
        entities.push({
          id: resolved.entity_id,
          name: resolved.name,
          sprite: resolved.sprite,
          sprite_kind: resolved.sprite_kind,
          icon: resolved.icon,
          label: resolved.label,
          badge_label: resolved.badge_label,
          x: resolved.x,
          y: resolved.y,
          w: resolved.w,
          h: resolved.h,
          standX: resolved.stand_x ?? (resolved.x + resolved.w / 2),
          standY: resolved.stand_y ?? 354,
        });
      });
      (scr.exits || []).forEach(ex => {
        if (ex.unlock_flag && !evalCondition(ex.unlock_flag)) return;
        entities.push({
          id: ex.entity_id,
          name: ex.label,
          x: ex.x,
          y: ex.y,
          w: ex.w,
          h: ex.h,
          standX: ex.stand_x ?? (ex.x + ex.w / 2),
          standY: ex.stand_y ?? 356,
        });
      });
      return {
        samDefault: scr.sam_default || { x: 224, y: 356 },
        entities,
      };
    }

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
            x: 24, y: 178, w: 118, h: 174, standX: 162, standY: 356,
          },
          {
            id: 'tour_guide',
            name: `${meta.tour_guide_org} Tour Guide`,
            x: 324, y: 232, w: 64, h: 115, standX: 292, standY: 352,
          },
          {
            id: 'kiosk',
            name: `${invFix.local_manufacturer.kiosk_label} Kiosk`,
            x: 424, y: 152, w: 146, h: 196, standX: 497, standY: 356,
          },
          {
            id: 'archive_lockbox',
            name: founder.present_blocked_prop.name,
            x: 686, y: 300, w: 66, h: 50, standX: 652, standY: 356,
          },
          {
            id: 'buckeye_tree',
            name: `Giant ${founder.regional_tree_species}`,
            x: f.WORLD_TREE_MOVED ? 154 : 644,
            y: 164,
            w: 156,
            h: 194,
            standX: f.WORLD_TREE_MOVED ? 232 : 608,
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
            x: 14, y: 204, w: 96, h: 142, standX: 118, standY: 354,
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
            x: 202, y: 224, w: 64, h: 115, standX: 234, standY: 356,
          },
          {
            id: 'hupmobile',
            name: invFix.broken_prop_past.name,
            x: 312,
            y: 196,
            w: 224,
            h: 148,
            standX: 424,
            standY: 360,
          },
          {
            id: 'george_halas',
            name: hub.vip_npcs[1].name,
            x: 554, y: f.FLAG_SEATING_FIXED ? 216 : 224, w: 64, h: 115, standX: 586, standY: 358,
          },
          {
            id: 'jim_thorpe',
            name: hub.vip_npcs[0].name,
            x: 626, y: f.FLAG_SEATING_FIXED ? 216 : 224, w: 64, h: 115, standX: 658, standY: 358,
          },
          {
            id: 'ralph_hay',
            name: hub.host_npc.name,
            x: 698, y: 224, w: 64, h: 115, standX: 730, standY: 358,
          },
          {
            id: 'diebold_safe',
            name: hub.locked_container.name,
            x: 800, y: 212, w: 112, h: 128, standX: 784, standY: 354,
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
          x: 146, y: 196, w: 84, h: 142, standX: 244, standY: 350,
        },
        {
          id: 'mop_pail',
          name: itemName('item_empty_mop_pail'),
          x: 262, y: 294, w: 52, h: 52, standX: 290, standY: 352,
          visible: !f.HAS_TOOK_PAIL,
        },
        {
          id: 'muddy_plate',
          name: f.FLAG_PIN_CLEANED ? founder.past_trigger_objects.revealed_object_name : 'Muddy Metal Plate',
          x: 550, y: 332, w: 64, h: 38, standX: 530, standY: 356,
        },
        {
          id: 'parks_worker',
          name: founder.past_trigger_objects.worker_name,
          x: 718, y: 226, w: 64, h: 115, standX: 690, standY: 354,
        },
      ],
    };
  }

  const THEME_PALETTES = {
    rust_belt_brick: {
      label: 'Rust Belt Brick & Steel',
      sky_present: '#5a7d9a',
      sky_past: '#c9b08b',
      masonry_primary: '#8b4535',
      masonry_secondary: '#5e3a32',
      accent_metal: '#b8860b',
      foliage: '#3b6e4c',
      neon_sign: '#e85d3f',
      ground_present: '#68627a',
      ground_past: '#695645',
      trim_wall: '#f0cfa0',
      showroom_wainscot: '#8f4d1e',
      alley_brick: '#8f3d3d',
    },
    riverfront: {
      label: 'Riverfront & Canal Landing',
      sky_present: '#5d9ec9',
      sky_past: '#d6c49e',
      masonry_primary: '#9c6b4f',
      masonry_secondary: '#4a6475',
      accent_metal: '#c49a45',
      foliage: '#2f6f4e',
      neon_sign: '#45b8ac',
      ground_present: '#6d7a84',
      ground_past: '#7a6855',
      trim_wall: '#ebd8b8',
      showroom_wainscot: '#5e4934',
      alley_brick: '#7c5844',
    },
    prairie_town: {
      label: 'Prairie Town Square',
      sky_present: '#5c9be6',
      sky_past: '#e0c794',
      masonry_primary: '#c29b61',
      masonry_secondary: '#7a5c43',
      accent_metal: '#d4a017',
      foliage: '#4c8c3a',
      neon_sign: '#f5b82e',
      ground_present: '#837b6c',
      ground_past: '#75634b',
      trim_wall: '#f7e6c4',
      showroom_wainscot: '#7c5633',
      alley_brick: '#9e6b47',
    },
    coastal: {
      label: 'Coastal Harbor & Pier',
      sky_present: '#4d92cc',
      sky_past: '#d4c6aa',
      masonry_primary: '#6f8596',
      masonry_secondary: '#3c5a72',
      accent_metal: '#d4af37',
      foliage: '#2f7a66',
      neon_sign: '#48e5c2',
      ground_present: '#627482',
      ground_past: '#665b4f',
      trim_wall: '#e6edf2',
      showroom_wainscot: '#3f5a70',
      alley_brick: '#5f7382',
    },
  };

  function resolveCityTheme() {
    const raw = (
      pack?.architectural_theme
      || pack?.city_metadata?.architectural_theme
      || pack?.theme_metadata?.architectural_theme
      || 'rust_belt_brick'
    ).toLowerCase();
    let key = raw;
    if (raw === 'prairie_courthouse') key = 'prairie_town';
    else if (raw === 'coastal_harbor') key = 'coastal';
    else if (!THEME_PALETTES[raw]) key = 'rust_belt_brick';
    const base = THEME_PALETTES[key];
    const seed = pack?.city_metadata?.palette_seed || pack?.palette_seed || {};
    return {
      key,
      pal: { ...base, ...seed },
    };
  }

  function renderThemeHorizonMotif(themeKey, pal, isPresent, isFuture) {
    if (isFuture) return '';
    const accent = pal.accent_metal || '#f5b82e';
    const foliage = pal.foliage || '#3b6e4c';
    if (themeKey === 'riverfront') {
      return `
        <!-- Riverfront Water Band & Arch Bridge Silhouette -->
        <rect x="0" y="290" width="960" height="35" fill="${isPresent ? '#2b6cb0' : '#4a6b7d'}" opacity="0.72" />
        <path d="M80,295 Q220,248 360,295 M360,295 Q500,248 640,295 M640,295 Q780,248 920,295" fill="none" stroke="${accent}" stroke-width="3" opacity="0.65" />
        <line x1="60" y1="295" x2="930" y2="295" stroke="${INK}" stroke-width="2" opacity="0.6" />
        <circle cx="888" cy="288" r="28" fill="${foliage}" stroke="${INK}" stroke-width="2" opacity="0.88" />
      `;
    }
    if (themeKey === 'prairie_town') {
      return `
        <!-- Prairie Horizon Trees & Distant Grain/Cupola Silhouette -->
        <ellipse cx="140" cy="242" rx="85" ry="26" fill="rgba(255,255,255,0.22)" />
        <ellipse cx="780" cy="228" rx="95" ry="28" fill="rgba(255,255,255,0.22)" />
        <rect x="442" y="240" width="76" height="85" fill="${pal.masonry_primary}" stroke="${INK}" stroke-width="2" opacity="0.55" />
        <polygon points="434,240 480,204 526,240" fill="${accent}" stroke="${INK}" stroke-width="2" opacity="0.7" />
        <circle cx="98" cy="296" r="32" fill="${foliage}" stroke="${INK}" stroke-width="2" opacity="0.9" />
        <circle cx="872" cy="294" r="34" fill="${foliage}" stroke="${INK}" stroke-width="2" opacity="0.9" />
      `;
    }
    if (themeKey === 'coastal') {
      return `
        <!-- Coastal Harbor Bay & Lighthouse Beacon -->
        <rect x="0" y="288" width="960" height="37" fill="${isPresent ? '#2a6f97' : '#4a687a'}" opacity="0.75" />
        <path d="M30,308 Q90,302 150,308 T270,308 T390,308 T510,308 T630,308 T750,308 T870,308" fill="none" stroke="rgba(255,255,255,0.35)" stroke-width="2" />
        <polygon points="846,288 854,196 876,196 884,288" fill="#f8f9fa" stroke="${INK}" stroke-width="2" opacity="0.88" />
        <rect x="852" y="182" width="26" height="14" rx="3" fill="${accent}" stroke="${INK}" stroke-width="2" />
        <polygon points="878,189 958,160 958,212" fill="rgba(255,235,140,0.22)" />
      `;
    }
    // rust_belt_brick default
    return `
      <!-- Rust Belt Steel Truss & Industrial Brick Horizon -->
      <g stroke="${INK}" stroke-width="2" opacity="0.68">
        <rect x="242" y="218" width="18" height="107" fill="${pal.masonry_secondary}" />
        <rect x="276" y="232" width="16" height="93" fill="${pal.masonry_secondary}" />
        <line x1="304" y1="262" x2="652" y2="262" stroke="${accent}" stroke-width="3" />
        <path d="M304,262 L338,236 L372,262 L406,236 L440,262 L520,262 L554,236 L588,262 L622,236 L652,262" fill="none" stroke="${accent}" stroke-width="2" />
      </g>
      <circle cx="888" cy="292" r="30" fill="${foliage}" stroke="${INK}" stroke-width="2" opacity="0.88" />
    `;
  }

  function renderThemedExpansionBackdrop(scr, pal, themeKey) {
    const cityName = pack?.city_metadata?.city_name || 'City';
    const isFuture = scr.era >= 2100;
    const isPresent = scr.era >= packMeta.presentYear && !isFuture;
    const skyTop = isFuture ? '#090d24' : (isPresent ? (pal?.sky_present || '#2c4a70') : (pal?.sky_past || '#9a7b56'));
    const skyBot = isFuture ? '#1e3a5f' : (isPresent ? (pal?.masonry_secondary || '#4a3d5c') : (pal?.masonry_primary || '#6b4735'));
    const brick = pal?.masonry_primary || '#7d3f2e';
    const trim = pal?.accent_metal || '#f5b82e';
    const neon = pal?.neon_sign || '#48e5c2';
    const foliage = pal?.foliage || '#3b6e4c';
    const actObj = getActiveAct();
    const isDone = Boolean(actObj?.completion_flag && evalCondition(actObj.completion_flag));

    return `
      <defs>
        <linearGradient id="expSky_${esc(scr.screen_id)}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${skyTop}" />
          <stop offset="100%" stop-color="${skyBot}" />
        </linearGradient>
      </defs>
      <rect width="960" height="325" fill="url(#expSky_${esc(scr.screen_id)})" />
      ${renderThemeHorizonMotif(themeKey, pal, isPresent, isFuture)}
      <g stroke="${INK}" stroke-width="2">
        <rect x="34" y="136" width="128" height="189" fill="${brick}" opacity="0.92" />
        <rect x="172" y="102" width="142" height="223" fill="${pal?.masonry_secondary || '#4e3932'}" opacity="0.94" />
        <rect x="650" y="114" width="136" height="211" fill="${pal?.masonry_secondary || '#4e3932'}" opacity="0.94" />
        <rect x="796" y="142" width="130" height="183" fill="${brick}" opacity="0.92" />
      </g>
      <circle cx="888" cy="288" r="34" fill="${foliage}" stroke="${INK}" stroke-width="2" opacity="0.88" />
      <rect x="356" y="20" width="530" height="40" rx="8" fill="#171226" stroke="${isDone ? '#69db7c' : trim}" stroke-width="2.5" />
      <text x="621" y="45" text-anchor="middle" fill="${isDone ? '#69db7c' : neon}" font-size="12.5" font-weight="900">${esc((scr.title.length > 48 ? scr.title.slice(0, 47) + '…' : scr.title).toUpperCase())}</text>
      <text x="621" y="78" text-anchor="middle" fill="#f4f1de" font-size="11" font-weight="700" opacity="0.9">${esc(cityName)} · ${esc(scr.era)} · ${esc(THEME_PALETTES[themeKey]?.label || themeKey)} ${isDone ? '✓ RESTORED' : ''}</text>
      <rect x="0" y="325" width="960" height="105" fill="${isFuture ? '#27324d' : (isPresent ? (pal?.ground_present || '#565069') : (pal?.ground_past || '#695645'))}" stroke="${INK}" stroke-width="2" />
      <line x1="0" y1="366" x2="960" y2="366" stroke="rgba(255,255,255,0.16)" stroke-width="1.5" />
    `;
  }

  function renderBackdrop(screenId) {
    const f = state.flags;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE.historical_payload;
    const isCanton = pack.pack_id === 'us_oh_canton';
    const resolvedTheme = !isCanton ? resolveCityTheme() : null;
    const themeKey = resolvedTheme?.key || 'rust_belt_brick';
    const pal = resolvedTheme?.pal || null;

    if (isCanton && screenId.startsWith('act3_')) {
      return renderAct3Backdrop(screenId);
    }

    if (!isCanton && (screenId.startsWith('act2_') || screenId.startsWith('act3_'))) {
      const scrObj = packMeta?.screensById?.[screenId];
      if (scrObj) return renderThemedExpansionBackdrop(scrObj, pal, themeKey);
    }

    if (screenId === 'present_plaza') {
      const lmName = f.TIMELINE_RESTORED
        ? meta.threatened_modern_landmark.real_name
        : meta.threatened_modern_landmark.glitched_name;
      const skyTop = f.TIMELINE_RESTORED ? (pal?.sky_present || '#2148a8') : '#3d1552';
      const skyMid = f.TIMELINE_RESTORED ? (pal?.masonry_secondary || '#4c86d6') : '#7b2978';
      const skyBot = f.TIMELINE_RESTORED ? '#99d5f5' : '#de6cb6';
      const bldgFill = pal?.masonry_primary || '#2d244d';
      const walkTop = pal?.ground_present || '#76708a';
      const walkBot = pal?.masonry_secondary || '#4e495e';
      const horizonMotif = pal ? renderThemeHorizonMotif(themeKey, pal, true, false) : '';

      return `
        <defs>
          <linearGradient id="plazaSky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${skyTop}" />
            <stop offset="55%" stop-color="${skyMid}" />
            <stop offset="100%" stop-color="${skyBot}" />
          </linearGradient>
          <linearGradient id="plazaWalk" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${walkTop}" />
            <stop offset="100%" stop-color="${walkBot}" />
          </linearGradient>
        </defs>
        <rect width="960" height="430" fill="url(#plazaSky)" />
        <!-- Horizon Haze & Distant Cityscape -->
        <rect x="0" y="215" width="960" height="110" fill="rgba(255,255,255,0.06)" />
        ${horizonMotif}
        <g stroke="${INK}" stroke-width="2">
          <rect x="0" y="148" width="92" height="177" fill="${pal ? bldgFill : '#231c3d'}" />
          <rect x="92" y="108" width="118" height="217" fill="${bldgFill}" />
          <rect x="210" y="168" width="100" height="157" fill="${pal ? (pal.masonry_secondary || bldgFill) : '#352a59'}" />
          <rect x="655" y="156" width="102" height="169" fill="${pal ? (pal.masonry_secondary || bldgFill) : '#322854'}" />
          <rect x="757" y="114" width="112" height="211" fill="${bldgFill}" />
          <rect x="869" y="144" width="91" height="181" fill="${pal ? bldgFill : '#1e1736'}" />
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
            ? `<ellipse cx="145" cy="116" rx="108" ry="60" fill="${pal?.accent_metal || '#f5b82e'}" stroke="${INK}" stroke-width="2.5" />
               <path d="M55,112 A90,48 0 0,1 235,112" fill="none" stroke="#fff3bf" stroke-width="3" opacity="0.7" />
               <rect x="37" y="112" width="216" height="72" fill="#e8e2d0" stroke="${INK}" stroke-width="2.5" />
               <rect x="37" y="112" width="216" height="14" fill="#d3cbb8" />
               <text x="145" y="96" text-anchor="middle" font-size="28">${isCanton ? '🏈' : (themeKey === 'riverfront' ? '🚢' : (themeKey === 'coastal' ? '⚓' : (themeKey === 'prairie_town' ? '🌾' : '🏛️')))}</text>`
            : `<path d="M40,70 L248,66 L244,174 L44,178 Z" fill="#2d1747" stroke="${INK}" stroke-width="2.5" stroke-linejoin="round" />
               <path d="M188,67 L248,66 L244,174 L184,175 Z" fill="#1e0e33" />
               <path d="M48,78 L240,74 L237,164 L51,168 Z" fill="none" stroke="#48e5c2" stroke-width="2" />
               ${renderCroquetEmblemSvg(145, 118, 1.05)}
               <rect x="64" y="150" width="162" height="18" rx="4" fill="#e94f8a" stroke="${INK}" stroke-width="2" />
               <text x="145" y="163" text-anchor="middle" fill="#fff3bf" font-size="10.5" font-weight="900">TEMPORAL GLITCH!</text>`}
          <rect x="0" y="168" width="290" height="30" rx="6" fill="#171226" stroke="${pal?.neon_sign || '#f5b82e'}" stroke-width="2" />
          <text x="145" y="188" text-anchor="middle" fill="${pal?.accent_metal || '#f5b82e'}" font-size="12" font-weight="900">${esc(lmName.toUpperCase())}</text>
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
      const brickTone = pal?.alley_brick || '#8f3d3d';
      const brickMortar = pal?.masonry_secondary || '#782f2f';
      const alleyGround = pal?.ground_present || '#595366';
      let bricks = '';
      for (let row = 0; row < 8; row += 1) {
        const yy = 44 + row * 34;
        const offset = (row % 2) * 32;
        for (let col = 0; col < 14; col += 1) {
          const xx = 42 + col * 64 + offset;
          if (xx < 880) {
            bricks += `<rect x="${xx}" y="${yy}" width="46" height="16" rx="2" fill="${brickMortar}" opacity="0.55" />`;
          }
        }
      }
      return `
        <defs>
          <linearGradient id="alleySky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${pal?.sky_present || '#1d162b'}" />
            <stop offset="100%" stop-color="${pal?.masonry_secondary || '#3a284f'}" />
          </linearGradient>
          <linearGradient id="alleyFloor" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${alleyGround}" />
            <stop offset="100%" stop-color="#3c3747" />
          </linearGradient>
        </defs>
        <rect width="960" height="430" fill="url(#alleySky)" />
        <!-- Brick Tavern Wall -->
        <rect x="28" y="24" width="904" height="301" fill="${brickTone}" stroke="${INK}" stroke-width="2" />
        <rect x="28" y="24" width="904" height="16" fill="${brickMortar}" stroke="${INK}" stroke-width="2" />
        ${bricks}
        <!-- Alley Pipes & Fire Escape Trim -->
        <rect x="336" y="40" width="14" height="285" fill="#463f54" stroke="${INK}" stroke-width="2" />
        <rect x="614" y="40" width="14" height="285" fill="#463f54" stroke="${INK}" stroke-width="2" />
        <!-- Business Signage -->
        <rect x="275" y="44" width="410" height="44" rx="8" fill="#171226" stroke="${pal?.neon_sign || '#f5b82e'}" stroke-width="2" />
        <text x="480" y="72" text-anchor="middle" fill="${pal?.accent_metal || '#f5b82e'}" font-size="18" font-weight="900">${esc(biz.business_name.toUpperCase())} — EST. ${esc(biz.established_year)}</text>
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
      const wallTop = pal?.trim_wall || '#f0cfa0';
      const wallBot = pal?.sky_past || '#d4a36a';
      const wainscot = pal?.showroom_wainscot || '#8f4d1e';
      return `
        <defs>
          <linearGradient id="showroomWall" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${wallTop}" />
            <stop offset="100%" stop-color="${wallBot}" />
          </linearGradient>
          <linearGradient id="showroomFloor" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${pal?.masonry_primary || '#b86b24'}" />
            <stop offset="100%" stop-color="${pal?.masonry_secondary || '#874913'}" />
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
        <rect x="0" y="255" width="960" height="70" fill="${wainscot}" stroke="${INK}" stroke-width="2" />
        <rect x="668" y="294" width="74" height="31" rx="3" fill="${pal?.masonry_secondary || '#6b3814'}" stroke="${INK}" stroke-width="2" />
        <!-- Showroom Banner -->
        <polygon points="245,16 715,12 708,62 252,66" fill="${pal?.masonry_secondary || '#8d1b3d'}" stroke="${INK}" stroke-width="2" />
        <text x="480" y="45" text-anchor="middle" fill="${pal?.accent_metal || '#f5b82e'}" font-size="15" font-weight="900">${esc(hub.venue_name.toUpperCase())} — ${esc(hub.event_date.toUpperCase())}</text>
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

    if (screenId === 'act2_hoover_2026') {
      const restored = f.ACT2_COMPLETED;
      return `
        <defs>
          <linearGradient id="hooverWall" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${restored ? '#e8d8c3' : '#d6c1b8'}" />
            <stop offset="100%" stop-color="${restored ? '#c9b093' : '#b39590'}" />
          </linearGradient>
          <linearGradient id="hooverFloor" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#8c542b" />
            <stop offset="100%" stop-color="#5e3418" />
          </linearGradient>
        </defs>
        <rect width="960" height="325" fill="url(#hooverWall)" />
        <!-- Victorian Parlor Windows -->
        <g stroke="${INK}" stroke-width="2">
          <rect x="74" y="76" width="110" height="170" rx="8" fill="#bfe3f2" />
          <line x1="129" y1="76" x2="129" y2="246" /><line x1="74" y1="160" x2="184" y2="160" />
          <rect x="776" y="76" width="110" height="170" rx="8" fill="#bfe3f2" />
          <line x1="831" y1="76" x2="831" y2="246" /><line x1="776" y1="160" x2="886" y2="160" />
        </g>
        <!-- Victorian Wainscoting -->
        <rect x="0" y="255" width="960" height="70" fill="#6b3e22" stroke="${INK}" stroke-width="2" />
        <!-- Brass Chandelier -->
        <g stroke="${INK}" stroke-width="2">
          <line x1="480" y1="0" x2="480" y2="54" />
          <rect x="440" y="54" width="80" height="10" rx="4" fill="#f5b82e" />
          <circle cx="448" cy="48" r="8" fill="#ffe08a" /><circle cx="480" cy="46" r="9" fill="#ffe08a" /><circle cx="512" cy="48" r="8" fill="#ffe08a" />
        </g>
        <!-- Museum Banner (Glitched vs Restored) -->
        <rect x="255" y="76" width="450" height="44" rx="8" fill="#171226" stroke="${restored ? '#69db7c' : '#e94f8a'}" stroke-width="2.5" />
        <text x="480" y="103" text-anchor="middle" fill="${restored ? '#69db7c' : '#f5b82e'}" font-size="13.5" font-weight="900">${restored ? 'HOOVER HISTORICAL CENTER — EST. 1908' : 'CANTON MANUAL BROOM & FEATHER-DUSTER EMPORIUM'}</text>
        <!-- Hardwood Parlor Floor (y = 325..430) -->
        <rect x="0" y="325" width="960" height="105" fill="url(#hooverFloor)" stroke="${INK}" stroke-width="2" />
        <g stroke="#4a2810" stroke-width="1.5">
          <line x1="160" y1="325" x2="40" y2="430" />
          <line x1="360" y1="325" x2="290" y2="430" />
          <line x1="560" y1="325" x2="620" y2="430" />
          <line x1="780" y1="325" x2="900" y2="430" />
          <line x1="0" y1="376" x2="960" y2="376" />
        </g>
      `;
    }

    // past_alley
    const pastBrick = pal?.alley_brick || '#7d3f2e';
    const pastBrickShade = pal?.masonry_secondary || '#632e20';
    const pastGround = pal?.ground_past || '#695645';
    let oldBricks = '';
    for (let row = 0; row < 7; row += 1) {
      const yy = 42 + row * 38;
      const offset = (row % 2) * 34;
      for (let col = 0; col < 13; col += 1) {
        const xx = 42 + col * 68 + offset;
        if (xx < 880) {
          oldBricks += `<rect x="${xx}" y="${yy}" width="48" height="18" rx="2" fill="${pastBrickShade}" opacity="0.5" />`;
        }
      }
    }
    return `
      <defs>
        <linearGradient id="pastAlleySky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${pal?.sky_past ? '#2b241d' : '#211913'}" />
          <stop offset="100%" stop-color="${pal?.masonry_secondary || '#423022'}" />
        </linearGradient>
        <linearGradient id="pastAlleyGround" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${pastGround}" />
          <stop offset="100%" stop-color="#47382b" />
        </linearGradient>
      </defs>
      <rect width="960" height="430" fill="url(#pastAlleySky)" />
      <rect x="26" y="24" width="908" height="301" fill="${pastBrick}" stroke="${INK}" stroke-width="2" />
      <rect x="26" y="24" width="908" height="16" fill="${pastBrickShade}" stroke="${INK}" stroke-width="2" />
      ${oldBricks}
      <!-- Vintage Alley Wall Sign & Lamppost -->
      <rect x="330" y="54" width="300" height="36" rx="6" fill="#2b1e14" stroke="${pal?.accent_metal || '#f5b82e'}" stroke-width="2" />
      <text x="480" y="77" text-anchor="middle" fill="${pal?.accent_metal || '#f5b82e'}" font-size="14" font-weight="900">${esc(meta.eras.past_year)} SERVICE ALLEY</text>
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

  function renderAct3Backdrop(screenId) {
    const f = state.flags;

    if (screenId === 'act3_front_porch_1896') {
      let pickets = '';
      for (let x = 28; x <= 916; x += 26) {
        pickets += `<rect x="${x}" y="294" width="12" height="44" rx="2" fill="#f8f9fa" stroke="${INK}" stroke-width="1.5" />`;
      }
      return `
        <defs>
          <linearGradient id="porchSky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#3b82f6" />
            <stop offset="100%" stop-color="#bfdbfe" />
          </linearGradient>
        </defs>
        <rect width="960" height="330" fill="url(#porchSky)" />
        <!-- 1896 Queen Anne McKinley Residence -->
        <rect x="190" y="54" width="580" height="271" fill="#e9d8a6" stroke="${INK}" stroke-width="2" />
        <polygon points="150,58 480,10 810,58" fill="#6b2d2d" stroke="${INK}" stroke-width="2" />
        <rect x="240" y="90" width="76" height="104" rx="4" fill="#a8dadc" stroke="${INK}" stroke-width="2" />
        <rect x="644" y="90" width="76" height="104" rx="4" fill="#a8dadc" stroke="${INK}" stroke-width="2" />
        <!-- Porch Pillars & Patriotic Bunting -->
        <rect x="215" y="142" width="16" height="183" fill="#f8f9fa" stroke="${INK}" stroke-width="2" />
        <rect x="729" y="142" width="16" height="183" fill="#f8f9fa" stroke="${INK}" stroke-width="2" />
        <path d="M230,148 Q355,194 480,148 Q605,194 730,148" fill="#d90429" stroke="#f5b82e" stroke-width="3" />
        <rect x="370" y="20" width="380" height="32" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="2" />
        <text x="560" y="41" text-anchor="middle" fill="#f5b82e" font-size="12.5" font-weight="900">1896 MCKINLEY FRONT PORCH — 821 MARKET N</text>
        <!-- White Picket Fence & Market Ave Lawn / Walk (y = 325..430) -->
        ${pickets}
        <rect x="0" y="325" width="960" height="105" fill="#4f772d" stroke="${INK}" stroke-width="2" />
        <polygon points="370,325 590,325 650,430 310,430" fill="#c28e67" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="364" x2="960" y2="364" stroke="rgba(255,255,255,0.18)" stroke-width="1.5" />
      `;
    }

    if (screenId === 'act3_dueber_1925') {
      return `
        <rect width="960" height="325" fill="#9c4b36" />
        <!-- Industrial Brick Factory Windows -->
        <g stroke="${INK}" stroke-width="2">
          <rect x="74" y="64" width="170" height="175" rx="6" fill="#bde0fe" />
          <line x1="159" y1="64" x2="159" y2="239" /><line x1="74" y1="152" x2="244" y2="152" />
          <rect x="716" y="64" width="170" height="175" rx="6" fill="#bde0fe" />
          <line x1="801" y1="64" x2="801" y2="239" /><line x1="716" y1="152" x2="886" y2="152" />
        </g>
        <!-- Giant Railway Chronometer Wall Clock -->
        <circle cx="480" cy="148" r="76" fill="#f8edeb" stroke="#f5b82e" stroke-width="5" />
        <circle cx="480" cy="148" r="64" fill="none" stroke="${INK}" stroke-width="2" />
        <line x1="480" y1="148" x2="480" y2="104" stroke="${INK}" stroke-width="4" stroke-linecap="round" />
        <line x1="480" y1="148" x2="516" y2="162" stroke="#c92a42" stroke-width="3" stroke-linecap="round" />
        <rect x="358" y="20" width="440" height="36" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="2" />
        <text x="578" y="43" text-anchor="middle" fill="#f5b82e" font-size="13" font-weight="900">1925 DUEBER-HAMPDEN WATCH WORKS — CANTON, O.</text>
        <rect x="0" y="325" width="960" height="105" fill="#7f4f24" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="366" x2="960" y2="366" stroke="#582f0e" stroke-width="2" />
      `;
    }

    if (screenId === 'act3_mckinley_hotel_2026') {
      return `
        <rect width="960" height="325" fill="#3c1b29" />
        <rect x="0" y="232" width="960" height="93" fill="#5e2a38" stroke="${INK}" stroke-width="2" />
        <!-- Presidential Arch & DoubleTree Football Banner -->
        <rect x="356" y="20" width="520" height="40" rx="8" fill="#171226" stroke="#f5b82e" stroke-width="2" />
        <text x="616" y="45" text-anchor="middle" fill="#f5b82e" font-size="12.5" font-weight="900">MCKINLEY GRAND HOTEL — 320 MARKET AVE S (DOUBLETREE)</text>
        <rect x="114" y="88" width="124" height="122" rx="6" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
        <text x="176" y="156" text-anchor="middle" font-size="42">🏛️</text>
        <rect x="722" y="88" width="124" height="122" rx="6" fill="#2b6cb0" stroke="${INK}" stroke-width="2" />
        <text x="784" y="156" text-anchor="middle" font-size="42">🏈</text>
        <rect x="0" y="325" width="960" height="105" fill="#7a2e45" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="366" x2="960" y2="366" stroke="#471625" stroke-width="2" />
      `;
    }

    if (screenId === 'act3_georges_1963') {
      let stools = '';
      for (let i = 0; i < 4; i += 1) {
        stools += `<rect x="${92 + i * 52}" y="280" width="24" height="45" fill="#3a334d" stroke="${INK}" stroke-width="1.5" /><ellipse cx="${104 + i * 52}" cy="278" rx="18" ry="8" fill="#d90429" stroke="${INK}" stroke-width="2" />`;
      }
      return `
        <rect width="960" height="325" fill="#2b1922" />
        <!-- Neon Window & Live Music Stage Corner -->
        <rect x="366" y="20" width="510" height="40" rx="8" fill="#140d14" stroke="#e94f8a" stroke-width="2.5" />
        <text x="621" y="45" text-anchor="middle" fill="#f5b82e" font-size="13" font-weight="900">GEORGE'S LOUNGE — EST. 1959 BY GEORGE LUNGOCIU</text>
        <rect x="72" y="94" width="220" height="40" rx="6" fill="#5e1b29" stroke="#f5b82e" stroke-width="2" />
        <text x="182" y="119" text-anchor="middle" fill="#fff" font-size="11.5" font-weight="900">ANNIE'S HOT ROAST BEEF</text>
        <rect x="748" y="94" width="150" height="128" rx="8" fill="#1d1424" stroke="#48e5c2" stroke-width="2" />
        <text x="823" y="156" text-anchor="middle" font-size="38">🎷</text>
        <text x="823" y="196" text-anchor="middle" fill="#48e5c2" font-size="10" font-weight="900">LIVE MUSIC</text>
        <rect x="64" y="242" width="248" height="83" fill="#4f2d1f" stroke="${INK}" stroke-width="2" />
        ${stools}
        <rect x="0" y="325" width="960" height="105" fill="#422a2a" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="366" x2="960" y2="366" stroke="#261616" stroke-width="2" />
      `;
    }

    if (screenId === 'act3_georges_2026') {
      return `
        <rect width="960" height="325" fill="#7c2d2d" />
        <rect x="356" y="20" width="550" height="40" rx="8" fill="#171226" stroke="#48e5c2" stroke-width="2" />
        <text x="631" y="45" text-anchor="middle" fill="#48e5c2" font-size="12.5" font-weight="900">GEORGE'S LOUNGE (229 CLEVELAND NW) — "WHERE BURGERS ARE ART"</text>
        <!-- Arts District Gallery Wall Canvases -->
        <rect x="82" y="96" width="108" height="96" rx="6" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
        <text x="136" y="154" text-anchor="middle" font-size="40">🍔</text>
        <rect x="772" y="96" width="108" height="96" rx="6" fill="#e94f8a" stroke="${INK}" stroke-width="2" />
        <text x="826" y="154" text-anchor="middle" font-size="40">🎨</text>
        <rect x="0" y="325" width="960" height="105" fill="#6b4423" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="368" x2="960" y2="368" stroke="#452a14" stroke-width="2" />
      `;
    }

    if (screenId === 'act3_hof_1963') {
      return `
        <defs>
          <linearGradient id="hof63Sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#1d4ed8" />
            <stop offset="100%" stop-color="#93c5fd" />
          </linearGradient>
        </defs>
        <rect width="960" height="330" fill="url(#hof63Sky)" />
        <!-- 1963 Fluted Football Dome & Plaza Building -->
        <rect x="180" y="164" width="600" height="161" fill="#e2e8f0" stroke="${INK}" stroke-width="2" />
        <path d="M350,164 A130,96 0 0,1 610,164 Z" fill="#cbd5e1" stroke="${INK}" stroke-width="2" />
        <path d="M402,164 A78,96 0 0,1 558,164" fill="none" stroke="#64748b" stroke-width="2" />
        <rect x="356" y="20" width="530" height="38" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="2" />
        <text x="621" y="44" text-anchor="middle" fill="#f5b82e" font-size="12.5" font-weight="900">PRO FOOTBALL HALL OF FAME OPENING DAY — SEPT 7, 1963</text>
        <rect x="0" y="325" width="960" height="105" fill="#94a3b8" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="366" x2="960" y2="366" stroke="#64748b" stroke-width="2" />
      `;
    }

    if (screenId === 'act3_hof_2026') {
      const clear = f.ACT3_GOT_BID_BRIEFCASE;
      return `
        <rect width="960" height="325" fill="${clear ? '#172554' : '#3b0764'}" />
        <!-- Fluted Dome Interior Rafters -->
        <path d="M90,325 Q480,-20 870,325" fill="none" stroke="${clear ? '#f5b82e' : '#e94f8a'}" stroke-width="5" opacity="0.65" />
        <rect x="356" y="20" width="540" height="40" rx="8" fill="#171226" stroke="${clear ? '#69db7c' : '#e94f8a'}" stroke-width="2.5" />
        <text x="626" y="45" text-anchor="middle" fill="${clear ? '#69db7c' : '#f5b82e'}" font-size="12.5" font-weight="900">${clear ? '2026 HOF BUST GALLERY — CHARTER LEGENDS RESTORED!' : '2026 HOF BUST GALLERY — STATIC DISTORTION ACTIVE!'}</text>
        ${!clear ? '<rect x="0" y="110" width="960" height="6" fill="rgba(72,229,194,0.3)" /><rect x="0" y="210" width="960" height="5" fill="rgba(233,79,138,0.35)" />' : ''}
        <rect x="0" y="325" width="960" height="105" fill="#1e293b" stroke="${INK}" stroke-width="2" />
        <line x1="0" y1="368" x2="960" y2="368" stroke="#334155" stroke-width="2" />
      `;
    }

    // act3_future_2126
    return `
      <defs>
        <linearGradient id="sky2126" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#090d24" />
          <stop offset="100%" stop-color="#1e3a5f" />
        </linearGradient>
      </defs>
      <rect width="960" height="325" fill="url(#sky2126)" />
      <!-- Skyline: Illuminated Dome, Monument Hill Spire & Skybridge Towers -->
      <rect x="92" y="136" width="84" height="189" fill="#1e293b" stroke="#48e5c2" stroke-width="2" />
      <rect x="784" y="116" width="92" height="209" fill="#1e293b" stroke="#f5b82e" stroke-width="2" />
      <path d="M320,325 A160,115 0 0,1 640,325 Z" fill="rgba(72,229,194,0.18)" stroke="#48e5c2" stroke-width="2" />
      <rect x="356" y="20" width="530" height="40" rx="8" fill="#171226" stroke="#48e5c2" stroke-width="2" />
      <text x="621" y="45" text-anchor="middle" fill="#48e5c2" font-size="13" font-weight="900">2126 FUTURE CANTON — TRICENTENNIAL SKYBRIDGE TERRACE</text>
      <rect x="0" y="325" width="960" height="105" fill="#27324d" stroke="${INK}" stroke-width="2" />
      <line x1="0" y1="366" x2="960" y2="366" stroke="#48e5c2" stroke-width="2" opacity="0.55" />
    `;
  }

  const CANTON_CHAR_SPRITE_ALIASES = {
    act2_museum_docent: 'tour_guide',
    act3_hof_archivist: 'tour_guide',
  };

  function resolveSpriteCharId(packId, charId) {
    if (!charId) return charId;
    if (packId === 'us_oh_canton') {
      return CANTON_CHAR_SPRITE_ALIASES[charId] || charId;
    }
    return charId;
  }

  function resolveCharSpriteUrl(packId, charId, pose) {
    if (!charId || !spriteManifest) return null;
    const resolvedId = resolveSpriteCharId(packId, charId);
    const stem = `${resolvedId}_${pose}`;
    const packStems = spriteManifest.packs?.[packId];
    if (Array.isArray(packStems) && packStems.includes(stem)) {
      return `./assets/packs/${packId}/chars/${stem}.webp`;
    }
    if (Array.isArray(spriteManifest.shared) && spriteManifest.shared.includes(stem)) {
      return `./assets/chars/${stem}.webp`;
    }
    return null;
  }

  function getDeterministicDelaySec(seedStr) {
    let h = 0;
    for (let i = 0; i < seedStr.length; i += 1) {
      h = (h * 31 + seedStr.charCodeAt(i)) % 997;
    }
    return ((h % 16) * 0.2).toFixed(2);
  }

  function renderCharacterSprite(opts) {
    const {
      shirt,
      shirtShade,
      shirtLight = null,
      pants = '#262b44',
      pantsShade = '#1a1e33',
      hair,
      skin,
      skinShade,
      label,
      charId = '',
      speakerKeys = '',
      hatStyle = null,
      hatColor = null,
      apron = false,
      apronColor = '#f4f1de',
      vest = null,
      tieColor = null,
      bowtie = false,
      badge = false,
      clipboard = false,
      wrench = false,
      glasses = false,
      loupe = false,
      carnation = false,
      mustache = null,
      hairStyle = 'parted',
      mood = 'neutral',
      eyeDx = 0,
      skewDeg = -2.5,
      offsetY = 0,
      breatheDelay = null,
    } = opts;

    const packId = pack?.pack_id || 'us_oh_canton';
    const idleImgUrl = charId ? resolveCharSpriteUrl(packId, charId, 'idle') : null;
    const talkImgUrl = charId ? resolveCharSpriteUrl(packId, charId, 'talk') : null;
    const keysAttr = esc(speakerKeys || label || charId);
    const delay = breatheDelay || getDeterministicDelaySec(charId || label || 'npc');

    const resolvedHatStyle = hatStyle || (hatColor ? 'fedora' : 'none');
    const resolvedLight = shirtLight || 'rgba(255,255,255,0.26)';
    const eyeShift = clamp(eyeDx, -1.6, 1.6);

    // Expressive DOTT eyebrows
    let browMarkup = '';
    if (mood === 'worried') {
      browMarkup = `
        <path d="M23,20 Q26,18 29,20" fill="none" stroke="${INK}" stroke-width="1.6" stroke-linecap="round" />
        <path d="M35,20 Q38,18 41,20" fill="none" stroke="${INK}" stroke-width="1.6" stroke-linecap="round" />
      `;
    } else if (mood === 'determined' || mood === 'intense') {
      browMarkup = `
        <path d="M23,19 L29,21" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
        <path d="M41,19 L35,21" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
      `;
    } else if (mood === 'cheerful') {
      browMarkup = `
        <path d="M23,19 Q26,16.5 29,19" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round" />
        <path d="M35,19 Q38,16.5 41,19" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round" />
      `;
    } else {
      browMarkup = `
        <path d="M23,19.5 Q26,18 29,19" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round" />
        <path d="M35,19 Q38,18 41,19.5" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round" />
      `;
    }

    // Hair styles
    let hairMarkup = '';
    if (hairStyle === 'swept') {
      hairMarkup = `<path d="M17,22 Q19,7 34,8 Q46,9 46,21 Q39,14 28,15 Q21,16 17,22 Z" fill="${hair}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <path d="M24,11 Q30,8 37,11" fill="none" stroke="rgba(255,255,255,0.22)" stroke-width="1.1" stroke-linecap="round" />`;
    } else if (hairStyle === 'bob') {
      hairMarkup = `<path d="M16,28 Q16,8 32,8 Q48,8 48,28 Q46,24 44,19 Q32,14 20,19 Q18,24 16,28 Z" fill="${hair}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />`;
    } else if (hairStyle === 'balding') {
      hairMarkup = `<path d="M17,24 Q17,17 21,16 L21,22 Z M47,24 Q47,17 43,16 L43,22 Z" fill="${hair}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round" />`;
    } else {
      hairMarkup = `<path d="M17,22 Q18,8 32,8 Q46,8 46,22 Q37,14 27,15 Q21,16 17,22 Z" fill="${hair}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <path d="M26,11 L29,15" fill="none" stroke="${INK}" stroke-width="1.1" stroke-linecap="round" />`;
    }

    // Period & profession hats
    let hatMarkup = '';
    const hc = hatColor || '#2f2938';
    if (resolvedHatStyle === 'tophat') {
      hatMarkup = `
        <path d="M14,15 L50,15 Q48,18 32,18 Q16,18 14,15 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <path d="M21,15 L22,1 L42,1 L43,15 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <rect x="21.5" y="11" width="21" height="3.5" fill="#7f1d1d" stroke="${INK}" stroke-width="1.1" />
      `;
    } else if (resolvedHatStyle === 'fedora') {
      hatMarkup = `
        <ellipse cx="32" cy="14" rx="18" ry="3.6" fill="${hc}" stroke="${INK}" stroke-width="2.1" />
        <path d="M20,13.5 L23,4 Q32,2 41,4 L44,13.5 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <path d="M21,11 L43,11" stroke="#f5b82e" stroke-width="2" />
      `;
    } else if (resolvedHatStyle === 'bowler') {
      hatMarkup = `
        <ellipse cx="32" cy="14" rx="17" ry="3.2" fill="${hc}" stroke="${INK}" stroke-width="2.1" />
        <path d="M20,13.5 A12,11 0 0,1 44,13.5 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" />
      `;
    } else if (resolvedHatStyle === 'nursecap') {
      hatMarkup = `
        <path d="M20,14 L23,4 L41,4 L44,14 Z" fill="#f8f9fa" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <rect x="22" y="10" width="20" height="3.2" fill="#2563eb" stroke="${INK}" stroke-width="1.1" />
      `;
    } else if (resolvedHatStyle === 'newsboy' || resolvedHatStyle === 'workcap') {
      hatMarkup = `
        <path d="M18,15 Q20,5 34,6 Q45,7 45,14 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <path d="M34,13 L50,15 Q44,17 34,15 Z" fill="${hc}" stroke="${INK}" stroke-width="1.9" />
      `;
    } else if (resolvedHatStyle === 'ranger') {
      hatMarkup = `
        <ellipse cx="32" cy="14" rx="19" ry="3.2" fill="${hc}" stroke="${INK}" stroke-width="2.1" />
        <path d="M22,13.5 L26,4 L32,6 L38,4 L42,13.5 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
      `;
    } else if (resolvedHatStyle === 'bellhop') {
      hatMarkup = `
        <path d="M22,13 L23,5 L41,5 L42,13 Z" fill="${hc}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
        <line x1="23" y1="9" x2="41" y2="9" stroke="#171226" stroke-width="1.4" />
      `;
    } else if (resolvedHatStyle === 'chef') {
      hatMarkup = `
        <path d="M19,14 Q17,5 26,5 Q32,2 38,5 Q47,5 45,14 Z" fill="#f8f9fa" stroke="${INK}" stroke-width="2.1" />
        <rect x="20" y="12" width="24" height="3.5" fill="${hc}" stroke="${INK}" stroke-width="1.2" />
      `;
    }

    const svgRigHtml = `
      <g class="char-breathe" style="animation-delay: ${delay}s;">
        <g transform="translate(32, 108) skewX(${skewDeg}) translate(-32, -108)">
          <!-- Legs & Trousers -->
          <path d="M22,78 L21,103 L29,103 L30,78 Z" fill="${pants}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <path d="M34,78 L35,103 L43,103 L42,78 Z" fill="${pantsShade}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <line x1="25" y1="84" x2="25" y2="97" stroke="rgba(255,255,255,0.16)" stroke-width="1.1" />
          <!-- Period Shoes with Rim Highlights -->
          <path d="M18,103 Q20,100 30,101 L31,108 L17,108 Q16,105 18,103 Z" fill="#1b1726" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
          <path d="M34,101 Q44,100 47,104 Q48,108 45,108 L34,108 Z" fill="#14111d" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
          <line x1="19" y1="106" x2="29" y2="106" stroke="rgba(255,255,255,0.22)" stroke-width="1.1" />

          <!-- Back Arm (slightly bent elbow) -->
          <path d="M17,46 Q10,55 12,68 L18,68 Q17,58 20,51 Z" fill="${shirtShade}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <circle cx="15" cy="70" r="3.6" fill="${skinShade}" stroke="${INK}" stroke-width="1.8" />

          <!-- Layered Torso with 3-tone Cel Shading -->
          <path d="M17,45 Q32,41 47,45 L45,80 Q32,82 19,80 Z" fill="${shirt}" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" />
          <path d="M35,44 L47,45 L45,80 Q39,81 35,81 Z" fill="${shirtShade}" opacity="0.88" />
          <path d="M19,46 Q25,44 28,45 L24,62 Q20,58 19,46 Z" fill="${resolvedLight}" />
          ${vest ? `<path d="M23,45 L32,57 L41,45 L42,78 L22,78 Z" fill="${vest}" stroke="${INK}" stroke-width="1.5" stroke-linejoin="round" />` : ''}
          <!-- Collar & Lapels -->
          <path d="M25,44 L32,53 L39,44" fill="#f4f1de" stroke="${INK}" stroke-width="1.4" stroke-linejoin="round" />
          <path d="M22,45 L27,59 M42,45 L37,59" fill="none" stroke="${INK}" stroke-width="1.1" stroke-linecap="round" />
          ${tieColor ? `<polygon points="30.5,51 33.5,51 34.5,68 32,71 29.5,68" fill="${tieColor}" stroke="${INK}" stroke-width="1.2" />` : ''}
          ${bowtie ? `<polygon points="27,48 32,51 27,54" fill="#b91c1c" stroke="${INK}" stroke-width="1.2" /><polygon points="37,48 32,51 37,54" fill="#b91c1c" stroke="${INK}" stroke-width="1.2" /><circle cx="32" cy="51" r="1.6" fill="#f5b82e" />` : ''}
          ${apron ? `<path d="M21,54 L43,54 L44,82 L20,82 Z" fill="${apronColor}" stroke="${INK}" stroke-width="1.8" stroke-linejoin="round" /><line x1="23" y1="46" x2="24" y2="54" stroke="${apronColor}" stroke-width="2" /><line x1="41" y1="46" x2="40" y2="54" stroke="${apronColor}" stroke-width="2" />` : ''}
          ${badge ? `<circle cx="24" cy="57" r="3.8" fill="#f5b82e" stroke="${INK}" stroke-width="1.4" /><circle cx="24" cy="57" r="1.3" fill="#fff" />` : ''}
          ${carnation ? `<circle cx="39" cy="55" r="3.8" fill="#e63946" stroke="${INK}" stroke-width="1.3" /><circle cx="39" cy="55" r="1.4" fill="#ffb703" />` : ''}

          <!-- Front Arm + Props -->
          <path d="M46,46 Q53,55 50,69 L44,68 Q46,58 43,52 Z" fill="${shirt}" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <circle cx="47" cy="70" r="3.6" fill="${skin}" stroke="${INK}" stroke-width="1.8" />
          ${clipboard ? `<rect x="44" y="61" width="13" height="17" rx="2" fill="#f4f1de" stroke="${INK}" stroke-width="1.8" /><line x1="47" y1="66" x2="54" y2="66" stroke="${INK}" stroke-width="1.1" /><line x1="47" y1="70" x2="54" y2="70" stroke="${INK}" stroke-width="1.1" />` : ''}
          ${wrench ? `<path d="M47,69 L55,58" stroke="#adb5bd" stroke-width="3" stroke-linecap="round" /><circle cx="56" cy="57" r="2.8" fill="none" stroke="${INK}" stroke-width="1.5" />` : ''}

          <!-- Neck & Contoured DOTT Head -->
          <rect x="28" y="37" width="8" height="8" rx="2" fill="${skinShade}" stroke="${INK}" stroke-width="1.8" />
          <path d="M18,23 Q18,10 32,10 Q46,10 46,24 Q46,37 33,39 Q20,38 18,23 Z" fill="${skin}" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" />
          <path d="M35,11 Q45,13 45,25 Q45,36 34,38 Q39,30 35,11 Z" fill="${skinShade}" opacity="0.55" />
          <!-- Ear -->
          <path d="M17,23 Q14,25 17,29" fill="${skin}" stroke="${INK}" stroke-width="1.9" stroke-linecap="round" />
          <!-- Expressive Sclera + Tracking Pupils + Blink Lids -->
          <g class="char-eye-open">
            <ellipse cx="27" cy="24" rx="3.4" ry="3.8" fill="#ffffff" stroke="${INK}" stroke-width="1.4" />
            <ellipse cx="38" cy="24" rx="3.4" ry="3.8" fill="#ffffff" stroke="${INK}" stroke-width="1.4" />
            <circle cx="${(27.3 + eyeShift).toFixed(1)}" cy="24.2" r="1.55" fill="${INK}" />
            <circle cx="${(38.3 + eyeShift).toFixed(1)}" cy="24.2" r="1.55" fill="${INK}" />
            <circle cx="${(27.8 + eyeShift).toFixed(1)}" cy="23.4" r="0.55" fill="#fff" />
            <circle cx="${(38.8 + eyeShift).toFixed(1)}" cy="23.4" r="0.55" fill="#fff" />
          </g>
          <g class="char-eye-blink">
            <path d="M23.5,24.5 Q27,26.5 30.5,24.5" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
            <path d="M34.5,24.5 Q38,26.5 41.5,24.5" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
          </g>
          ${browMarkup}
          ${glasses ? `<circle cx="27" cy="24" r="4.6" fill="none" stroke="#f5b82e" stroke-width="1.4" /><circle cx="38" cy="24" r="4.6" fill="none" stroke="#f5b82e" stroke-width="1.4" /><line x1="31.6" y1="24" x2="33.4" y2="24" stroke="#f5b82e" stroke-width="1.3" />` : ''}
          ${loupe ? `<circle cx="38.5" cy="23.5" r="4.8" fill="rgba(72,229,194,0.28)" stroke="#d4a017" stroke-width="1.8" /><line x1="43" y1="22" x2="46" y2="20" stroke="#d4a017" stroke-width="1.4" />` : ''}
          <!-- Cartoon Nose -->
          <path d="M32.5,24 L36.5,28.5 L32.5,30" fill="none" stroke="${INK}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
          ${mustache === 'handlebar' ? `<path d="M25,31 Q29,28.5 32.5,31 Q36,28.5 40,31 Q37,33 32.5,31.5 Q28,33 25,31 Z" fill="${hair}" stroke="${INK}" stroke-width="1.2" />` : ''}
          <!-- 3-Frame Lip-Sync Mouth -->
          <g>
            <path class="char-mouth-frame" data-mouth="0" d="${mood === 'cheerful' ? 'M28,33 Q32.5,36 37,32.8' : mood === 'worried' ? 'M28,34.5 Q32.5,32.5 37,34.5' : 'M28.5,33.5 Q32.5,34.8 36.5,33.5'}" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
            <ellipse class="char-mouth-frame" data-mouth="1" cx="32.5" cy="34" rx="3.2" ry="2.2" fill="#7f1d1d" stroke="${INK}" stroke-width="1.6" />
            <path class="char-mouth-frame" data-mouth="2" d="M28,32.5 Q32.5,32 37,32.5 Q36.5,37.2 32.5,37.2 Q28.5,37.2 28,32.5 Z" fill="#6b1414" stroke="${INK}" stroke-width="1.7" />
          </g>
          ${hairMarkup}
          ${hatMarkup}
        </g>
      </g>
    `;

    if (idleImgUrl) {
      const spriteCharId = resolveSpriteCharId(packId, charId);
      const spriteScale = Number(spriteManifest?.scales?.[spriteCharId] ?? spriteManifest?.scales?.[charId] ?? 1);
      const scaleTransform = spriteScale > 1.01
        ? `translate(32, 111) scale(${spriteScale.toFixed(3)}) translate(-32, -111)`
        : '';
      const hasTalkPose = Boolean(talkImgUrl);
      const talkTag = talkImgUrl
        ? `<image class="char-sprite-img" data-pose="talk" href="${esc(talkImgUrl)}" x="0" y="0" width="64" height="115" preserveAspectRatio="xMidYMax meet" onerror="this.style.display='none';this.closest('.char-rig')?.classList.remove('has-talk-pose');" />`
        : '';
      return `
        <g class="char-rig${hasTalkPose ? ' has-talk-pose' : ''}" data-char-id="${esc(charId)}" data-speaker-keys="${keysAttr}" data-active-mouth="0">
          <ellipse cx="32" cy="110" rx="20" ry="5" fill="rgba(26,22,37,0.36)" />
          <g transform="translate(0, ${offsetY}) ${scaleTransform}">
            <g class="char-breathe" style="animation-delay: ${delay}s;">
              <image class="char-sprite-img" data-pose="idle" href="${esc(idleImgUrl)}" x="0" y="0" width="64" height="115" preserveAspectRatio="xMidYMax meet" onerror="this.style.display='none';const rig=this.closest('.char-rig');if(rig){rig.classList.remove('has-talk-pose');const fb=rig.querySelector('.char-svg-fallback');if(fb)fb.style.display='inline';}" />
              ${talkTag}
            </g>
            <g class="char-svg-fallback" style="display:none;">${svgRigHtml}</g>
          </g>
          <rect x="2" y="99" width="60" height="15" rx="4" fill="rgba(20,17,31,0.84)" />
          <text x="32" y="109.5" text-anchor="middle" fill="#f4f1de" font-size="9" font-weight="800">${esc(label)}</text>
        </g>
      `;
    }

    return `
      <g class="char-rig" data-char-id="${esc(charId)}" data-speaker-keys="${keysAttr}" data-active-mouth="0">
        <ellipse cx="32" cy="110" rx="20" ry="5" fill="rgba(26,22,37,0.38)" />
        <g transform="translate(0, ${offsetY})">
          ${svgRigHtml}
        </g>
        <rect x="2" y="96" width="60" height="16" rx="4" fill="rgba(20,17,31,0.84)" />
        <text x="32" y="107" text-anchor="middle" fill="#f4f1de" font-size="9.5" font-weight="800">${esc(label)}</text>
      </g>
    `;
  }

  function getEraNpcArchetypeOpts(ent) {
    const scrEra = Number(packMeta?.screensById?.[state?.screen]?.era || 2026);
    const pal = pack?.city_metadata?.palette_seed || pack?.palette_seed || {};
    const label = ent.label || (ent.name ? ent.name.split(' ')[0] : 'Guide');
    const isActDone = Boolean(getActiveAct()?.completion_flag && evalCondition(getActiveAct().completion_flag));

    if (scrEra >= 2100) {
      return {
        charId: ent.id,
        speakerKeys: `${ent.name || ''}|${label}`,
        shirt: '#0ea5e9', shirtShade: '#0369a1', vest: '#1e293b',
        pants: '#1e293b', pantsShade: '#0f172a',
        hair: '#e0f2fe', skin: '#ffd6a5', skinShade: '#eab676',
        hairStyle: 'swept', badge: true, loupe: true,
        mood: isActDone ? 'cheerful' : 'neutral',
        label,
      };
    }
    if (scrEra < 1900) {
      return {
        charId: ent.id,
        speakerKeys: `${ent.name || ''}|${label}`,
        shirt: '#2b2d42', shirtShade: '#1a1b28', vest: pal.accent_metal || '#8d5524',
        pants: '#1f2937', pantsShade: '#111827',
        hair: '#6b7280', skin: '#ffd6a5', skinShade: '#eab676',
        hatStyle: 'tophat', hatColor: '#1f2937', bowtie: true,
        mood: isActDone ? 'cheerful' : 'determined',
        label,
      };
    }
    if (scrEra < 1945) {
      return {
        charId: ent.id,
        speakerKeys: `${ent.name || ''}|${label}`,
        shirt: pal.masonry_primary || '#6b3e26', shirtShade: pal.masonry_secondary || '#432515',
        vest: '#3a334d', pants: '#2c2538', pantsShade: '#1b1724',
        hair: '#3b2820', skin: '#ffd6a5', skinShade: '#eab676',
        hatStyle: 'fedora', hatColor: '#4a3b32', tieColor: '#f5b82e', clipboard: true,
        mood: isActDone ? 'cheerful' : 'neutral',
        label,
      };
    }
    return {
      charId: ent.id,
      speakerKeys: `${ent.name || ''}|${label}`,
      shirt: '#2b59c3', shirtShade: '#1d3f8f',
      pants: '#262b44', pantsShade: '#1a1e33',
      hair: '#3b2820', skin: '#ffd6a5', skinShade: '#eab676',
      hairStyle: 'bob', badge: true, clipboard: true,
      mood: isActDone ? 'cheerful' : 'worried',
      label,
    };
  }

  function renderDeclarativeEntitySprite(ent) {
    const f = state.flags;
    const pal = pack?.city_metadata?.palette_seed || pack?.palette_seed || {};
    const accent = pal.accent_metal || '#f5b82e';
    const neon = pal.neon_sign || '#48e5c2';
    const masonry = pal.masonry_primary || '#3a404d';
    const actObj = getActiveAct();
    const isActDone = Boolean(actObj?.completion_flag && evalCondition(actObj.completion_flag));

    switch (ent.sprite_kind) {
      case 'chrono_booth':
        return `
          <ellipse cx="44" cy="${ent.h - 4}" rx="38" ry="6" fill="rgba(26,22,37,0.38)" />
          <rect x="6" y="10" width="${ent.w - 12}" height="${ent.h - 18}" rx="10" fill="#2b6cb0" stroke="${INK}" stroke-width="2" />
          <rect x="14" y="20" width="${ent.w - 28}" height="52" rx="6" fill="${neon}" stroke="${INK}" stroke-width="2" />
          <text x="${ent.w / 2}" y="53" text-anchor="middle" font-size="22">⏱️</text>
          <rect x="12" y="82" width="${ent.w - 24}" height="24" rx="4" fill="#171226" stroke="${INK}" stroke-width="2" />
          <text x="${ent.w / 2}" y="98" text-anchor="middle" fill="${accent}" font-size="9.5" font-weight="900">WARP ERA</text>
        `;
      case 'npc':
        return renderCharacterSprite(getEraNpcArchetypeOpts(ent));
      case 'pickup':
        return `
          <ellipse cx="${ent.w / 2}" cy="${ent.h - 4}" rx="${ent.w / 2 - 4}" ry="4.5" fill="rgba(26,22,37,0.34)" />
          <rect x="4" y="4" width="${ent.w - 8}" height="${ent.h - 10}" rx="8" fill="#171226" stroke="${accent}" stroke-width="2" />
          <text x="${ent.w / 2}" y="${ent.h / 2 + 6}" text-anchor="middle" font-size="22">${esc(ent.icon || '✨')}</text>
        `;
      case 'plaque':
        return `
          <rect x="4" y="4" width="${ent.w - 8}" height="${ent.h - 8}" rx="6" fill="#f4f1de" stroke="${accent}" stroke-width="3" />
          <text x="${ent.w / 2}" y="30" text-anchor="middle" fill="${INK}" font-size="10" font-weight="900">${esc(ent.badge_label || 'ARCHIVE')}</text>
          <text x="${ent.w / 2}" y="64" text-anchor="middle" font-size="26">${esc(ent.icon || '📜')}</text>
        `;
      default:
        return `
          <ellipse cx="${ent.w / 2}" cy="${ent.h - 5}" rx="${ent.w / 2 - 8}" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="8" y="8" width="${ent.w - 16}" height="${ent.h - 18}" rx="8" fill="${masonry}" stroke="${isActDone ? '#69db7c' : accent}" stroke-width="2.5" />
          <text x="${ent.w / 2}" y="${ent.h / 2 + 2}" text-anchor="middle" font-size="30">${esc(ent.icon || '🏛️')}</text>
          <rect x="14" y="${ent.h - 34}" width="${ent.w - 28}" height="20" rx="4" fill="#171226" />
          <text x="${ent.w / 2}" y="${ent.h - 20}" text-anchor="middle" fill="${isActDone ? '#69db7c' : neon}" font-size="8.5" font-weight="900">${esc(ent.badge_label || 'ANCHOR')}</text>
        `;
    }
  }

  function renderEntitySprite(ent) {
    const f = state.flags;
    const meta = pack.city_metadata;
    const hub = pack.templates.FOUNDING_EVENT_NODE.historical_payload;
    const invFix = pack.templates.LOCAL_INVENTION_FIX.historical_payload;
    const founder = pack.templates.FOUNDER_RIPPLE_BLOCKER.historical_payload;
    const biz = pack.templates.LONGEST_RUNNING_BIZ_CLUE?.historical_payload;

    if (ent.sprite_kind) {
      return renderDeclarativeEntitySprite(ent);
    }

    switch (ent.id) {
      case 'chrono_booth': {
        const unlocked = f.CHRONO_UNLOCKED;
        const isReturn = state.screen === 'past_hub';
        const boothSvg = `
          <ellipse cx="${ent.w / 2}" cy="${ent.h - 4}" rx="${Math.round(ent.w * 0.38)}" ry="6" fill="rgba(26,22,37,0.38)" />
          <rect x="6" y="10" width="${ent.w - 12}" height="${ent.h - 18}" rx="10" fill="#2b6cb0" stroke="${INK}" stroke-width="2" />
          <rect x="${ent.w - 28}" y="12" width="16" height="${ent.h - 22}" rx="6" fill="#1e4e8c" />
          <rect x="14" y="20" width="${ent.w - 28}" height="52" rx="6" fill="${unlocked ? '#48e5c2' : '#ff595e'}" stroke="${INK}" stroke-width="2" />
          <circle cx="${ent.w / 2}" cy="46" r="16" fill="rgba(26,22,37,0.22)" />
          <text x="${ent.w / 2}" y="53" text-anchor="middle" font-size="22">${unlocked ? '⏱️' : '🔒'}</text>
          <rect x="14" y="82" width="${ent.w - 28}" height="24" rx="4" fill="#171226" stroke="${INK}" stroke-width="2" />
          <text x="${ent.w / 2}" y="98" text-anchor="middle" fill="#f5b82e" font-size="10" font-weight="900">${isReturn ? 'TO ' + meta.eras.present_year : (unlocked ? 'JUMP ' + meta.eras.past_year : 'LOCKED')}</text>
          <rect x="20" y="114" width="${ent.w - 40}" height="10" rx="3" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
        `;
        const statusColor = isReturn ? '#48e5c2' : (unlocked ? '#f5b82e' : '#ff595e');
        const statusLabel = isReturn ? `TO ${meta.eras.present_year}` : (unlocked ? `JUMP ${meta.eras.past_year}` : 'LOCKED');
        const badgeSvg = `
          <rect x="${Math.max(4, Math.round(ent.w / 2 - 34))}" y="${ent.h - 17}" width="68" height="15" rx="4" fill="#171226" stroke="${statusColor}" stroke-width="1.6" />
          <text x="${ent.w / 2}" y="${ent.h - 6.5}" text-anchor="middle" fill="${statusColor}" font-size="8.5" font-weight="900">${esc(statusLabel)}</text>
        `;
        return renderPackPropSprite(ent, 'prop_chrono_booth', boothSvg, badgeSvg);
      }
      case 'tour_guide':
        return renderCharacterSprite({
          charId: 'tour_guide',
          speakerKeys: `${pack.city_metadata?.tour_guide_org || ''}|Tour Guide|Guide`,
          shirt: '#e94f8a', shirtShade: '#b83265', hair: '#4a2c2a', hairStyle: 'bob',
          skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.TIMELINE_RESTORED ? 'cheerful' : 'worried',
          label: 'Guide', badge: true, clipboard: true, tieColor: '#f5b82e',
        });
      case 'mechanic':
        return renderCharacterSprite({
          charId: 'mechanic',
          speakerKeys: `${pack.templates?.LOCAL_INVENTION_FIX?.historical_payload?.mechanic_name || ''}|Mechanic`,
          shirt: '#2b59c3', shirtShade: '#1d3f8f', hair: '#3b2820',
          skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.FLAG_SEATING_FIXED ? 'cheerful' : 'determined',
          label: 'Mechanic', hatStyle: 'workcap', hatColor: '#3a404d', apron: true, apronColor: '#d9d9d9', wrench: true,
        });
      case 'ralph_hay':
        return renderCharacterSprite({
          charId: 'ralph_hay',
          speakerKeys: `${hub.host_npc.name}|Ralph Hay|Civic Chair`,
          shirt: '#5a189a', shirtShade: '#3c096c', vest: '#3c096c',
          pants: '#240046', pantsShade: '#140028',
          hair: '#2d232e', skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.TIMELINE_RESTORED ? 'cheerful' : 'worried',
          label: hub.host_npc.name.split(' ')[0], hatStyle: 'bowler', hatColor: '#3a2d28', bowtie: true, badge: true,
        });
      case 'jim_thorpe':
        return renderCharacterSprite({
          charId: 'jim_thorpe',
          speakerKeys: `${hub.vip_npcs[0].name}|Jim Thorpe|Chief Delegate`,
          shirt: '#9d174d', shirtShade: '#701a3c', vest: '#be185d',
          hair: '#1a1625', hairStyle: 'swept',
          skin: '#e0a96d', skinShade: '#b88248',
          mood: f.FLAG_REFRESHMENTS_DELIVERED ? 'cheerful' : 'determined',
          label: hub.vip_npcs[0].name.split(' ')[0], offsetY: f.FLAG_SEATING_FIXED ? -8 : 0, skewDeg: -1.5,
        });
      case 'george_halas':
        return renderCharacterSprite({
          charId: 'george_halas',
          speakerKeys: `${hub.vip_npcs[1].name}|George Halas|Board Treasurer`,
          shirt: '#1d3557', shirtShade: '#122238', vest: '#2a4a75',
          hair: '#2c221e', skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.FLAG_SEATING_FIXED ? 'cheerful' : 'determined',
          label: hub.vip_npcs[1].name.split(' ')[0], hatStyle: 'fedora', hatColor: '#1d3557', tieColor: '#f5b82e',
          offsetY: f.FLAG_SEATING_FIXED ? -8 : 0,
        });
      case 'parks_worker':
        return renderCharacterSprite({
          charId: 'parks_worker',
          speakerKeys: `${founder.past_trigger_objects?.worker_name || ''}|Parks Worker|Parks`,
          shirt: '#2b9348', shirtShade: '#1d6b33', hair: '#4a3525',
          skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.WORLD_TREE_MOVED ? 'cheerful' : 'neutral',
          label: 'Parks', hatStyle: 'ranger', hatColor: '#c9973b', badge: true,
        });
      case 'kiosk': {
        const kioskSvg = `
          <ellipse cx="69" cy="129" rx="58" ry="6" fill="rgba(26,22,37,0.36)" />
          <rect x="8" y="12" width="122" height="114" rx="8" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
          <rect x="106" y="14" width="22" height="110" rx="4" fill="#d99a16" />
          <rect x="16" y="20" width="106" height="40" rx="5" fill="#171226" stroke="${INK}" stroke-width="2" />
          <text x="69" y="36" text-anchor="middle" fill="#48e5c2" font-size="9.5" font-weight="900">MADE IN ${esc(meta.city_name.toUpperCase())}</text>
          <text x="69" y="51" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">${esc(invFix.local_manufacturer.company_name)}</text>
          <rect x="22" y="68" width="94" height="42" rx="6" fill="#fff3bf" stroke="${INK}" stroke-width="2" />
          <text x="69" y="96" text-anchor="middle" font-size="22">${f.HAS_TOOK_BEARING ? '✅' : '⚙️'}</text>
        `;
        const takenBadge = f.HAS_TOOK_BEARING
          ? `<rect x="${Math.round(ent.w / 2 - 42)}" y="${ent.h - 17}" width="84" height="15" rx="4" fill="#171226" stroke="#69db7c" stroke-width="1.5" />
             <text x="${ent.w / 2}" y="${ent.h - 6.5}" text-anchor="middle" fill="#69db7c" font-size="8.5" font-weight="900">✓ PART TAKEN</text>`
          : '';
        return renderPackPropSprite(ent, 'prop_timken_kiosk', kioskSvg, takenBadge);
      }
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
        const treeSvg = `
          <ellipse cx="${cx}" cy="${ent.h - 5}" rx="56" ry="7" fill="rgba(26,22,37,0.36)" />
          <path d="M${cx - 12},160 Q${cx - 34},178 ${cx - 52},180 M${cx + 12},160 Q${cx + 34},178 ${cx + 52},180" stroke="#5c3a21" stroke-width="7" fill="none" stroke-linecap="round" />
          <rect x="${cx - 14}" y="82" width="28" height="90" rx="4" fill="#6f4518" stroke="${INK}" stroke-width="2" />
          <rect x="${cx + 2}" y="84" width="10" height="86" fill="#523210" />
          <circle cx="${cx}" cy="60" r="46" fill="#2b9348" stroke="${INK}" stroke-width="2" />
          <circle cx="${cx - 32}" cy="84" r="32" fill="#55a630" stroke="${INK}" stroke-width="2" />
          <circle cx="${cx + 32}" cy="84" r="32" fill="#237a3b" stroke="${INK}" stroke-width="2" />
          <rect x="${cx - 46}" y="52" width="92" height="18" rx="5" fill="rgba(20,17,31,0.82)" />
          <text x="${cx}" y="64" text-anchor="middle" fill="#a8f0c6" font-size="9.5" font-weight="900">${f.WORLD_TREE_MOVED ? 'MOVED TREE' : 'CRUSHING ROOTS'}</text>
        `;
        return renderPackPropSprite(ent, 'prop_buckeye_tree', treeSvg);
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
      case 'hupmobile': {
        const hupSvg = `
          <ellipse cx="${Math.round(ent.w / 2)}" cy="${ent.h - 4}" rx="${Math.round(ent.w * 0.42)}" ry="6" fill="rgba(26,22,37,0.36)" />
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
        return renderPackPropSprite(
          ent,
          f.FLAG_SEATING_FIXED ? 'prop_hupmobile_repaired' : 'prop_hupmobile_broken',
          hupSvg,
        );
      }
      case 'diebold_safe': {
        const safeSvg = `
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
        return renderPackPropSprite(
          ent,
          f.FLAG_CHARTER_RETRIEVED ? 'prop_diebold_safe_open' : 'prop_diebold_safe_locked',
          safeSvg,
        );
      }
      case 'shop_rag':
        return `
          <ellipse cx="24" cy="32" rx="20" ry="4" fill="rgba(26,22,37,0.3)" />
          <rect x="4" y="4" width="40" height="26" rx="5" fill="#f4f1de" stroke="${INK}" stroke-width="2" />
          <text x="24" y="22" text-anchor="middle" font-size="16">🧻</text>
        `;
      case 'speakeasy_door': {
        const bartenderUrl = resolveCharSpriteUrl(pack?.pack_id || 'us_oh_canton', 'npc_benders_bartender', 'idle');
        if (bartenderUrl) {
          const bx = Math.round((ent.w - 64) / 2);
          const by = Math.max(0, ent.h - 115);
          return `
            <rect x="10" y="6" width="${ent.w - 20}" height="15" rx="4" fill="#171226" stroke="#f5b82e" stroke-width="1.5" />
            <text x="${Math.round(ent.w / 2)}" y="16.5" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">SPEAKEASY</text>
            <g transform="translate(${bx}, ${by})">
              ${renderCharacterSprite({
                charId: 'npc_benders_bartender',
                speakerKeys: `${biz?.past_gatekeeper?.name || ''}|Speakeasy Bartender|Bartender`,
                shirt: '#f4f1de', shirtShade: '#d6ccc2', vest: '#7f1d1d',
                hair: '#1f2937', skin: '#ffd6a5', skinShade: '#eab676',
                mood: f.FLAG_REFRESHMENTS_DELIVERED ? 'cheerful' : 'neutral',
                label: 'Bartender', apron: true, mustache: 'handlebar',
              })}
            </g>
          `;
        }
        return `
          <ellipse cx="43" cy="170" rx="38" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="6" y="18" width="74" height="150" rx="5" fill="rgba(54,32,19,0.55)" stroke="${INK}" stroke-width="2" />
          <rect x="18" y="44" width="50" height="22" rx="4" fill="#14111f" stroke="#f5b82e" stroke-width="2" />
          <text x="43" y="61" text-anchor="middle" font-size="14">👀</text>
          <circle cx="69" cy="100" r="4.5" fill="#f5b82e" stroke="${INK}" stroke-width="1.5" />
          <rect x="5" y="0" width="76" height="16" rx="4" fill="#171226" stroke="#f5b82e" stroke-width="1.5" />
          <text x="43" y="11" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">SPEAKEASY</text>
        `;
      }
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
      // --- ACT 2 SPRITES ---
      case 'act2_museum_docent':
        return renderCharacterSprite({
          charId: 'act2_museum_docent',
          speakerKeys: 'Hoover Museum Docent|Docent',
          shirt: '#3b82f6', shirtShade: '#1d4ed8', hair: '#4a3525', hairStyle: 'bob',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT2_COMPLETED ? 'cheerful' : 'worried',
          label: 'Docent', badge: true, clipboard: true,
        });
      case 'act2_spangler':
        return renderCharacterSprite({
          charId: 'act2_spangler',
          speakerKeys: 'James Murray Spangler|Spangler',
          shirt: '#6d597a', shirtShade: '#4a3b54', vest: '#4a3b54', hair: '#9ca3af', hairStyle: 'balding',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT2_COMPLETED ? 'cheerful' : 'worried',
          label: 'Spangler', apron: true, glasses: true, mustache: 'handlebar',
        });
      case 'act2_student_nurse':
        return renderCharacterSprite({
          charId: 'act2_student_nurse',
          speakerKeys: 'Aultman Student Nurse|Student Nurse|Nurse',
          shirt: '#4ea8de', shirtShade: '#2d7ab0', hair: '#3d2817', hairStyle: 'bob',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT2_GOT_LINEN_FILTER ? 'cheerful' : 'neutral',
          label: 'Nurse', hatStyle: 'nursecap', hatColor: '#f8f9fa', apron: true,
        });
      case 'act2_stagehand':
        return renderCharacterSprite({
          charId: 'act2_stagehand',
          speakerKeys: 'Palace Theatre Stagehand|Stagehand',
          shirt: '#9b2226', shirtShade: '#6e1619', vest: '#5c1417', hair: '#2b2118',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT2_ORGAN_LIFT_FREED ? 'cheerful' : 'determined',
          label: 'Stagehand', hatStyle: 'newsboy', hatColor: '#1a1625',
        });
      case 'act2_mason':
        return renderCharacterSprite({
          charId: 'act2_mason',
          speakerKeys: 'Monument Master Mason|Master Mason|Mason',
          shirt: '#bc6c25', shirtShade: '#8c4e18', hair: '#3b2c1e',
          skin: '#e0a96d', skinShade: '#b88248', mood: f.ACT2_CART_FIXED ? 'cheerful' : 'determined',
          label: 'Mason', hatStyle: 'workcap', hatColor: '#d4a373', apron: true, apronColor: '#d4a373', wrench: true,
        });
      case 'act2_rotunda_ranger':
        return renderCharacterSprite({
          charId: 'act2_rotunda_ranger',
          speakerKeys: 'Monument Park Ranger|Park Ranger|Ranger',
          shirt: '#386641', shirtShade: '#24472b', hair: '#2f2219',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT2_KNOWS_HOOVER_CODE ? 'cheerful' : 'neutral',
          label: 'Ranger', hatStyle: 'ranger', hatColor: '#6a994e', badge: true, tieColor: '#1b4332',
        });
      case 'act2_hoover_display':
        return `
          <ellipse cx="72" cy="127" rx="62" ry="6" fill="rgba(26,22,37,0.36)" />
          <rect x="10" y="10" width="124" height="114" rx="8" fill="${f.ACT2_COMPLETED ? '#1b4332' : '#4a1c40'}" stroke="${INK}" stroke-width="2" />
          <rect x="20" y="20" width="104" height="58" rx="6" fill="#171226" stroke="#f5b82e" stroke-width="2" />
          <text x="72" y="57" text-anchor="middle" font-size="30">${f.ACT2_COMPLETED ? '🧹⚡' : '🪶'}</text>
          <rect x="18" y="86" width="108" height="28" rx="4" fill="#14111f" stroke="${INK}" stroke-width="1.5" />
          <text x="72" y="103" text-anchor="middle" fill="${f.ACT2_COMPLETED ? '#69db7c' : '#f5b82e'}" font-size="9" font-weight="900">${f.ACT2_COMPLETED ? 'MODEL O (1908)' : 'FEATHER DUSTERS'}</text>
        `;
      case 'act2_hoover_archive_safe':
        return `
          <ellipse cx="57" cy="127" rx="50" ry="6" fill="rgba(26,22,37,0.38)" />
          <rect x="8" y="8" width="98" height="116" rx="8" fill="#3a404d" stroke="${INK}" stroke-width="2" />
          <rect x="82" y="10" width="22" height="112" rx="4" fill="#272b35" />
          <rect x="18" y="26" width="74" height="84" rx="4" fill="${f.ACT2_GOT_WIRING_DIAGRAM ? '#14111f' : '#4f5666'}" stroke="${INK}" stroke-width="2" />
          <circle cx="55" cy="68" r="19" fill="${f.ACT2_GOT_WIRING_DIAGRAM ? '#69db7c' : '#f5b82e'}" stroke="${INK}" stroke-width="2" />
          <text x="55" y="74" text-anchor="middle" font-size="16">${f.ACT2_GOT_WIRING_DIAGRAM ? '🔓' : '🔒'}</text>
          <text x="57" y="21" text-anchor="middle" fill="#f4f1de" font-size="8.5" font-weight="900">HOOVER ARCHIVE</text>
        `;
      case 'act2_oil_can':
        return `
          <ellipse cx="23" cy="42" rx="18" ry="4" fill="rgba(26,22,37,0.34)" />
          <rect x="8" y="12" width="30" height="28" rx="6" fill="#e9c46a" stroke="${INK}" stroke-width="2" />
          <text x="23" y="32" text-anchor="middle" font-size="18">🛢️</text>
        `;
      case 'act2_workbench': {
        const benchSvg = `
          <ellipse cx="98" cy="91" rx="86" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="10" y="14" width="176" height="58" rx="6" fill="rgba(111,69,24,0.75)" stroke="${INK}" stroke-width="2" />
          <rect x="20" y="22" width="156" height="24" rx="4" fill="#171226" stroke="#f5b82e" stroke-width="1.5" />
          <text x="98" y="38" text-anchor="middle" fill="${f.ACT2_COMPLETED ? '#69db7c' : '#f5b82e'}" font-size="9.5" font-weight="900">${f.ACT2_COMPLETED ? 'MODEL O COMPLETE!' : 'ASSEMBLY BENCH'}</text>
          <text x="98" y="64" text-anchor="middle" font-size="18">${f.ACT2_COMPLETED ? '✨🧹' : '🔧📐'}</text>
        `;
        if (!f.ACT2_COMPLETED) return benchSvg;
        const vacBadge = `
          <rect x="${Math.max(4, Math.round(ent.w / 2 - 48))}" y="${ent.h - 17}" width="96" height="15" rx="4" fill="#171226" stroke="#69db7c" stroke-width="1.5" />
          <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="#69db7c" font-size="8" font-weight="900">MODEL O COMPLETE!</text>
        `;
        return renderPackPropSprite(ent, 'prop_spangler_vacuum', benchSvg, vacBadge);
      }
      case 'act2_soapbox_shelf':
        return `
          <rect x="4" y="6" width="60" height="44" rx="5" fill="#d97f09" stroke="${INK}" stroke-width="2" />
          <text x="34" y="34" text-anchor="middle" font-size="22">${f.ACT2_GOT_SOAPBOX ? '✅' : '🧰'}</text>
        `;
      case 'act2_broomstick_rack':
        return `
          <ellipse cx="27" cy="108" rx="18" ry="4" fill="rgba(26,22,37,0.34)" />
          <line x1="27" y1="8" x2="27" y2="104" stroke="#deb887" stroke-width="8" stroke-linecap="round" />
          <line x1="27" y1="8" x2="27" y2="104" stroke="${INK}" stroke-width="2" stroke-dasharray="1,0" opacity="0.4" />
          <rect x="7" y="42" width="40" height="18" rx="4" fill="#171226" stroke="#f5b82e" stroke-width="1.5" />
          <text x="27" y="54" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">HANDLE</text>
        `;
      case 'act2_lost_found_bin':
        return `
          <ellipse cx="32" cy="48" rx="26" ry="4" fill="rgba(26,22,37,0.36)" />
          <rect x="6" y="8" width="52" height="38" rx="5" fill="#8f5319" stroke="${INK}" stroke-width="2" />
          <text x="32" y="33" text-anchor="middle" font-size="20">${f.ACT2_GOT_SILVER_DOLLAR ? '📦' : '🪙'}</text>
        `;
      case 'act2_intake_ledger':
        return `
          <rect x="6" y="6" width="52" height="32" rx="4" fill="#f4f1de" stroke="${INK}" stroke-width="2" />
          <text x="32" y="21" text-anchor="middle" fill="${INK}" font-size="8" font-weight="900">$1/DAY</text>
          <text x="32" y="33" text-anchor="middle" fill="${f.ACT2_PAID_AULTMAN ? '#2b9348' : '#c92a42'}" font-size="8" font-weight="900">${f.ACT2_PAID_AULTMAN ? 'PAID ✓' : 'LEDGER'}</text>
        `;
      case 'act2_linen_cabinet':
        return `
          <rect x="6" y="6" width="56" height="76" rx="5" fill="rgba(244,241,222,0.22)" stroke="#f5b82e" stroke-width="2" />
          <text x="34" y="48" text-anchor="middle" font-size="22">🛏️</text>
        `;
      case 'act2_organ_lift': {
        const organSvg = `
          <ellipse cx="70" cy="103" rx="60" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="8" y="14" width="124" height="82" rx="8" fill="#5e3023" stroke="${INK}" stroke-width="2" />
          <rect x="20" y="22" width="100" height="32" rx="4" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
          <text x="70" y="44" text-anchor="middle" font-size="20">🎹</text>
          <rect x="18" y="62" width="104" height="22" rx="4" fill="#171226" />
          <text x="70" y="76" text-anchor="middle" fill="${f.ACT2_ORGAN_LIFT_FREED ? '#69db7c' : '#ff9f1c'}" font-size="8.5" font-weight="900">${f.ACT2_ORGAN_LIFT_FREED ? 'ORGAN FREED!' : 'STUCK ORGAN'}</text>
        `;
        const organColor = f.ACT2_ORGAN_LIFT_FREED ? '#69db7c' : '#ff9f1c';
        const organBadge = `
          <rect x="${Math.round(ent.w / 2 - 42)}" y="${ent.h - 17}" width="84" height="15" rx="4" fill="#171226" stroke="${organColor}" stroke-width="1.5" />
          <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="${organColor}" font-size="8" font-weight="900">${f.ACT2_ORGAN_LIFT_FREED ? 'ORGAN FREED!' : 'STUCK ORGAN'}</text>
        `;
        return renderPackPropSprite(ent, 'prop_kilgen_organ', organSvg, organBadge);
      }
      case 'act2_star_gel':
        return `
          <ellipse cx="26" cy="42" rx="18" ry="4" fill="rgba(26,22,37,0.34)" />
          <rect x="6" y="6" width="40" height="34" rx="6" fill="#2b213a" stroke="#f5b82e" stroke-width="2" />
          <text x="26" y="29" text-anchor="middle" font-size="20">⭐</text>
        `;
      case 'act2_drafting_table':
        return `
          <rect x="4" y="4" width="108" height="88" rx="6" fill="rgba(23,18,38,0.45)" stroke="${f.ACT2_STAR_TEMPLATE_PLACED ? '#69db7c' : '#48e5c2'}" stroke-width="2" />
          <text x="58" y="44" text-anchor="middle" font-size="24">${f.ACT2_STAR_TEMPLATE_PLACED ? '⭐📐' : '📐'}</text>
          <text x="58" y="76" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">${f.ACT2_STAR_TEMPLATE_PLACED ? 'STAR LOCKED!' : 'BLUEPRINTS'}</text>
        `;
      case 'act2_jammed_handcart': {
        const cartSvg = `
          <ellipse cx="69" cy="81" rx="58" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="14" y="14" width="110" height="50" rx="6" fill="#8f5319" stroke="${INK}" stroke-width="2" />
          <circle cx="38" cy="70" r="12" fill="#171226" stroke="${f.ACT2_CART_FIXED ? '#69db7c' : '#ff595e'}" stroke-width="2.5" />
          <circle cx="100" cy="70" r="12" fill="#171226" stroke="#f4f1de" stroke-width="2" />
          <text x="69" y="45" text-anchor="middle" font-size="22">${f.ACT2_CART_FIXED ? '✅' : '⚡📦'}</text>
        `;
        const cartColor = f.ACT2_CART_FIXED ? '#69db7c' : '#ff595e';
        const cartBadge = `
          <rect x="${Math.round(ent.w / 2 - 42)}" y="${ent.h - 17}" width="84" height="15" rx="4" fill="#171226" stroke="${cartColor}" stroke-width="1.5" />
          <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="${cartColor}" font-size="8" font-weight="900">${f.ACT2_CART_FIXED ? 'BEARING FITTED ✓' : 'JAMMED WHEEL'}</text>
        `;
        return renderPackPropSprite(
          ent,
          f.ACT2_CART_FIXED ? 'prop_handcart_repaired' : 'prop_handcart_broken',
          cartSvg,
          cartBadge,
        );
      }
      case 'act2_skylight_beam':
        return `
          <circle cx="68" cy="36" r="32" fill="${f.ACT2_STAR_TEMPLATE_PLACED ? 'rgba(245,184,46,0.38)' : 'rgba(72,229,194,0.16)'}" stroke="#f5b82e" stroke-width="2" stroke-dasharray="6,4" />
          <text x="68" y="42" text-anchor="middle" font-size="22">${f.ACT2_STAR_TEMPLATE_PLACED ? '🌟' : '✨'}</text>
          ${f.ACT2_STAR_TEMPLATE_PLACED ? `
            <polygon points="36,52 100,52 128,312 8,312" fill="rgba(245, 184, 46, 0.22)" />
            <rect x="16" y="72" width="104" height="20" rx="4" fill="rgba(20,17,31,0.9)" stroke="#f5b82e" stroke-width="1.5" />
            <text x="68" y="86" text-anchor="middle" fill="#48e5c2" font-size="9.5" font-weight="900">CODE: 19-08-08</text>
          ` : ''}
        `;
      case 'act2_sarcophagus':
        return `
          <rect x="6" y="6" width="184" height="100" rx="8" fill="rgba(20,17,31,0.12)" stroke="rgba(245,184,46,0.45)" stroke-width="1.5" stroke-dasharray="6,4" />
        `;
      default: {
        if (pack?.pack_id === 'us_oh_canton' && ent.id.startsWith('act3_') && !ent.id.startsWith('act3_exit_')) {
          return renderAct3EntitySprite(ent);
        }
        // Navigation Exit Signs
        const isBack = ent.id.endsWith('plaza') || ent.id.endsWith('hub') || ent.id.endsWith('past_site')
          || ent.id.includes('hoover_2026') || ent.id.includes('zollinger')
          || ent.id.includes('_back_') || ent.id.includes('porch') || ent.id.includes('hotel');
        const fill = isBack ? '#48e5c2' : '#f5b82e';
        const shade = isBack ? '#2bb89a' : '#d99a16';
        const label = ent.id === 'exit_to_present_alley' ? 'ALLEY ➔'
          : ent.id === 'exit_to_present_plaza' ? '⬅ PLAZA'
          : ent.id === 'exit_to_past_alley' ? `${meta.eras.past_year} ALLEY ➔`
          : ent.id === 'act2_exit_to_archive' ? 'ARCHIVE ➔'
          : ent.id === 'act2_exit_to_past_site' ? '⬅ ANCHOR'
          : ent.id === 'act2_exit_to_monument_2026' ? 'ROTUNDA ➔'
          : ent.id === 'act2_exit_to_aultman' ? 'AULTMAN ➔'
          : ent.id === 'act2_exit_to_monument_1907' ? '108 STEPS ➔'
          : ent.id === 'act2_exit_to_zollinger_from_mon' ? '⬅ WORKSHOP'
          : ent.id === 'act2_exit_to_hoover_2026' ? '⬅ HOOVER'
          : ent.id === 'act3_exit_to_hotel_from_hof' ? '⬅ HOTEL'
          : ent.id === 'act3_exit_to_georges_2026_from_hof' ? 'GEORGE\'S ➔'
          : ent.id === 'act3_exit_to_dueber' ? '1925 WATCH ➔'
          : ent.id === 'act3_exit_to_porch' ? '⬅ 1896 PORCH'
          : ent.id === 'act3_exit_to_hof_2026' ? '⬅ 2026 HOF'
          : ent.id === 'act3_exit_to_georges_2026' ? 'GEORGE\'S ➔'
          : ent.id === 'act3_exit_to_hof_1963' ? '1963 HOF ➔'
          : ent.id === 'act3_exit_to_mckinley_hotel' ? '⬅ HOTEL'
          : ent.id === 'act3_exit_to_hof_2026_from_georges' ? '2026 HOF ➔'
          : ent.id === 'act3_exit_to_georges_1963' ? '⬅ GEORGE\'S'
          : ent.id === 'act3_exit_back_2026_hof' ? '⬅ 2026 HOF'
          : '⬅ HUB';
        return `
          <ellipse cx="${ent.w / 2}" cy="${ent.h - 2}" rx="${ent.w / 2 - 8}" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="2" y="2" width="${ent.w - 4}" height="${ent.h - 8}" rx="8" fill="${fill}" stroke="${INK}" stroke-width="2" />
          <rect x="4" y="${ent.h - 14}" width="${ent.w - 8}" height="6" rx="3" fill="${shade}" />
          <text x="${ent.w / 2}" y="${ent.h / 2 + 2}" text-anchor="middle" fill="${INK}" font-size="11" font-weight="900">${esc(label)}</text>
        `;
      }
    }
  }

  function renderAct3EntitySprite(ent) {
    const f = state.flags;
    switch (ent.id) {
      case 'act3_hof_archivist':
        return renderCharacterSprite({
          charId: 'act3_hof_archivist',
          speakerKeys: 'Hall of Fame Dome Archivist|Archivist',
          shirt: '#1d4ed8', shirtShade: '#1e3a8a', hair: '#2b2118', hairStyle: 'bob',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT3_GOT_BID_BRIEFCASE ? 'cheerful' : 'worried',
          label: 'Archivist', badge: true, clipboard: true, glasses: true,
        });
      case 'act3_mckinley_1896':
        return renderCharacterSprite({
          charId: 'act3_mckinley_1896',
          speakerKeys: 'Governor William McKinley|William McKinley|McKinley',
          shirt: '#1f2937', shirtShade: '#111827', vest: '#374151',
          pants: '#111827', pantsShade: '#030712',
          hair: '#9ca3af', skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.ACT3_MCKINLEY_FLOWER ? 'cheerful' : 'determined',
          label: 'McKinley', hatStyle: 'tophat', hatColor: '#111827', bowtie: true, carnation: f.ACT3_MCKINLEY_FLOWER,
        });
      case 'act3_watchmaker':
        return renderCharacterSprite({
          charId: 'act3_watchmaker',
          speakerKeys: 'Dueber-Hampden Master Watchmaker|Master Watchmaker|Watchmaker',
          shirt: '#78350f', shirtShade: '#451a03', vest: '#92400e',
          hair: '#d6d3d1', hairStyle: 'balding',
          skin: '#ffd6a5', skinShade: '#eab676', mood: 'neutral',
          label: 'Watchmaker', apron: true, apronColor: '#d6ccc2', loupe: true, mustache: 'handlebar',
        });
      case 'act3_concierge_desk':
        return renderCharacterSprite({
          charId: 'act3_concierge_desk',
          speakerKeys: 'McKinley Grand Concierge Desk|Concierge',
          shirt: '#7f1d1d', shirtShade: '#450a0a', vest: '#991b1b',
          hair: '#3b2c1e', skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.ACT3_GOT_ENSHRINEMENT_LEDGER ? 'cheerful' : 'neutral',
          label: 'Concierge', hatStyle: 'bellhop', hatColor: '#f5b82e', badge: true, bowtie: true,
        });
      case 'act3_george_lungociu':
        return renderCharacterSprite({
          charId: 'act3_george_lungociu',
          speakerKeys: "George Lungociu|George",
          shirt: '#991b1b', shirtShade: '#7f1d1d', vest: '#450a0a',
          hair: '#1f2937', skin: '#ffd6a5', skinShade: '#eab676',
          mood: f.ACT3_JUKEBOX_PLAYED ? 'cheerful' : 'neutral',
          label: 'George', apron: true, bowtie: true, mustache: 'handlebar',
        });
      case 'act3_arts_bartender':
        return renderCharacterSprite({
          charId: 'act3_arts_bartender',
          speakerKeys: 'Arts District Grill Chef & Host|Arts District Chef|Grill Chef',
          shirt: '#111827', shirtShade: '#030712', hair: '#4a2c2a',
          skin: '#e0a96d', skinShade: '#b88248', mood: 'cheerful',
          label: 'Grill Chef', hatStyle: 'chef', hatColor: '#e94f8a', apron: true,
        });
      case 'act3_curator_1963':
        return renderCharacterSprite({
          charId: 'act3_curator_1963',
          speakerKeys: '1963 Opening Day Historian|Historian',
          shirt: '#2563eb', shirtShade: '#1d4ed8', hair: '#4b5563',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT3_GOT_BID_BRIEFCASE ? 'cheerful' : 'neutral',
          label: 'Historian', badge: true, clipboard: true, glasses: true, tieColor: '#1e293b',
        });
      case 'act3_future_docent':
        return renderCharacterSprite({
          charId: 'act3_future_docent',
          speakerKeys: '2126 Skybridge Chrono-Guide|2126 Skybridge Guide|2126 Guide',
          shirt: '#0ea5e9', shirtShade: '#0369a1', vest: '#171226',
          pants: '#1e293b', pantsShade: '#0f172a',
          hair: '#e0f2fe', hairStyle: 'swept',
          skin: '#ffd6a5', skinShade: '#eab676', mood: f.ACT3_COMPLETED ? 'cheerful' : 'neutral',
          label: '2126 Guide', badge: true, loupe: true,
        });
      case 'act3_carnation_garden': {
        const gardenSvg = `
          <ellipse cx="54" cy="66" rx="46" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="6" y="14" width="96" height="48" rx="8" fill="#2d6a4f" stroke="${INK}" stroke-width="2" />
          <text x="54" y="45" text-anchor="middle" font-size="24">${f.ACT3_GOT_CARNATION ? '🌿' : '🌺🌺'}</text>
        `;
        const gardenBadge = f.ACT3_GOT_CARNATION
          ? `<rect x="${Math.round(ent.w / 2 - 44)}" y="${ent.h - 17}" width="88" height="15" rx="4" fill="#171226" stroke="#69db7c" stroke-width="1.5" />
             <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="#69db7c" font-size="8" font-weight="900">CARNATION PICKED ✓</text>`
          : '';
        return renderPackPropSprite(ent, 'prop_carnation_fence', gardenSvg, gardenBadge);
      }
      case 'act3_bo_bell':
        return `
          <ellipse cx="40" cy="104" rx="32" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="14" y="12" width="52" height="86" rx="8" fill="#8d5524" stroke="${INK}" stroke-width="2" />
          <text x="40" y="54" text-anchor="middle" font-size="30">${f.ACT3_SYNCED_BELL ? '🔔✨' : '🔔'}</text>
          <rect x="8" y="80" width="64" height="18" rx="4" fill="#171226" />
          <text x="40" y="92" text-anchor="middle" fill="${f.ACT3_SYNCED_BELL ? '#69db7c' : '#f5b82e'}" font-size="8" font-weight="900">${f.ACT3_SYNCED_BELL ? 'B&O SYNCED' : '1896 BELL'}</text>
        `;
      case 'act3_watchmaker_bench': {
        const benchSvg = `
          <ellipse cx="81" cy="90" rx="70" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="8" y="12" width="146" height="68" rx="6" fill="#6f4518" stroke="${INK}" stroke-width="2" />
          <text x="81" y="46" text-anchor="middle" font-size="26">${f.ACT3_GOT_CHRONO_GEAR ? '⚙️✅' : '⏱️🔧'}</text>
          <rect x="16" y="56" width="130" height="18" rx="4" fill="#171226" />
          <text x="81" y="68" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">CHRONOMETER BENCH</text>
        `;
        const gearBadge = f.ACT3_GOT_CHRONO_GEAR
          ? `<rect x="${Math.round(ent.w / 2 - 46)}" y="${ent.h - 17}" width="92" height="15" rx="4" fill="#171226" stroke="#69db7c" stroke-width="1.5" />
             <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="#69db7c" font-size="8" font-weight="900">GEAR CALIBRATED ✓</text>`
          : '';
        return renderPackPropSprite(ent, 'prop_watchmaker_bench', benchSvg, gearBadge);
      }
      case 'act3_export_crate':
        return `
          <ellipse cx="59" cy="80" rx="50" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="8" y="8" width="102" height="68" rx="6" fill="#b07d4b" stroke="${INK}" stroke-width="2" />
          <text x="59" y="42" text-anchor="middle" font-size="22">📦</text>
          <text x="59" y="64" text-anchor="middle" fill="#171226" font-size="8" font-weight="900">1925 CRATE</text>
        `;
      case 'act3_concierge_safe':
        return `
          <ellipse cx="54" cy="114" rx="46" ry="5" fill="rgba(26,22,37,0.38)" />
          <rect x="8" y="8" width="92" height="102" rx="8" fill="#3a404d" stroke="#f5b82e" stroke-width="2" />
          <circle cx="54" cy="54" r="22" fill="${f.ACT3_GOT_ENSHRINEMENT_LEDGER ? '#69db7c' : '#f5b82e'}" stroke="${INK}" stroke-width="2" />
          <text x="54" y="60" text-anchor="middle" font-size="18">${f.ACT3_GOT_ENSHRINEMENT_LEDGER ? '📘' : f.ACT3_CONCIERGE_AUTHORIZED ? '🔓' : '🔒'}</text>
          <text x="54" y="98" text-anchor="middle" fill="#f4f1de" font-size="8" font-weight="900">HOTEL VAULT</text>
        `;
      case 'act3_hotel_exhibit':
        return `
          <rect x="8" y="8" width="100" height="106" rx="8" fill="#171226" stroke="#f5b82e" stroke-width="2" />
          <text x="58" y="54" text-anchor="middle" font-size="28">🗝️🏈</text>
          <text x="58" y="92" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">1900s–1986 CASE</text>
        `;
      case 'act3_vintage_coin_bowl':
        return `
          <ellipse cx="27" cy="36" rx="20" ry="5" fill="rgba(26,22,37,0.34)" />
          <rect x="8" y="8" width="38" height="28" rx="6" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
          <text x="27" y="28" text-anchor="middle" font-size="18">🪙</text>
        `;
      case 'act3_classic_jukebox': {
        const jukeboxSvg = `
          <ellipse cx="47" cy="148" rx="40" ry="5" fill="rgba(26,22,37,0.38)" />
          <path d="M12,142 V54 A35,44 0 0,1 82,54 V142 Z" fill="#b91c1c" stroke="#f5b82e" stroke-width="2.5" />
          <circle cx="47" cy="64" r="22" fill="${f.ACT3_JUKEBOX_PLAYED ? '#48e5c2' : '#fde047'}" stroke="${INK}" stroke-width="2" />
          <text x="47" y="71" text-anchor="middle" font-size="20">🎵</text>
          <rect x="18" y="102" width="58" height="22" rx="4" fill="#171226" />
          <text x="47" y="116" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">${f.ACT3_JUKEBOX_PLAYED ? 'PLAYED ✓' : 'JUKEBOX'}</text>
        `;
        const jbBadge = f.ACT3_JUKEBOX_PLAYED
          ? `<rect x="${Math.round(ent.w / 2 - 28)}" y="${ent.h - 17}" width="56" height="15" rx="4" fill="#171226" stroke="#48e5c2" stroke-width="1.5" />
             <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="#48e5c2" font-size="8" font-weight="900">PLAYED ✓</text>`
          : '';
        return renderPackPropSprite(ent, 'prop_georges_jukebox', jukeboxSvg, jbBadge);
      }
      case 'act3_celebration_table':
        return `
          <ellipse cx="70" cy="88" rx="60" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="12" y="22" width="116" height="58" rx="8" fill="#8d1b3d" stroke="#f5b82e" stroke-width="2" />
          <text x="70" y="54" text-anchor="middle" font-size="22">${f.ACT3_GOT_VIP_KEY ? '🍔🥳' : '🍽️🗝️'}</text>
          <text x="70" y="74" text-anchor="middle" fill="#f4f1de" font-size="8" font-weight="900">UMSTATTD TABLE</text>
        `;
      case 'act3_burger_board':
        return `
          <rect x="6" y="6" width="176" height="100" rx="8" fill="#171226" stroke="#e94f8a" stroke-width="2.5" />
          <text x="94" y="34" text-anchor="middle" fill="#48e5c2" font-size="10" font-weight="900">BURGER OF THE MONTH</text>
          <text x="94" y="68" text-anchor="middle" font-size="26">🍔🎨</text>
          <text x="94" y="92" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">${f.ACT3_GOT_BURGER_VOUCHER ? 'VOUCHER CLAIMED ✓' : '229 CLEVELAND NW'}</text>
        `;
      case 'act3_charter_podium':
        return `
          <ellipse cx="76" cy="114" rx="64" ry="5" fill="rgba(26,22,37,0.36)" />
          <rect x="12" y="12" width="128" height="98" rx="8" fill="#1e3a8a" stroke="#f5b82e" stroke-width="2" />
          <text x="76" y="56" text-anchor="middle" font-size="26">${f.ACT3_CHARTER_LOCKED ? '📘🏈' : '🎙️'}</text>
          <rect x="18" y="78" width="116" height="22" rx="4" fill="#171226" />
          <text x="76" y="92" text-anchor="middle" fill="${f.ACT3_CHARTER_LOCKED ? '#69db7c' : '#f5b82e'}" font-size="8" font-weight="900">${f.ACT3_CHARTER_LOCKED ? '17 CHARTER LOCKED!' : '1963 PODIUM'}</text>
        `;
      case 'act3_timken_bid_booth':
        return `
          <ellipse cx="78" cy="130" rx="66" ry="5" fill="rgba(26,22,37,0.38)" />
          <rect x="10" y="10" width="136" height="114" rx="8" fill="#7c2d12" stroke="#f5b82e" stroke-width="2.5" />
          <text x="78" y="60" text-anchor="middle" font-size="28">${f.ACT3_GOT_BID_BRIEFCASE ? '💼✓' : f.ACT3_BID_BOOTH_OPEN ? '🔓' : '🔒'}</text>
          <rect x="16" y="88" width="124" height="24" rx="4" fill="#171226" />
          <text x="78" y="103" text-anchor="middle" fill="#f5b82e" font-size="8" font-weight="900">1961 TIMKEN BID</text>
        `;
      case 'act3_bronze_bust_row': {
        const clear = f.ACT3_GOT_BID_BRIEFCASE;
        const bustSvg = `
          <rect x="6" y="8" width="224" height="136" rx="10" fill="${clear ? '#1e293b' : '#2e1065'}" stroke="${clear ? '#f5b82e' : '#48e5c2'}" stroke-width="2.5" />
          <text x="118" y="58" text-anchor="middle" font-size="30">${clear ? '🏆 🗿 🗿 🏈' : '⚡ 📡 🗿 ⚡'}</text>
          <rect x="18" y="92" width="200" height="34" rx="6" fill="#14111f" />
          <text x="118" y="113" text-anchor="middle" fill="${clear ? '#69db7c' : '#e94f8a'}" font-size="9.5" font-weight="900">${clear ? '17 CHARTER BUSTS CRYSTAL CLEAR' : 'TEMPORAL STATIC SCRAMBLE'}</text>
        `;
        const bustBadge = `
          <rect x="${Math.max(2, Math.round(ent.w / 2 - 46))}" y="${ent.h - 17}" width="92" height="15" rx="4" fill="#14111f" stroke="${clear ? '#69db7c' : '#48e5c2'}" stroke-width="1.5" />
          <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="${clear ? '#69db7c' : '#e94f8a'}" font-size="7.5" font-weight="900">${clear ? '17 BUSTS RESTORED' : 'STATIC SCRAMBLE'}</text>
        `;
        return renderPackPropSprite(
          ent,
          clear ? 'prop_hof_bust_restored' : 'prop_hof_bust_glitched',
          bustSvg,
          bustBadge,
        );
      }
      case 'act3_chrono_pedestal': {
        const pedestalSvg = `
          <ellipse cx="77" cy="126" rx="66" ry="5" fill="rgba(26,22,37,0.4)" />
          <rect x="14" y="18" width="126" height="100" rx="10" fill="#1e293b" stroke="#48e5c2" stroke-width="2.5" />
          <text x="77" y="64" text-anchor="middle" font-size="28">${f.ACT3_COMPLETED ? '🏆⏱️🌟' : '🎖️ ➕ 💼'}</text>
          <rect x="20" y="86" width="114" height="22" rx="4" fill="#171226" />
          <text x="77" y="100" text-anchor="middle" fill="#48e5c2" font-size="8" font-weight="900">${f.ACT3_COMPLETED ? 'TRIPLE CROWN SYNCED' : 'CHRONO-PEDESTAL'}</text>
        `;
        const pedBadge = `
          <rect x="${Math.max(4, Math.round(ent.w / 2 - 50))}" y="${ent.h - 17}" width="100" height="15" rx="4" fill="#171226" stroke="${f.ACT3_COMPLETED ? '#69db7c' : '#48e5c2'}" stroke-width="1.5" />
          <text x="${Math.round(ent.w / 2)}" y="${ent.h - 6.5}" text-anchor="middle" fill="${f.ACT3_COMPLETED ? '#69db7c' : '#48e5c2'}" font-size="7.5" font-weight="900">${f.ACT3_COMPLETED ? 'TRIPLE CROWN SYNCED' : 'CHRONO-PEDESTAL'}</text>
        `;
        const rendered = renderPackPropSprite(ent, 'prop_chrono_pedestal', pedestalSvg, pedBadge);
        return `<g class="holo-pedestal-wrap">${rendered}</g>`;
      }
      default:
        return '';
    }
  }

  function renderSamPoseMarkup(frame) {
    const packId = pack?.pack_id || 'us_oh_canton';
    const spritePose = frame === 'idle' ? 'idle' : frame.replace('-', '_');
    const spriteUrl = resolveCharSpriteUrl(packId, 'sam', spritePose);

    const bob = frame === 'walk-2' || frame === 'walk-4' ? -1.8 : frame === 'walk-1' || frame === 'walk-3' ? -0.6 : 0;
    const leftLeg = frame === 'walk-1' ? 'rotate(-18 25 80)' : frame === 'walk-2' ? 'rotate(-5 25 80)' : frame === 'walk-3' ? 'rotate(16 25 80)' : frame === 'walk-4' ? 'rotate(6 25 80)' : '';
    const rightLeg = frame === 'walk-1' ? 'rotate(16 38 80)' : frame === 'walk-2' ? 'rotate(6 38 80)' : frame === 'walk-3' ? 'rotate(-18 38 80)' : frame === 'walk-4' ? 'rotate(-5 38 80)' : '';
    const leftArm = frame === 'walk-1' ? 'rotate(18 17 50)' : frame === 'walk-2' ? 'rotate(5 17 50)' : frame === 'walk-3' ? 'rotate(-16 17 50)' : frame === 'walk-4' ? 'rotate(-5 17 50)' : '';
    const rightArm = frame === 'walk-1' ? 'rotate(-18 46 50)' : frame === 'walk-2' ? 'rotate(-5 46 50)' : frame === 'walk-3' ? 'rotate(16 46 50)' : frame === 'walk-4' ? 'rotate(5 46 50)' : '';

    const samSvgRig = `
      <g class="char-breathe" style="animation-delay: 0s;">
        <g transform="translate(0, ${bob}) skewX(${frame === 'idle' ? -2 : -3})">
          <!-- Leather Satchel -->
          <path d="M10,56 Q10,52 14,52 L22,52 L22,74 Q14,76 10,73 Z" fill="#8f5319" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <line x1="12" y1="60" x2="21" y2="60" stroke="#f5b82e" stroke-width="1.4" />
          <!-- Legs + Hi-Top Sneakers -->
          <g transform="${leftLeg}">
            <path d="M22,78 L21,100 L29,100 L30,78 Z" fill="#2b3a67" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
            <path d="M18,100 Q24,98 31,100 L32,107 L17,107 Z" fill="#f4f1de" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
            <line x1="18" y1="105" x2="31" y2="105" stroke="#e94f8a" stroke-width="1.5" />
          </g>
          <g transform="${rightLeg}">
            <path d="M34,78 L35,100 L43,100 L42,78 Z" fill="#1e294a" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
            <path d="M33,100 Q41,98 46,102 L47,107 L33,107 Z" fill="#e94f8a" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
            <line x1="34" y1="105" x2="46" y2="105" stroke="#f4f1de" stroke-width="1.5" />
          </g>
          <!-- Back Arm -->
          <g transform="${leftArm}">
            <path d="M17,46 Q10,55 12,67 L18,67 Q17,57 20,51 Z" fill="#2aa88c" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
            <circle cx="15" cy="69" r="3.4" fill="#eab676" stroke="${INK}" stroke-width="1.8" />
          </g>
          <!-- Adventure Jacket Torso (3-tone cel shaded) -->
          <path d="M17,44 Q32,40 47,44 L45,80 Q32,82 19,80 Z" fill="#48e5c2" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" />
          <path d="M35,43 L47,44 L45,80 Q39,81 35,81 Z" fill="#2bb89a" />
          <path d="M19,45 Q24,43 27,44 L23,60 Z" fill="rgba(255,255,255,0.28)" />
          <!-- Popped Collar + Cream Tee + Satchel Strap -->
          <polygon points="26,44 38,44 35,79 29,79" fill="#171226" stroke="${INK}" stroke-width="1.1" />
          <line x1="21" y1="45" x2="39" y2="79" stroke="#6f4518" stroke-width="3" stroke-linecap="round" />
          <!-- Front Arm + Glowing Chrono-Watch -->
          <g transform="${rightArm}">
            <path d="M46,46 Q53,55 50,67 L44,67 Q46,57 43,51 Z" fill="#48e5c2" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
            <rect x="44" y="61" width="7.5" height="5" rx="1.5" fill="#f5b82e" stroke="${INK}" stroke-width="1.5" />
            <circle cx="47.8" cy="63.5" r="1.4" fill="#48e5c2" />
            <circle cx="47" cy="69" r="3.5" fill="#ffd6a5" stroke="${INK}" stroke-width="1.8" />
          </g>
          <!-- Neck & Contoured Head -->
          <rect x="28" y="36" width="8" height="8" rx="2" fill="#eab676" stroke="${INK}" stroke-width="1.8" />
          <path d="M18,23 Q18,10 32,10 Q46,10 46,24 Q46,36 33,38 Q20,37 18,23 Z" fill="#ffd6a5" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" />
          <path d="M17,23 Q14,25 17,28" fill="#ffd6a5" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
          <!-- Expressive Eyes + Blink -->
          <g class="char-eye-open">
            <ellipse cx="28" cy="24.5" rx="3.2" ry="3.7" fill="#ffffff" stroke="${INK}" stroke-width="1.4" />
            <ellipse cx="38" cy="24.5" rx="3.2" ry="3.7" fill="#ffffff" stroke="${INK}" stroke-width="1.4" />
            <circle cx="29" cy="24.5" r="1.5" fill="${INK}" />
            <circle cx="39" cy="24.5" r="1.5" fill="${INK}" />
            <circle cx="29.5" cy="23.6" r="0.55" fill="#fff" />
            <circle cx="39.5" cy="23.6" r="0.55" fill="#fff" />
          </g>
          <g class="char-eye-blink">
            <path d="M25,25 Q28,26.8 31,25" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
            <path d="M35,25 Q38,26.8 41,25" fill="none" stroke="${INK}" stroke-width="1.8" stroke-linecap="round" />
          </g>
          <path d="M25,19.5 Q28,18 31,19.5 M35,19.5 Q38,18 41,19.5" fill="none" stroke="${INK}" stroke-width="1.5" stroke-linecap="round" />
          <path d="M33.5,24.5 L37,28.5 L33.5,30" fill="none" stroke="${INK}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
          <!-- 3-Frame Lip-Sync Mouth -->
          <g>
            <path class="char-mouth-frame" data-mouth="0" d="M29,33 Q33.5,35.8 38,32.5" fill="none" stroke="${INK}" stroke-width="1.9" stroke-linecap="round" />
            <ellipse class="char-mouth-frame" data-mouth="1" cx="33.5" cy="33.8" rx="3.1" ry="2.1" fill="#7f1d1d" stroke="${INK}" stroke-width="1.6" />
            <path class="char-mouth-frame" data-mouth="2" d="M29,32.3 Q33.5,31.8 38,32.3 Q37.5,36.8 33.5,36.8 Q29.5,36.8 29,32.3 Z" fill="#6b1414" stroke="${INK}" stroke-width="1.7" />
          </g>
          <!-- Swept Chestnut Hair + Cowlick -->
          <path d="M16,22 Q21,5 39,9 Q49,13 47,22 Q36,13 16,22 Z" fill="#5c3317" stroke="${INK}" stroke-width="2.1" stroke-linejoin="round" />
          <path d="M25,7 Q29,3 35,7" fill="none" stroke="#5c3317" stroke-width="2.2" stroke-linecap="round" />
        </g>
      </g>
    `;

    if (spriteUrl) {
      const samTalkUrl = frame === 'idle' ? resolveCharSpriteUrl(packId, 'sam', 'talk') : null;
      const hasTalkPose = Boolean(samTalkUrl);
      const samTalkTag = samTalkUrl
        ? `<image class="char-sprite-img" data-pose="talk" href="${esc(samTalkUrl)}" x="0" y="0" width="64" height="115" preserveAspectRatio="xMidYMax meet" onerror="this.style.display='none';this.closest('.char-rig')?.classList.remove('has-talk-pose');" />`
        : '';
      const imgBody = `
        <image class="char-sprite-img" data-pose="idle" href="${esc(spriteUrl)}" x="0" y="0" width="64" height="115" preserveAspectRatio="xMidYMax meet" onerror="this.style.display='none';const rig=this.closest('.char-rig');if(rig){rig.classList.remove('has-talk-pose');const fb=rig.querySelector('.char-svg-fallback');if(fb)fb.style.display='inline';}" />
        ${samTalkTag}
      `;
      return `
        <g class="char-rig${hasTalkPose ? ' has-talk-pose' : ''}" data-char-id="sam" data-speaker-keys="Sam" data-active-mouth="0">
          <ellipse cx="32" cy="110" rx="20" ry="5.5" fill="rgba(26,22,37,0.4)" />
          ${frame === 'idle' ? `<g class="char-breathe" style="animation-delay: 0s;">${imgBody}</g>` : imgBody}
          <g class="char-svg-fallback" style="display:none;">${samSvgRig}</g>
        </g>
      `;
    }

    return `
      <g class="char-rig" data-char-id="sam" data-speaker-keys="Sam" data-active-mouth="0">
        <ellipse cx="32" cy="110" rx="20" ry="5.5" fill="rgba(26,22,37,0.4)" />
        ${samSvgRig}
      </g>
    `;
  }

  function getWalkBox(screenId = state?.screen) {
    const raw = packMeta?.screensById?.[screenId]?.walk_box;
    if (!raw || typeof raw !== 'object') {
      return { ...DEFAULT_WALK_BOX, polygon: null };
    }
    const minX = Number.isFinite(raw.minX) ? raw.minX : DEFAULT_WALK_BOX.minX;
    const maxX = Number.isFinite(raw.maxX) ? raw.maxX : DEFAULT_WALK_BOX.maxX;
    const minY = Number.isFinite(raw.minY) ? raw.minY : DEFAULT_WALK_BOX.minY;
    const maxY = Number.isFinite(raw.maxY) ? raw.maxY : DEFAULT_WALK_BOX.maxY;
    const polygon = Array.isArray(raw.polygon) && raw.polygon.length >= 3 ? raw.polygon : null;
    return {
      minX: Math.min(minX, maxX),
      maxX: Math.max(minX, maxX),
      minY: Math.min(minY, maxY),
      maxY: Math.max(minY, maxY),
      polygon,
    };
  }

  function pointInPolygon(x, y, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i];
      const [xj, yj] = poly[j];
      const intersect = ((yi > y) !== (yj > y)) && (x < ((xj - xi) * (y - yi)) / ((yj - yi) || 1e-9) + xi);
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function clampToWalkBox(rawX, rawY, walkBox = getWalkBox()) {
    const cx = clamp(rawX, walkBox.minX, walkBox.maxX);
    const cy = clamp(rawY, walkBox.minY, walkBox.maxY);
    if (!walkBox.polygon || pointInPolygon(cx, cy, walkBox.polygon)) {
      return { x: cx, y: cy };
    }
    // Project onto closest point on polygon boundary when outside custom polygon
    let best = { x: cx, y: cy, distSq: Infinity };
    const poly = walkBox.polygon;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [ax, ay] = poly[j];
      const [bx, by] = poly[i];
      const abx = bx - ax;
      const aby = by - ay;
      const lenSq = abx * abx + aby * aby || 1;
      const t = clamp(((cx - ax) * abx + (cy - ay) * aby) / lenSq, 0, 1);
      const px = ax + abx * t;
      const py = ay + aby * t;
      const dSq = (px - cx) * (px - cx) + (py - cy) * (py - cy);
      if (dSq < best.distSq) {
        best = { x: px, y: py, distSq: dSq };
      }
    }
    return { x: best.x, y: best.y };
  }

  function getSamDepthScale(y, walkBox = getWalkBox()) {
    const span = Math.max(1, walkBox.maxY - walkBox.minY);
    const t = clamp((y - walkBox.minY) / span, 0, 1);
    return Number((0.88 + t * 0.18).toFixed(3));
  }

  function clientToStageCoords(clientX, clientY) {
    const svg = dom.sceneSvg;
    if (!svg) return { x: sam.x, y: sam.y };
    if (typeof svg.createSVGPoint === 'function' && typeof svg.getScreenCTM === 'function') {
      const ctm = svg.getScreenCTM();
      if (ctm) {
        const pt = svg.createSVGPoint();
        pt.x = clientX;
        pt.y = clientY;
        const local = pt.matrixTransform(ctm.inverse());
        return { x: local.x, y: local.y };
      }
    }
    const rect = svg.getBoundingClientRect();
    return {
      x: ((clientX - rect.left) / Math.max(1, rect.width)) * 960,
      y: ((clientY - rect.top) / Math.max(1, rect.height)) * 430,
    };
  }

  function showWalkRipple(x, y) {
    const layer = document.getElementById('walk-ripple-layer');
    if (!layer) return;
    if (walkRippleTimer) clearTimeout(walkRippleTimer);
    layer.innerHTML = `
      <g transform="translate(${x.toFixed(1)}, ${y.toFixed(1)})">
        <ellipse class="walk-ripple-outer" cx="0" cy="0" rx="18" ry="6.5" />
        <ellipse class="walk-ripple-inner" cx="0" cy="0" rx="7" ry="2.8" />
      </g>
    `;
    walkRippleTimer = setTimeout(() => {
      const cur = document.getElementById('walk-ripple-layer');
      if (cur) cur.innerHTML = '';
      walkRippleTimer = null;
    }, 540);
  }

  function walkTo(tx, ty, options = {}) {
    const { targetId = null, snapThreshold = 8, snap = false, finalFacingTargetX = null, onArrive = null } = options;
    const faceTarget = finalFacingTargetX ?? tx;
    const finishWalk = () => {
      walkAnim = null;
      sam.x = tx;
      sam.y = ty;
      if (Math.abs(faceTarget - sam.x) >= 2) {
        sam.dir = faceTarget < sam.x ? -1 : 1;
      }
      sam.frame = 'idle';
      updateSamVisual();
      if (onArrive) onArrive();
    };

    const dist = Math.hypot(tx - sam.x, ty - sam.y);
    if (snap || dist < snapThreshold) {
      cancelWalk();
    stopTalkAnimation();
      finishWalk();
      return;
    }

    cancelWalk();
    stopTalkAnimation();
    const startX = sam.x;
    const startY = sam.y;
    const duration = Math.max(60, (dist / WALK_SPEED_PX_PER_SEC) * 1000);
    const startTime = performance.now();
    if (Math.abs(tx - startX) >= 2) {
      sam.dir = tx < startX ? -1 : 1;
    }
    sam.frame = 'walk-1';
    updateSamVisual();

    const step = (now) => {
      const elapsed = now - startTime;
      const t = Math.min(1, elapsed / duration);
      sam.x = startX + (tx - startX) * t;
      sam.y = startY + (ty - startY) * t;
      const walkFrames = ['walk-1', 'walk-2', 'walk-3', 'walk-4'];
      sam.frame = walkFrames[Math.floor(elapsed / WALK_FRAME_INTERVAL_MS) % 4];
      updateSamVisual();

      if (t < 1) {
        walkAnim.rafId = requestAnimationFrame(step);
      } else {
        finishWalk();
      }
    };

    walkAnim = { targetId, tx, ty, rafId: requestAnimationFrame(step) };
  }

  function updateSamVisual() {
    const samEl = document.getElementById('sam-actor');
    if (!samEl) return;
    const scale = getSamDepthScale(sam.y);
    samEl.setAttribute('transform', `translate(${sam.x.toFixed(1)}, ${sam.y.toFixed(1)}) scale(${scale}) translate(-32, -108)`);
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

  function resolvePackPropUrl(packId, propId) {
    if (!packId || !propId || !spriteManifest) return null;
    const props = spriteManifest.props?.[packId];
    if (Array.isArray(props) && props.includes(propId)) {
      return `./assets/packs/${packId}/${propId}.webp`;
    }
    return null;
  }

  function renderPackPropSprite(ent, propId, fallbackSvg, badgeHtml = '') {
    const packId = pack?.pack_id || 'us_oh_canton';
    const propUrl = resolvePackPropUrl(packId, propId);
    if (!propUrl) {
      return fallbackSvg;
    }
    const cx = Math.round(ent.w / 2);
    const cy = Math.max(8, ent.h - 4);
    const rx = Math.max(18, Math.round(ent.w * 0.37));
    return `
      <g data-prop-wrap="${esc(propId)}">
        <ellipse cx="${cx}" cy="${cy}" rx="${rx}" ry="6" fill="rgba(26,22,37,0.34)" />
        <image href="${esc(propUrl)}" x="0" y="0" width="${ent.w}" height="${ent.h}" preserveAspectRatio="xMidYMax meet" onerror="this.style.display='none';const fb=this.closest('[data-prop-wrap]')?.querySelector('.prop-svg-fallback');if(fb)fb.style.display='inline';" />
        ${badgeHtml}
        <g class="prop-svg-fallback" style="display:none;">${fallbackSvg}</g>
      </g>
    `;
  }

  function renderCroquetEmblemSvg(cx, cy, scale = 1) {
    return `
      <g transform="translate(${cx}, ${cy}) scale(${scale})">
        <!-- Silver Wire Croquet Wicket Arch -->
        <path d="M-24,20 L-24,-6 A24,22 0 0,1 24,-6 L24,20" fill="none" stroke="${INK}" stroke-width="6.5" stroke-linecap="round" />
        <path d="M-24,20 L-24,-6 A24,22 0 0,1 24,-6 L24,20" fill="none" stroke="#e2e8f0" stroke-width="3.2" stroke-linecap="round" />
        <!-- Left Crossed Mallet -->
        <g transform="rotate(-38)">
          <rect x="-2.8" y="-26" width="5.6" height="44" rx="2.5" fill="#8f5319" stroke="${INK}" stroke-width="2" />
          <line x1="-1" y1="-22" x2="-1" y2="12" stroke="#e09f5a" stroke-width="1.3" stroke-linecap="round" />
          <rect x="-14" y="14" width="28" height="12" rx="3" fill="#d99a29" stroke="${INK}" stroke-width="2" />
          <rect x="4" y="14" width="10" height="12" rx="2" fill="#9c6615" />
          <rect x="-8" y="15" width="4" height="10" fill="#e63946" />
        </g>
        <!-- Right Crossed Mallet -->
        <g transform="rotate(38)">
          <rect x="-2.8" y="-26" width="5.6" height="44" rx="2.5" fill="#a86220" stroke="${INK}" stroke-width="2" />
          <line x1="-1" y1="-22" x2="-1" y2="12" stroke="#f5c76b" stroke-width="1.3" stroke-linecap="round" />
          <rect x="-14" y="14" width="28" height="12" rx="3" fill="#f5b82e" stroke="${INK}" stroke-width="2" />
          <rect x="4" y="14" width="10" height="12" rx="2" fill="#b37714" />
          <rect x="4" y="15" width="4" height="10" fill="#e63946" />
        </g>
        <!-- Bright Striped Croquet Ball Inside Wicket -->
        <circle cx="0" cy="14" r="10.5" fill="#e63946" stroke="${INK}" stroke-width="2" />
        <path d="M-9.6,12 Q0,16 9.6,12 L9.6,16.5 Q0,20.5 -9.6,16.5 Z" fill="#f4f1de" stroke="${INK}" stroke-width="1.2" />
        <path d="M3,5 A9.5,9.5 0 0,1 6,22 A11,11 0 0,0 3,5 Z" fill="#9b1b30" opacity="0.65" />
        <circle cx="-3.8" cy="9.5" r="2.2" fill="#ffffff" opacity="0.88" />
      </g>
    `;
  }

  function renderHallOfFameDomeGlitch() {
    if (!pack || pack.pack_id !== 'us_oh_canton' || state.screen !== 'present_plaza' || state.flags.TIMELINE_RESTORED) {
      return '';
    }
    const glitchTitle = pack.city_metadata?.threatened_modern_landmark?.glitched_name || 'Pro Croquet Hall of Fame';
    const propUrl = resolvePackPropUrl(pack.pack_id, 'prop_croquet_glitch')
      || (pack.pack_id === 'us_oh_canton' ? './assets/packs/us_oh_canton/prop_croquet_glitch.webp' : null);
    const marqueeSvg = `
      <defs>
        <clipPath id="croquet-marquee-clip">
          <path d="M8,16 L168,8 L162,88 L12,92 Z" />
        </clipPath>
        <pattern id="dome-scan-pat" width="8" height="6" patternUnits="userSpaceOnUse">
          <rect width="8" height="2" fill="rgba(72, 229, 194, 0.18)" />
          <rect y="3" width="8" height="1.5" fill="rgba(245, 184, 46, 0.14)" />
        </pattern>
      </defs>
      <g class="dome-glitch-overlay">
        <!-- Bolted Steel Roof Brackets Clamping Over Skyline Dome -->
        <path d="M44,88 L36,118 L54,118 L60,88 Z" fill="#475569" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
        <path d="M122,86 L128,118 L146,118 L138,86 Z" fill="#334155" stroke="${INK}" stroke-width="2" stroke-linejoin="round" />
        <!-- Solid Opaque DOTT Skewed Marquee Signboard (3-tone cel shaded) -->
        <path d="M4,12 L174,4 L167,92 L8,96 Z" fill="#25183d" stroke="${INK}" stroke-width="2.4" stroke-linejoin="round" />
        <path d="M128,6 L174,4 L167,92 L122,93 Z" fill="#180f2b" />
        <path d="M12,18 L166,11 L160,85 L15,89 Z" fill="#322052" stroke="#48e5c2" stroke-width="1.8" stroke-linejoin="round" />
        <path d="M16,22 L72,19 L42,60 L15,62 Z" fill="rgba(255,255,255,0.08)" />
        <!-- Temporal Scanline Sweep Inside Opaque Frame Only -->
        <g clip-path="url(#croquet-marquee-clip)" class="dome-glitch-scanlines">
          <rect x="6" y="6" width="166" height="88" fill="url(#dome-scan-pat)" />
          <rect x="10" y="24" width="154" height="3" fill="rgba(72, 229, 194, 0.36)" />
          <rect x="12" y="54" width="148" height="2.5" fill="rgba(245, 184, 46, 0.34)" />
        </g>
        <!-- Crossed Wooden Mallets, Wire Wicket & Bright Striped Ball -->
        ${renderCroquetEmblemSvg(89, 44, 0.96)}
        <!-- High-Contrast Opaque Title Ribbon -->
        <path d="M-4,76 L180,73 L176,112 L-1,115 Z" fill="#171226" stroke="${INK}" stroke-width="2.2" stroke-linejoin="round" />
        <path d="M1,80 L175,77 L172,108 L3,111 Z" fill="none" stroke="#f5b82e" stroke-width="1.6" stroke-linejoin="round" />
        <circle cx="8" cy="86" r="2" fill="#f5b82e" />
        <circle cx="168" cy="83" r="2" fill="#f5b82e" />
        <text x="88" y="92" text-anchor="middle" fill="#48e5c2" font-size="11" font-weight="900" letter-spacing="0.4">${esc(glitchTitle.toUpperCase().includes('CROQUET') ? 'PRO CROQUET' : glitchTitle.toUpperCase().slice(0, 18))}</text>
        <text x="88" y="105" text-anchor="middle" fill="#ffe08a" font-size="9.5" font-weight="900" letter-spacing="0.6">HALL OF FAME</text>
        <!-- Corner Temporal Spark Diamonds -->
        <polygon points="10,8 14,12 10,16 6,12" fill="#48e5c2" stroke="${INK}" stroke-width="1.2" />
        <polygon points="172,2 176,6 172,10 168,6" fill="#f5b82e" stroke="${INK}" stroke-width="1.2" />
      </g>
    `;

    if (propUrl) {
      return `
        <g id="dome-glitch-overlay" data-sprite-id="croquet_dome_glitch" transform="translate(597, 22)" pointer-events="none">
          <g class="dome-glitch-overlay">
            <image href="${esc(propUrl)}" x="0" y="0" width="180" height="144" preserveAspectRatio="xMidYMid meet" onerror="this.style.display='none';const fb=this.parentElement?.nextElementSibling;if(fb)fb.style.display='inline';" />
          </g>
          <g style="display:none;">${marqueeSvg}</g>
        </g>
      `;
    }

    return `
      <g id="dome-glitch-overlay" data-sprite-id="croquet_dome_glitch" transform="translate(597, 22)" pointer-events="none">
        ${marqueeSvg}
      </g>
    `;
  }

  function setBgPlateVisible(visible) {
    const show = Boolean(visible);
    if (dom.bgPlateImg) {
      dom.bgPlateImg.classList.toggle('loaded', show);
    }
    if (dom.stageWrapper) {
      dom.stageWrapper.classList.toggle('has-bg-plate', show);
    }
    const backdrop = document.getElementById('layer-0-backdrop');
    if (backdrop) {
      backdrop.style.display = show ? 'none' : '';
    }
  }

  function renderScene() {
    const scr = packMeta.screensById[state.screen];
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

    // Invalidate any in-flight Layer 0 plate callbacks before rebuilding the SVG scene
    const plateUrl = scr.bg_asset ? `./${scr.bg_asset}` : null;
    const loadToken = ++bgPlateLoadToken;
    if (dom.bgPlateImg) {
      dom.bgPlateImg.onload = null;
      dom.bgPlateImg.onerror = null;
      dom.bgPlateImg.dataset.expectedSrc = plateUrl || '';
      dom.bgPlateImg.dataset.loadToken = String(loadToken);
    }

    // Layer 1: Scaled sprites + Walking Sam (with Y-axis floor perspective scaling for NPCs)
    const walkBox = getWalkBox(state.screen);
    const propSpritesHtml = visibleEntities
      .map(ent => {
        const isNpc = ent.sprite_kind === 'npc' || (ent.w === 64 && ent.h === 115);
        if (isNpc) {
          const npcScale = getSamDepthScale(ent.y + 110, walkBox);
          return `<g class="sprite-entity" data-sprite-id="${ent.id}" transform="translate(${ent.x + 32}, ${ent.y + 110}) scale(${npcScale}) translate(-32, -110)">${renderEntitySprite(ent)}</g>`;
        }
        return `<g class="sprite-entity" data-sprite-id="${ent.id}" transform="translate(${ent.x}, ${ent.y})">${renderEntitySprite(ent)}</g>`;
      })
      .join('\n');

    const initialScale = getSamDepthScale(sam.y, walkBox);
    const samHtml = `
      <g id="sam-actor" class="sprite-entity" transform="translate(${sam.x.toFixed(1)}, ${sam.y.toFixed(1)}) scale(${initialScale}) translate(-32, -108)">
        <g class="sam-flip" transform="${sam.dir < 0 ? 'translate(64, 0) scale(-1, 1)' : ''}">
          <g class="sam-frame" data-frame="idle" display="${sam.frame === 'idle' ? 'inline' : 'none'}">${renderSamPoseMarkup('idle')}</g>
          <g class="sam-frame" data-frame="walk-1" display="${sam.frame === 'walk-1' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-1')}</g>
          <g class="sam-frame" data-frame="walk-2" display="${sam.frame === 'walk-2' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-2')}</g>
          <g class="sam-frame" data-frame="walk-3" display="${sam.frame === 'walk-3' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-3')}</g>
          <g class="sam-frame" data-frame="walk-4" display="${sam.frame === 'walk-4' ? 'inline' : 'none'}">${renderSamPoseMarkup('walk-4')}</g>
        </g>
      </g>
    `;

    // Layer 2: Walk-floor catcher + invisible SVG hitbox polygons/rects from exact (x, y, w, h) bounds
    const showCroquetHotspot = pack?.pack_id === 'us_oh_canton' && state.screen === 'present_plaza' && !state.flags.TIMELINE_RESTORED;
    const croquetHotspotName = pack?.city_metadata?.threatened_modern_landmark?.glitched_name || 'Pro Croquet Hall of Fame';
    const hotspotsHtml = [
      ...visibleEntities.map(ent => `<rect class="hotspot" data-id="${ent.id}" data-name="${esc(ent.name)}" x="${ent.x}" y="${ent.y}" width="${ent.w}" height="${ent.h}" rx="6" />`),
      showCroquetHotspot ? `<rect class="hotspot" data-id="croquet_dome_glitch" data-name="${esc(croquetHotspotName)}" x="597" y="22" width="180" height="144" rx="8" />` : '',
    ].filter(Boolean).join('\n');

    dom.sceneSvg.innerHTML = `
      <g id="layer-0-backdrop">${renderBackdrop(state.screen)}</g>
      <g id="layer-1-sprites">
        ${renderHallOfFameDomeGlitch()}
        ${renderPastAlleySapling()}
        <g id="walk-ripple-layer" pointer-events="none"></g>
        ${propSpritesHtml}
        ${samHtml}
      </g>
      <g id="layer-2-hotspots">
        <rect id="walk-floor-catcher" x="0" y="0" width="960" height="430" fill="transparent" />
        ${hotspotsHtml}
      </g>
    `;

    // Layer 0: Sync data-driven bg_asset WebP plate AFTER #layer-0-backdrop is rebuilt in DOM
    if (dom.bgPlateImg && plateUrl) {
      const isCurrentPlateLoad = () => (
        loadToken === bgPlateLoadToken
        && dom.bgPlateImg.dataset.expectedSrc === plateUrl
        && dom.bgPlateImg.dataset.loadToken === String(loadToken)
      );
      dom.bgPlateImg.onload = () => {
        if (!isCurrentPlateLoad()) return;
        setBgPlateVisible(true);
      };
      dom.bgPlateImg.onerror = () => {
        if (!isCurrentPlateLoad()) return;
        setBgPlateVisible(false);
      };
      if (dom.bgPlateImg.getAttribute('src') === plateUrl && dom.bgPlateImg.complete && dom.bgPlateImg.naturalWidth > 0) {
        setBgPlateVisible(true);
      } else {
        setBgPlateVisible(false);
        dom.bgPlateImg.src = plateUrl;
        if (dom.bgPlateImg.complete && dom.bgPlateImg.naturalWidth > 0 && isCurrentPlateLoad()) {
          setBgPlateVisible(true);
        }
      }
    } else {
      setBgPlateVisible(false);
      if (dom.bgPlateImg) {
        dom.bgPlateImg.onload = null;
        dom.bgPlateImg.onerror = null;
        dom.bgPlateImg.removeAttribute('src');
      }
    }

    const walkFloorCatcher = document.getElementById('walk-floor-catcher');
    if (walkFloorCatcher) {
      walkFloorCatcher.addEventListener('click', (ev) => {
        const raw = clientToStageCoords(ev.clientX, ev.clientY);
        const dest = clampToWalkBox(raw.x, raw.y, walkBox);
        const isRepeatClick = walkAnim && walkAnim.targetId === null && Math.hypot(dest.x - walkAnim.tx, dest.y - walkAnim.ty) < 24;
        showWalkRipple(dest.x, dest.y);
        walkTo(dest.x, dest.y, { snap: isRepeatClick, snapThreshold: 8 });
      });
      walkFloorCatcher.addEventListener('dblclick', (ev) => {
        const raw = clientToStageCoords(ev.clientX, ev.clientY);
        const dest = clampToWalkBox(raw.x, raw.y, walkBox);
        showWalkRipple(dest.x, dest.y);
        walkTo(dest.x, dest.y, { snap: true });
      });
    }

    // Bind Layer 2 hotspot listeners + Walking Sam interaction timing
    const entityById = Object.fromEntries(visibleEntities.map(e => [e.id, e]));
    dom.sceneSvg.querySelectorAll('.hotspot').forEach(el => {
      const id = el.dataset.id;
      el.addEventListener('mouseenter', () => {
        updateSentence(el.dataset.name);
      });
      el.addEventListener('mouseleave', () => {
        updateSentence();
      });
      el.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const ent = entityById[id];
        if (!ent) return handleHotspot(id);

        const standDest = clampToWalkBox(ent.standX ?? (ent.x + ent.w / 2), ent.standY ?? 354, walkBox);
        const entCx = ent.x + ent.w / 2;
        const isRepeatHotspotClick = Boolean(walkAnim && walkAnim.targetId === id);

        walkTo(standDest.x, standDest.y, {
          targetId: id,
          snapThreshold: 18,
          snap: isRepeatHotspotClick,
          finalFacingTargetX: entCx,
          onArrive: () => handleHotspot(id),
        });
      });
      el.addEventListener('dblclick', (ev) => {
        ev.stopPropagation();
        const ent = entityById[id];
        if (!ent) return handleHotspot(id);
        const standDest = clampToWalkBox(ent.standX ?? (ent.x + ent.w / 2), ent.standY ?? 354, walkBox);
        const entCx = ent.x + ent.w / 2;
        walkTo(standDest.x, standDest.y, {
          targetId: id,
          snap: true,
          finalFacingTargetX: entCx,
          onArrive: () => handleHotspot(id),
        });
      });
    });
  }

  function giveHint() {
    SFX.click();
    const f = state.flags;
    if (state.currentAct === 'act_3') {
      if (pack?.pack_id !== 'us_oh_canton') {
        if (!f.ACT3_DECODED_COORDS) {
          return say('Hint', `Inspect the Temporal Decoder in ${packMeta.presentYear} first, then jump to each historic era via the Chrono-Booth, Chrono-Dial, or Street Map!`);
        }
        if (!f.ACT3_GOT_SEAL_TOKEN || !f.ACT3_GOT_BID_BRIEFCASE) {
          return say('Hint', 'Collect the Founder Brass Token & Blueprint in the two historic eras and exchange them at their pedestals before jumping to 2126!');
        }
        if (!f.ACT3_COMPLETED) {
          return say('Hint', 'Jump to 2126 and place both Act 3 anchors onto the Tricentennial Chrono-Pedestal!');
        }
        return say('Hint', `Chrono-${pack.city_metadata.city_name} Complete! Open the Real History Notebook to browse all discovered cards.`);
      }
      if (!f.ACT3_GOT_SEAL_TOKEN) {
        return say('Hint', 'Act 3 Branch A: Pick a Fresh Scarlet Carnation at 1896 McKinley Front Porch for William McKinley\'s lapel, grab a Railway Chronometer Gear at 1925 Dueber-Hampden Watch Works, and sync the 1896 B&O Railroad delegation bell!');
      }
      if (!f.ACT3_GOT_ENSHRINEMENT_LEDGER) {
        return say('Hint', 'Act 3 Branch B: Present the Presidential Seal Token at the McKinley Grand Hotel (320 Market Ave S) concierge desk and open the Concierge Brass Vault for the 1963 Charter Enshrinement Guest Ledger!');
      }
      if (!f.ACT3_GOT_VIP_KEY) {
        return say('Hint', 'Act 3 Branch C: Pick up the 1963 Vintage Coin in 1963 George\'s Lounge for the classic jukebox, trade the Vintage Diner Stub in 2026 George\'s Lounge (229 Cleveland Ave NW) for the Burger-of-the-Month Voucher, and trade it back to the 1963 celebration table for Umstattd\'s VIP Booth Brass Key!');
      }
      if (!f.ACT3_GOT_BID_BRIEFCASE) {
        return say('Hint', 'Act 3 Branch D (1963): Jump to 1963 Pro Football Hall of Fame Opening Day—apply the Guest Ledger on the Charter Class Podium and the VIP Booth Brass Key on Timken Co.\'s Bid Booth to recover the 1961 Canton Bid Briefcase!');
      }
      if (!f.ACT3_COMPLETED) {
        return say('Hint', 'Act 3 Finale: Inspect the crystal-clear 2026 Bust Gallery, then jump to 2126 Future Canton and place the Presidential Seal Token & 1961 Canton Bid Briefcase onto the Chrono-Pedestal!');
      }
      return say('Hint', 'Chrono-Canton Complete! Browse all 20 Real History Cards in the History Notebook or revisit any era on the Downtown Street Map!');
    }
    if (state.currentAct === 'act_2') {
      if (pack?.pack_id !== 'us_oh_canton') {
        if (!f.ACT2_KNOWS_HOOVER_CODE) {
          return say('Hint', `Inspect the ${packMeta.presentYear} Archive Plaque first, then jump to the past era via the Chrono-Booth or Chrono-Dial!`);
        }
        if (!f.ACT2_GOT_RELIC_A || !f.ACT2_GOT_LINEN_FILTER) {
          return say('Hint', 'Pick up the Blueprint Relic at the anchor site, walk to the supporting Archive, grab the Brass Archive Wrench, and unlock the Sealed Vault!');
        }
        if (!(f.ACT2_COMPLETED || f.FLAG_ACT2_COMPLETE)) {
          return say('Hint', 'Combine the Blueprint Relic and Archive Seal Key in your inventory, then apply the Restoration Seal at the Restoration Bench!');
        }
        return say('Hint', 'Act 2 Complete! Switch to Act 3 or inspect the Real History Notebook.');
      }
      if (!f.ACT2_GOT_LINEN_FILTER) {
        return say('Hint', 'Act 2 Branch A: Grab the 1890s Silver Dollar from Zollinger\'s lost-and-found bin (or the spare tin tray on the shelf) in 1907, then visit 1907 Aultman Hospital to get the Sterilized Linen Pillowcase Filter!');
      }
      if (!f.ACT2_GOT_MOTOR) {
        return say('Hint', 'Act 2 Branch B: Grab the Machine Oil Can by Zollinger\'s furnace, jump to 1926 Palace Theatre to free the Kilgen Wonder Organ lift for the 1898 Timken Bearing, then fix the jammed handcart at 1907 McKinley Monument!');
      }
      if (!f.ACT2_GOT_WIRING_DIAGRAM) {
        return say('Hint', 'Act 2 Branch C: Pick up the Amber Glass Star Template at 1926 Palace Theatre, place it in Magonigle\'s 1907 blueprints at Monument Hill, jump to 2026 Monument Rotunda for code 19-08-08, then unlock the Hoover Archive Safe!');
      }
      if (!f.ACT2_COMPLETED) {
        return say('Hint', 'Act 2 Branch D: Grab the Tin Soapbox Housing and Broomstick Handle in 1907 Zollinger\'s Basement, then click Spangler\'s Assembly Workbench with all 5 parts!');
      }
      return say('Hint', 'Act 2 Complete! Act 3 preview is unlocked in the Act Selector and Street Map!');
    }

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
    const hasAct2 = Boolean(packMeta?.actsById?.act_2 && !packMeta.actsById.act_2.locked);
    if (hasAct2) {
      return say('Hint', 'Act 1 timeline restored! Click "Start Act 2 ▶" in the banner (or use the Act Selector) to continue, or switch cities via Cities!');
    }
    return say('Hint', 'Timeline restored! Try switching cities via the Cities launcher or top dropdown to explore another city pack!');
  }

  // Interactive Downtown Street Map Modal
  function resolveMapPinTarget(node) {
    const eraKey = String(state.currentEra);
    if (node.era_screens?.[eraKey] && packMeta.screensById[node.era_screens[eraKey]]) {
      return node.era_screens[eraKey];
    }
    const fallbackScreens = Object.values(node.era_screens || {});
    for (const scrId of fallbackScreens) {
      if (packMeta.screensById[scrId]) return scrId;
    }
    return null;
  }

  function showMapTooltip(text) {
    if (!dom.mapTooltip) return;
    if (!text) {
      dom.mapTooltip.style.display = 'none';
      dom.mapTooltip.textContent = '';
      return;
    }
    dom.mapTooltip.textContent = text;
    dom.mapTooltip.style.display = 'block';
  }

  function renderStreetMap() {
    if (!dom.streetMapSvg || !packMeta) return;
    const currentScreenObj = packMeta.screensById[state.screen];
    const currentNodeId = currentScreenObj?.map_node_id || null;

    const isCanton = pack.pack_id === 'us_oh_canton';
    const pal = pack?.city_metadata?.palette_seed || pack?.palette_seed || {};
    const cityName = pack?.city_metadata?.city_name || 'Downtown';
    const routesHtml = !isCanton && packMeta.mapNodes.length > 1
      ? packMeta.mapNodes.slice(1).map((n, idx) => {
          const prev = packMeta.mapNodes[idx];
          return `<line x1="${prev.x}" y1="${prev.y}" x2="${n.x}" y2="${n.y}" stroke="${pal.accent_metal || '#4a3f6e'}" stroke-width="4" stroke-dasharray="6,6" opacity="0.55" />`;
        }).join('')
      : '';
    const baseMap = isCanton ? `
      <rect width="800" height="460" fill="#181328" />
      <!-- Subtle Map Grid -->
      <g stroke="rgba(255,255,255,0.04)" stroke-width="1">
        <line x1="0" y1="115" x2="800" y2="115" /><line x1="0" y1="230" x2="800" y2="230" /><line x1="0" y1="345" x2="800" y2="345" />
        <line x1="200" y1="0" x2="200" y2="460" /><line x1="400" y1="0" x2="400" y2="460" /><line x1="600" y1="0" x2="600" y2="460" />
      </g>
      <!-- Nimishillen Creek -->
      <path d="M740,0 Q715,120 755,235 T730,460" fill="none" stroke="#28588f" stroke-width="18" opacity="0.55" />
      <!-- Hall of Fame Hill & Monument Hill Contours -->
      <ellipse cx="145" cy="76" rx="108" ry="52" fill="#23322c" stroke="#3c5e4b" stroke-width="2" />
      <ellipse cx="175" cy="175" rx="95" ry="50" fill="#23382c" stroke="#477057" stroke-width="2" />
      <!-- Streets: Aultman Corridor, Tuscarawas St, Cleveland Ave NW, Market Ave -->
      <path d="M50,435 L290,265" stroke="#433a61" stroke-width="14" stroke-linecap="round" />
      <path d="M20,265 L780,265" stroke="#352d4f" stroke-width="18" />
      <path d="M372,20 L372,440" stroke="#352d4f" stroke-width="14" />
      <path d="M495,20 L495,440" stroke="#4a3f6e" stroke-width="22" />
      <path d="M405,326 L495,326" stroke="#3c3359" stroke-width="12" />
      <!-- Street & Hill Labels -->
      <g fill="#9d95ba" font-size="10.5" font-weight="800" letter-spacing="0.8">
        <text x="145" y="42" text-anchor="middle" fill="#7ec9a0">HALL OF FAME HILL</text>
        <text x="175" y="142" text-anchor="middle" fill="#7ec9a0">MONUMENT HILL</text>
        <text x="235" y="254" text-anchor="middle">TUSCARAWAS ST</text>
        <text x="495" y="18" text-anchor="middle" fill="#f5b82e">MARKET AVE</text>
        <text x="364" y="446" text-anchor="end">CLEVELAND AVE NW</text>
        <text x="122" y="424" text-anchor="start">AULTMAN CORRIDOR</text>
      </g>
    ` : `
      <rect width="800" height="460" fill="#181328" />
      <g stroke="rgba(255,255,255,0.05)" stroke-width="1">
        <line x1="0" y1="115" x2="800" y2="115" /><line x1="0" y1="230" x2="800" y2="230" /><line x1="0" y1="345" x2="800" y2="345" />
        <line x1="200" y1="0" x2="200" y2="460" /><line x1="400" y1="0" x2="400" y2="460" /><line x1="600" y1="0" x2="600" y2="460" />
      </g>
      <path d="M24,230 L776,230" stroke="#2f2847" stroke-width="16" />
      <path d="M400,24 L400,436" stroke="#393057" stroke-width="18" />
      ${routesHtml}
      <text x="400" y="26" text-anchor="middle" fill="${pal.neon_sign || '#f5b82e'}" font-size="12" font-weight="900" letter-spacing="1.2">${esc(cityName.toUpperCase())} HISTORICAL MAP</text>
    `;

    const pinsHtml = packMeta.mapNodes.map(node => {
      const isCurrent = node.node_id === currentNodeId;
      const nodeAct = packMeta.acts.find(a => a.act_number === node.act_number);
      const isActLocked = !isActUnlocked(nodeAct);
      const isFlagLocked = Boolean(node.unlock_flag && !evalCondition(node.unlock_flag));
      const isLocked = isActLocked || isFlagLocked;
      const isRestored = !isLocked && Boolean(node.restored_flag && evalCondition(node.restored_flag));
      const isGlitched = !isLocked && !isRestored && Boolean(node.glitch_flag && evalCondition(node.glitch_flag));

      const fill = isLocked ? '#443c5e' : isRestored ? '#2b9348' : isGlitched ? '#e94f8a' : '#3a86ff';
      const stroke = isCurrent ? '#f5b82e' : isGlitched ? '#48e5c2' : '#1A1625';
      const badge = isLocked ? '🔒' : isRestored ? '✓' : isGlitched ? '⚡' : '★';
      const subTag = isLocked ? (isActLocked ? `Act ${node.act_number}` : 'Locked') : '';

      return `
        <g class="map-pin${isLocked ? ' locked' : ''}" data-node-id="${esc(node.node_id)}">
          <circle cx="${node.x}" cy="${node.y}" r="28" fill="transparent" />
          ${isCurrent ? `<circle class="map-pin-ring" cx="${node.x}" cy="${node.y}" r="18" fill="none" stroke="#f5b82e" stroke-width="3" />` : ''}
          <circle cx="${node.x}" cy="${node.y}" r="13" fill="${fill}" stroke="${stroke}" stroke-width="2.5" />
          <text x="${node.x}" y="${node.y + 4.5}" text-anchor="middle" fill="#fff" font-size="11" font-weight="900">${badge}</text>
          <rect x="${node.x - 56}" y="${node.y + 16}" width="112" height="16" rx="4" fill="rgba(16,13,26,0.9)" stroke="rgba(245,184,46,0.35)" stroke-width="1" />
          <text x="${node.x}" y="${node.y + 27}" text-anchor="middle" fill="${isLocked ? '#9e97b8' : '#f4f1de'}" font-size="9" font-weight="800">${esc(node.label.slice(0, 20))}</text>
          ${subTag ? `<text x="${node.x}" y="${node.y - 16}" text-anchor="middle" fill="#f5b82e" font-size="8.5" font-weight="900">${esc(subTag.toUpperCase())}</text>` : ''}
        </g>
      `;
    }).join('\n');

    dom.streetMapSvg.innerHTML = baseMap + pinsHtml;
    showMapTooltip('Tap or hover any landmark pin to inspect or travel.');

    dom.streetMapSvg.querySelectorAll('.map-pin').forEach(el => {
      const nodeId = el.dataset.nodeId;
      const node = packMeta.mapNodes.find(n => n.node_id === nodeId);
      if (!node) return;
      const nodeAct = packMeta.acts.find(a => a.act_number === node.act_number);
      const isActLocked = !isActUnlocked(nodeAct);
      const isFlagLocked = Boolean(node.unlock_flag && !evalCondition(node.unlock_flag));
      const isLocked = isActLocked || isFlagLocked;
      const isRestored = !isLocked && Boolean(node.restored_flag && evalCondition(node.restored_flag));
      const statusLabel = isActLocked
        ? `Coming in Act ${node.act_number}`
        : isFlagLocked
          ? `Locked — Unlock Chrono-Booth (${packMeta.pastYear} artifact) first`
          : isRestored
            ? 'Restored'
            : 'Active / Glitched';

      el.addEventListener('mouseenter', () => {
        showMapTooltip(`${node.label} (${node.district}) — ${statusLabel}. ${node.description || ''}`);
      });
      el.addEventListener('click', () => {
        if (isLocked) {
          SFX.error();
          showMapTooltip(`🔒 ${node.label} (${node.district}) — ${statusLabel}. ${node.description || ''}`);
          return;
        }
        const targetScreen = resolveMapPinTarget(node);
        if (targetScreen) {
          dom.mapModal.classList.remove('open');
          goToScreen(targetScreen);
        }
      });
    });
  }

  function openMapModal() {
    if (!packMeta) return;
    SFX.click();
    closeMobileMenu();
    renderStreetMap();
    dom.mapModal.classList.add('open');
  }

  // Real History Notebook Modal
  function renderHistoryNotebook() {
    if (!dom.historyCardsGrid || !packMeta) return;
    const cards = packMeta.historyCards;
    const unlockedSet = new Set(state.unlockedCards);
    const total = cards.length;
    const discovered = cards.filter(c => unlockedSet.has(c.card_id)).length;

    dom.historyProgressText.textContent = `${discovered} / ${total} Real History Cards Discovered`;
    dom.historyProgressFill.style.width = total > 0 ? `${Math.round((discovered / total) * 100)}%` : '0%';

    const filterDefs = [
      { id: 'all', label: 'All Cards' },
      { id: 'act_1', label: 'Act 1' },
      ...(packMeta.actsById?.act_2 ? [{ id: 'act_2', label: 'Act 2' }] : []),
      ...(packMeta.actsById?.act_3 ? [{ id: 'act_3', label: 'Act 3' }] : []),
      { id: 'pre_1910', label: 'Pre-1910' },
      { id: '1920', label: '1920s' },
      { id: 'modern', label: '1960s+' },
    ];
    dom.historyFilters.innerHTML = '';
    filterDefs.forEach(fd => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'history-filter-btn' + (historyFilter === fd.id ? ' active' : '');
      btn.textContent = fd.label;
      btn.onclick = () => {
        SFX.click();
        historyFilter = fd.id;
        renderHistoryNotebook();
      };
      dom.historyFilters.appendChild(btn);
    });

    const filtered = cards.filter(c => {
      if (historyFilter === 'all') return true;
      if (historyFilter === 'act_1') return c.act_number === 1;
      if (historyFilter === 'act_2') return c.act_number === 2;
      if (historyFilter === 'act_3') return c.act_number === 3;
      if (historyFilter === 'pre_1910') return c.year < 1910;
      if (historyFilter === '1920') return c.year >= 1910 && c.year <= 1930;
      if (historyFilter === 'modern') return c.year > 1930;
      return true;
    });

    if (!filtered.length) {
      dom.historyCardsGrid.innerHTML = '<p style="color:var(--text-muted);font-size:0.86rem;">No history cards match this filter yet.</p>';
      return;
    }

    dom.historyCardsGrid.innerHTML = filtered.map(c => {
      const unlocked = unlockedSet.has(c.card_id);
      if (!unlocked) {
        return `
          <div class="history-card locked">
            <div class="history-card-top">
              <span class="history-year-pill">${c.year}</span>
              <span style="color:var(--text-muted);">Act ${c.act_number} · 🔒 Locked</span>
            </div>
            <div class="history-card-title">??? — Undiscovered Landmark</div>
            <div class="history-card-landmark">Explore ${esc(pack.city_metadata.city_name)} or solve puzzles to unlock this historical card.</div>
          </div>
        `;
      }
      return `
        <div class="history-card">
          <div class="history-card-top">
            <span class="history-year-pill">${c.year}</span>
            <span style="color:var(--accent-green);font-weight:800;">Act ${c.act_number} · ✓ Discovered</span>
          </div>
          <div class="history-card-title">${esc(c.title)}</div>
          <div class="history-card-landmark">${esc(c.landmark)}</div>
          <p class="history-card-summary">${esc(c.summary)}</p>
          <div class="history-card-fact"><strong>Real History:</strong> ${esc(c.fun_fact)}${c.source_url && /^https?:\/\//i.test(c.source_url) ? ` <a href="${esc(c.source_url)}" target="_blank" rel="noopener noreferrer" style="color:var(--accent-cyan);">Source ↗</a>` : ''}</div>
        </div>
      `;
    }).join('\n');
  }

  function openHistoryModal() {
    if (!packMeta) return;
    SFX.click();
    closeMobileMenu();
    evaluateHistoryCards({ skipSave: true });
    state.seenCards = state.unlockedCards.slice();
    saveState();
    updateHistoryBadges();
    renderHistoryNotebook();
    dom.historyModal.classList.add('open');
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

  const CITY_LAUNCHER_META = {
    us_oh_canton: {
      city: 'Canton, Ohio',
      subtitle: 'Flagship 3-Act Adventure (1896–2126) · 18 Hand-Crafted Background Plates',
      themeBadge: 'Flagship Plates · 3 Acts',
    },
    us_oh_cleveland: {
      city: 'Cleveland, Ohio',
      subtitle: 'Lakefront Industry, Cleveland Stadium (1931) & Erieview Skybridge',
      themeBadge: 'Rust Belt Brick · 3 Acts',
    },
    us_oh_columbus: {
      city: 'Columbus, Ohio',
      subtitle: 'Ohio Stadium (1922), Billy Ireland Museum & Capitol Square',
      themeBadge: 'Rust Belt Brick · 3 Acts',
    },
    us_pa_pittsburgh: {
      city: 'Pittsburgh, Pennsylvania',
      subtitle: 'Three Rivers Confluence, Koppers Tower (1929) & Carnegie Museum',
      themeBadge: 'Riverfront · 3 Acts',
    },
    us_oh_marietta: {
      city: 'Marietta, Ohio',
      subtitle: 'Ohio River Confluence, Campus Martius & Steamboat Heritage',
      themeBadge: 'Riverfront · 2 Acts',
    },
    us_oh_north_canton: {
      city: 'North Canton, Ohio',
      subtitle: 'The Hoover Company, Price Park & Historic Main Street',
      themeBadge: 'Rust Belt Brick · 1 Act',
    },
    us_oh_akron: {
      city: 'Akron, Ohio',
      subtitle: 'Goodyear Airdock & Lighter-Than-Air Charter Demo',
      themeBadge: 'Demo Swap · 1 Act',
    },
    us_oh_massillon: {
      city: 'Massillon, Ohio',
      subtitle: "Spring Hill Historic Home, St. Mary's Church & The Independent",
      themeBadge: 'Rust Belt Brick · 1 Act',
    },
    us_oh_alliance: {
      city: 'Alliance, Ohio',
      subtitle: 'Glamorgan Castle, Strand Theater & The Alliance Review',
      themeBadge: 'Rust Belt Brick · 1 Act',
    },
    us_oh_wooster: {
      city: 'Wooster, Ohio',
      subtitle: 'Wayne County Courthouse District, Gertenslager & Daily Record',
      themeBadge: 'Prairie Courthouse · 1 Act',
    },
    us_oh_youngstown: {
      city: 'Youngstown, Ohio',
      subtitle: 'Arms Family Museum, Mahoning County Courthouse & The Vindicator',
      themeBadge: 'Rust Belt Brick · 1 Act',
    },
    us_oh_dayton: {
      city: 'Dayton, Ohio',
      subtitle: 'Victoria Theatre, Deeds Carillon & Dayton Daily News',
      themeBadge: 'Rust Belt Brick · 1 Act',
    },
    us_oh_cincinnati: {
      city: 'Cincinnati, Ohio',
      subtitle: 'Carew Tower, Union Terminal & Cincinnati Business Courier',
      themeBadge: 'Riverfront · 1 Act',
    },
    us_al_birmingham: {
      city: "Birmingham, Alabama",
      subtitle: "Sloss Furnaces, Vulcan Statue & Alabama Theatre",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_ak_juneau: {
      city: "Juneau, Alaska",
      subtitle: "Alaska State Capitol, St. Nicholas Church & Red Dog Saloon",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_az_tucson: {
      city: "Tucson, Arizona",
      subtitle: "Mission San Xavier, Hotel Congress & El Charro Cafe",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_ar_little_rock: {
      city: "Little Rock, Arkansas",
      subtitle: "Arkansas State Capitol, Union Station & Capital Hotel",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_ca_san_francisco: {
      city: "San Francisco, California",
      subtitle: "Golden Gate Bridge, Ferry Building & Tadich Grill",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_co_denver: {
      city: "Denver, Colorado",
      subtitle: "Denver Union Station, State Capitol & Brown Palace",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_ct_hartford: {
      city: "Hartford, Connecticut",
      subtitle: "Connecticut State Capitol, Colt Armory & Travelers Tower",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_de_wilmington: {
      city: "Wilmington, Delaware",
      subtitle: "Grand Opera House, Wilmington Station & Hotel du Pont",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_fl_st_augustine: {
      city: "St. Augustine, Florida",
      subtitle: "Castillo de San Marcos, Flagler College & Lighthouse",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_ga_savannah: {
      city: "Savannah, Georgia",
      subtitle: "Forsyth Park, Cotton Exchange & Pirates' House",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_hi_honolulu: {
      city: "Honolulu, Hawaii",
      subtitle: "Aloha Tower, Iolani Palace & Honolulu Iron Works",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_id_boise: {
      city: "Boise, Idaho",
      subtitle: "Idaho State Capitol, Boise Depot & Idanha Hotel",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_il_chicago: {
      city: "Chicago, Illinois",
      subtitle: "Chicago Water Tower, Wrigley Building & The Berghoff",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_in_indianapolis: {
      city: "Indianapolis, Indiana",
      subtitle: "Monument Circle, Union Station & St. Elmo Steak House",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_ia_des_moines: {
      city: "Des Moines, Iowa",
      subtitle: "Iowa State Capitol, Polk Courthouse & Hotel Fort Des Moines",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_ks_wichita: {
      city: "Wichita, Kansas",
      subtitle: "Orpheum Theatre, Union Station & Coleman Works",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_ky_louisville: {
      city: "Louisville, Kentucky",
      subtitle: "Churchill Downs, Seelbach Hotel & Louisville Slugger",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_la_new_orleans: {
      city: "New Orleans, Louisiana",
      subtitle: "St. Louis Cathedral, Saenger Theatre & Caf\u00e9 du Monde",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_me_portland: {
      city: "Portland, Maine",
      subtitle: "Portland Head Light, City Hall & Old Port Wharves",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_md_baltimore: {
      city: "Baltimore, Maryland",
      subtitle: "Bromo Seltzer Tower, Washington Monument & Lexington Market",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_ma_boston: {
      city: "Boston, Massachusetts",
      subtitle: "Faneuil Hall, Custom House Tower & Union Oyster House",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_mi_detroit: {
      city: "Detroit, Michigan",
      subtitle: "Michigan Central Station, Guardian Building & Highland Park",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_mn_minneapolis: {
      city: "Minneapolis, Minnesota",
      subtitle: "Stone Arch Bridge, Foshay Tower & Mill City",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_ms_vicksburg: {
      city: "Vicksburg, Mississippi",
      subtitle: "Old Courthouse Museum, Biedenharn & River Levee",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_mo_st_louis: {
      city: "St. Louis, Missouri",
      subtitle: "Gateway Arch, Union Station & Crown Candy Kitchen",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_mt_butte: {
      city: "Butte, Montana",
      subtitle: "Copper King Mansion, Mining Headframes & Pekin Noodle",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_ne_omaha: {
      city: "Omaha, Nebraska",
      subtitle: "Omaha Union Station, Old Market & Orpheum Theater",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_nv_reno: {
      city: "Reno, Nevada",
      subtitle: "Reno Arch, Washoe Courthouse & Riverside Hotel",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_nh_portsmouth: {
      city: "Portsmouth, New Hampshire",
      subtitle: "Portsmouth Harbor Light, Music Hall & Market Square",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_nj_paterson: {
      city: "Paterson, New Jersey",
      subtitle: "Paterson Great Falls, Rogers Locomotive & Silk City",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_nm_santa_fe: {
      city: "Santa Fe, New Mexico",
      subtitle: "Palace of the Governors, La Fonda & Santa Fe Plaza",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_ny_buffalo: {
      city: "Buffalo, New York",
      subtitle: "Buffalo City Hall, Central Terminal & Pierce-Arrow",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_nc_asheville: {
      city: "Asheville, North Carolina",
      subtitle: "Basilica of St. Lawrence, Grove Park Inn & Blue Ridge",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_nd_fargo: {
      city: "Fargo, North Dakota",
      subtitle: "Fargo Theatre, Cass Gilbert Depot & Broadway",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_oh_toledo: {
      city: "Toledo, Ohio",
      subtitle: "Toledo Museum of Art, Libbey Glass & Valentine Theatre",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_ok_tulsa: {
      city: "Tulsa, Oklahoma",
      subtitle: "Philtower, Boston Ave Art Deco & Cain's Ballroom",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_or_portland: {
      city: "Portland, Oregon",
      subtitle: "Portland Union Station, White Stag Sign & Huber's",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_pa_philadelphia: {
      city: "Philadelphia, Pennsylvania",
      subtitle: "Independence Hall, Reading Terminal & Baldwin Works",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_ri_providence: {
      city: "Providence, Rhode Island",
      subtitle: "RI State House, Industrial Trust Tower & Brown & Sharpe",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_sc_charleston: {
      city: "Charleston, South Carolina",
      subtitle: "Rainbow Row, U.S. Custom House & Charleston Harbor",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_sd_deadwood: {
      city: "Deadwood, South Dakota",
      subtitle: "Bullock Hotel, Adams Museum & Saloon No. 10",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_tn_memphis: {
      city: "Memphis, Tennessee",
      subtitle: "Peabody Hotel, Beale Street & Arcade Restaurant",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_tx_san_antonio: {
      city: "San Antonio, Texas",
      subtitle: "The Alamo, Majestic Theatre & Menger Hotel",
      themeBadge: "Prairie Courthouse \u00b7 1 Act",
    },
    us_ut_salt_lake_city: {
      city: "Salt Lake City, Utah",
      subtitle: "City & County Building, Utah Capitol & Wasatch Rail",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_vt_burlington: {
      city: "Burlington, Vermont",
      subtitle: "Burlington City Hall, Flynn Theatre & Lake Champlain",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
    us_va_richmond: {
      city: "Richmond, Virginia",
      subtitle: "Virginia State Capitol, Main St Station & Tredegar",
      themeBadge: "Riverfront \u00b7 1 Act",
    },
    us_wa_seattle: {
      city: "Seattle, Washington",
      subtitle: "Pike Place Market, Smith Tower & Pioneer Square",
      themeBadge: "Coastal Harbor \u00b7 1 Act",
    },
    us_wv_wheeling: {
      city: "Wheeling, West Virginia",
      subtitle: "Wheeling Suspension Bridge, Centre Market & Nail City",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_wi_milwaukee: {
      city: "Milwaukee, Wisconsin",
      subtitle: "Milwaukee City Hall, Pabst Theater & Harley-Davidson",
      themeBadge: "Rust Belt Brick \u00b7 1 Act",
    },
    us_wy_cheyenne: {
      city: "Cheyenne, Wyoming",
      subtitle: "Cheyenne Depot, Wyoming Capitol & Union Pacific",
      themeBadge: "Mountain Rail \u00b7 1 Act",
    },
  };

  const ONE_ACT_PACK_IDS = new Set([
    'us_oh_akron',
    'us_oh_north_canton',
    'us_oh_massillon',
    'us_oh_alliance',
    'us_oh_wooster',
    'us_oh_youngstown',
    'us_oh_dayton',
    'us_oh_cincinnati',
    'us_al_birmingham',
    'us_ak_juneau',
    'us_az_tucson',
    'us_ar_little_rock',
    'us_ca_san_francisco',
    'us_co_denver',
    'us_ct_hartford',
    'us_de_wilmington',
    'us_fl_st_augustine',
    'us_ga_savannah',
    'us_hi_honolulu',
    'us_id_boise',
    'us_il_chicago',
    'us_in_indianapolis',
    'us_ia_des_moines',
    'us_ks_wichita',
    'us_ky_louisville',
    'us_la_new_orleans',
    'us_me_portland',
    'us_md_baltimore',
    'us_ma_boston',
    'us_mi_detroit',
    'us_mn_minneapolis',
    'us_ms_vicksburg',
    'us_mo_st_louis',
    'us_mt_butte',
    'us_ne_omaha',
    'us_nv_reno',
    'us_nh_portsmouth',
    'us_nj_paterson',
    'us_nm_santa_fe',
    'us_ny_buffalo',
    'us_nc_asheville',
    'us_nd_fargo',
    'us_oh_toledo',
    'us_ok_tulsa',
    'us_or_portland',
    'us_pa_philadelphia',
    'us_ri_providence',
    'us_sc_charleston',
    'us_sd_deadwood',
    'us_tn_memphis',
    'us_tx_san_antonio',
    'us_ut_salt_lake_city',
    'us_vt_burlington',
    'us_va_richmond',
    'us_wa_seattle',
    'us_wv_wheeling',
    'us_wi_milwaukee',
    'us_wy_cheyenne',
  ]);

  function getCityProgressBadge(packId) {
    try {
      const raw = localStorage.getItem(getSaveKey(packId));
      if (!raw) return 'New Adventure';
      const saved = JSON.parse(raw);
      const flags = saved?.flags || {};
      if (flags.ACT3_COMPLETED) return 'All Acts Complete ✓';
      if (flags.FLAG_ACT2_COMPLETE || flags.ACT2_COMPLETED) {
        return packId === 'us_oh_marietta' ? 'All Acts Complete ✓' : 'Act 2 Restored ✓';
      }
      if (flags.TIMELINE_RESTORED) {
        return ONE_ACT_PACK_IDS.has(packId)
          ? 'All Acts Complete ✓'
          : 'Act 1 Restored ✓';
      }
      return 'In Progress';
    } catch {
      return 'New Adventure';
    }
  }

  function selectCityPack(packEntry) {
    if (!packEntry) return;
    SFX.click();
    if (dom.packSelector) {
      dom.packSelector.value = packEntry.file;
    }
    try {
      const nextUrl = new URL(window.location.href);
      if (packEntry.pack_id === 'us_oh_canton') {
        nextUrl.searchParams.delete('pack');
      } else {
        nextUrl.searchParams.set('pack', packEntry.pack_id);
      }
      window.history.replaceState({}, '', nextUrl.toString());
    } catch {
      // Ignore history errors on file://
    }
    if (dom.cityLauncherModal) {
      dom.cityLauncherModal.classList.remove('open');
    }
    closeMobileMenu();
    loadPackByUrl(`./${packEntry.file}`);
  }

  function renderCityLauncher() {
    if (!dom.cityLauncherGrid) return;
    const featuredOrder = [
      'us_oh_canton',
      'us_oh_cleveland',
      'us_oh_columbus',
      'us_pa_pittsburgh',
      'us_oh_marietta',
      'us_oh_north_canton',
      'us_oh_akron',
      'us_oh_massillon',
      'us_oh_alliance',
      'us_oh_wooster',
      'us_oh_youngstown',
      'us_oh_dayton',
      'us_oh_cincinnati',
      'us_al_birmingham',
      'us_ak_juneau',
      'us_az_tucson',
      'us_ar_little_rock',
      'us_ca_san_francisco',
      'us_co_denver',
      'us_ct_hartford',
      'us_de_wilmington',
      'us_fl_st_augustine',
      'us_ga_savannah',
      'us_hi_honolulu',
      'us_id_boise',
      'us_il_chicago',
      'us_in_indianapolis',
      'us_ia_des_moines',
      'us_ks_wichita',
      'us_ky_louisville',
      'us_la_new_orleans',
      'us_me_portland',
      'us_md_baltimore',
      'us_ma_boston',
      'us_mi_detroit',
      'us_mn_minneapolis',
      'us_ms_vicksburg',
      'us_mo_st_louis',
      'us_mt_butte',
      'us_ne_omaha',
      'us_nv_reno',
      'us_nh_portsmouth',
      'us_nj_paterson',
      'us_nm_santa_fe',
      'us_ny_buffalo',
      'us_nc_asheville',
      'us_nd_fargo',
      'us_oh_toledo',
      'us_ok_tulsa',
      'us_or_portland',
      'us_pa_philadelphia',
      'us_ri_providence',
      'us_sc_charleston',
      'us_sd_deadwood',
      'us_tn_memphis',
      'us_tx_san_antonio',
      'us_ut_salt_lake_city',
      'us_vt_burlington',
      'us_va_richmond',
      'us_wa_seattle',
      'us_wv_wheeling',
      'us_wi_milwaukee',
      'us_wy_cheyenne',
    ];
    const ordered = [...manifestPacks].sort((a, b) => {
      const ia = featuredOrder.indexOf(a.pack_id);
      const ib = featuredOrder.indexOf(b.pack_id);
      if (ia !== -1 && ib !== -1) return ia - ib;
      if (ia !== -1) return -1;
      if (ib !== -1) return 1;
      return a.pack_id.localeCompare(b.pack_id);
    });

    dom.cityLauncherGrid.innerHTML = '';
    ordered.forEach((entry) => {
      const info = CITY_LAUNCHER_META[entry.pack_id] || {
        city: entry.label,
        subtitle: entry.file,
        themeBadge: 'City Pack',
      };
      const isCurrent = pack?.pack_id === entry.pack_id;
      const progressLabel = getCityProgressBadge(entry.pack_id);

      const card = document.createElement('div');
      card.className = `city-card${isCurrent ? ' active' : ''}`;
      card.innerHTML = `
        <div>
          <div class="city-card-head">
            <div class="city-card-title">${esc(info.city)}</div>
          </div>
          <div class="city-card-sub">${esc(info.subtitle)}</div>
        </div>
        <div class="city-card-badges">
          <span class="city-theme-pill">${esc(info.themeBadge)}</span>
          <span class="city-progress-pill">${esc(progressLabel)}</span>
        </div>
        <div class="city-card-actions">
          <button type="button" class="${isCurrent ? '' : 'btn-gold'}">${isCurrent ? 'Playing Now' : 'Launch City ▶'}</button>
        </div>
      `;
      card.querySelector('button').onclick = () => selectCityPack(entry);
      dom.cityLauncherGrid.appendChild(card);
    });
  }

  function openCityLauncher() {
    SFX.click();
    closeMobileMenu();
    renderCityLauncher();
    if (dom.cityLauncherModal) {
      dom.cityLauncherModal.classList.add('open');
    }
  }

  function sanitizeBetaText(val) {
    return String(val || '')
      .replace(/(Bearer\s+)[A-Za-z0-9._-]+/gi, '$1[REDACTED]')
      .replace(/((?:token|password|secret|api_key)\s*[=:]\s*)[^\s&]+/gi, '$1[REDACTED]');
  }

  function recordBetaEvent(type, detail = '') {
    betaEventLog.push({
      ts: new Date().toISOString(),
      type,
      detail: sanitizeBetaText(detail).slice(0, 140),
    });
    if (betaEventLog.length > BETA_LOG_MAX) {
      betaEventLog.shift();
    }
  }

  function buildBetaReportPayload() {
    const unlockedCount = state ? state.unlockedCards.length : 0;
    const totalCards = packMeta ? packMeta.historyCards.length : 0;
    const activeFlags = state
      ? Object.keys(state.flags).filter(k => Boolean(state.flags[k]))
      : [];
    return {
      app: 'Chrono-City Local Beta',
      generated_at: new Date().toISOString(),
      category: dom.betaCategory ? dom.betaCategory.value : 'General Feedback',
      note: sanitizeBetaText(dom.betaNote ? dom.betaNote.value.trim() : ''),
      pack_id: pack?.pack_id || null,
      city: pack?.city_metadata?.city_name || null,
      current_act: state?.currentAct || null,
      current_era: state?.currentEra || null,
      screen: state?.screen || null,
      inventory: state ? [...state.inventory] : [],
      history_cards: `${unlockedCount}/${totalCards}`,
      active_flags: activeFlags,
      viewport: { width: window.innerWidth, height: window.innerHeight },
      recent_events: [...betaEventLog],
    };
  }

  function refreshBetaPreview() {
    if (!dom.betaPreview) return;
    dom.betaPreview.textContent = JSON.stringify(buildBetaReportPayload(), null, 2);
  }

  function openBetaModal() {
    SFX.click();
    closeMobileMenu();
    if (dom.betaStatus) dom.betaStatus.textContent = '';
    refreshBetaPreview();
    if (dom.betaModal) dom.betaModal.classList.add('open');
  }

  async function copyBetaReport() {
    SFX.click();
    const text = JSON.stringify(buildBetaReportPayload(), null, 2);
    let copied = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) {
      copied = false;
    }
    if (!copied && dom.betaModal) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.left = '-9999px';
      dom.betaModal.appendChild(ta);
      ta.select();
      try {
        copied = document.execCommand('copy');
      } catch (_) {
        copied = false;
      }
      dom.betaModal.removeChild(ta);
    }
    if (dom.betaStatus) {
      dom.betaStatus.textContent = copied
        ? 'Sanitized beta report copied to clipboard!'
        : 'Copy blocked by browser; use Export JSON Log instead.';
    }
  }

  function exportBetaJsonLog() {
    SFX.click();
    const payload = buildBetaReportPayload();
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `chrono-city-beta-${payload.pack_id || 'session'}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    if (dom.betaStatus) {
      dom.betaStatus.textContent = `Downloaded ${a.download}`;
    }
  }

  function closeAllModals() {
    [
      dom.cityLauncherModal,
      dom.betaModal,
      dom.mapModal,
      dom.historyModal,
      dom.jsonModal,
      dom.safeModal,
      dom.resetModal,
      dom.victoryModal,
    ].forEach(el => el?.classList.remove('open'));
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

  function updateSeoMetadata(loadedPack) {
    try {
      const meta = loadedPack?.city_metadata || {};
      const city = meta.city_name || 'Canton';
      const stateRegion = meta.state_region || 'Ohio';
      const actTitle = meta.act_title || 'Time-Travel Adventure';
      const packId = loadedPack?.pack_id || 'us_oh_canton';
      const baseOrigin = 'https://canton.jeffhub.net';
      const canonicalUrl = packId === 'us_oh_canton' ? `${baseOrigin}/` : `${baseOrigin}/?pack=${encodeURIComponent(packId)}`;
      const pageTitle = packId === 'us_oh_canton'
        ? 'CHRONO-CITY — Point & Click Time-Travel Adventure (Canton, OH)'
        : `CHRONO-${city.toUpperCase()} — ${actTitle} | CHRONO-CITY`;
      const desc = `${city}, ${stateRegion} — ${actTitle}. ${meta.subtitle || 'Explore verified local history in Chrono-City.'}`;

      document.title = pageTitle;
      const descEl = document.querySelector('meta[name="description"]');
      if (descEl) descEl.setAttribute('content', desc);
      const canonEl = document.getElementById('canonical-link');
      if (canonEl) canonEl.setAttribute('href', canonicalUrl);
      const ogTitle = document.querySelector('meta[property="og:title"]');
      if (ogTitle) ogTitle.setAttribute('content', pageTitle);
      const ogDesc = document.querySelector('meta[property="og:description"]');
      if (ogDesc) ogDesc.setAttribute('content', desc);
      const ogUrl = document.querySelector('meta[property="og:url"]');
      if (ogUrl) ogUrl.setAttribute('content', canonicalUrl);

      const gameLd = document.getElementById('jsonld-videogame');
      if (gameLd) {
        gameLd.textContent = JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'VideoGame',
          name: `CHRONO-${city.toUpperCase()}`,
          url: canonicalUrl,
          description: desc,
          genre: ['Adventure', 'Point and Click', 'Educational'],
          gamePlatform: 'Web Browser',
          applicationCategory: 'Game',
          operatingSystem: 'Any',
          inLanguage: 'en-US',
          playMode: 'SinglePlayer',
          isAccessibleForFree: true,
        });
      }
      const crumbLd = document.getElementById('jsonld-breadcrumb');
      if (crumbLd) {
        crumbLd.textContent = JSON.stringify({
          '@context': 'https://schema.org',
          '@type': 'BreadcrumbList',
          itemListElement: [
            { '@type': 'ListItem', position: 1, name: 'Chrono-City', item: `${baseOrigin}/` },
            { '@type': 'ListItem', position: 2, name: `${city}, ${stateRegion} — ${actTitle}`, item: `${baseOrigin}/?pack=${packId}` },
          ],
        });
      }
    } catch {
      // Ignore SEO DOM update issues in non-browser contexts
    }
  }

  function bootPack(loadedPack, options = {}) {
    pack = loadedPack;
    packMeta = normalizePack(loadedPack);
    updateSeoMetadata(loadedPack);
    recordBetaEvent('boot_pack', `${loadedPack?.pack_id || 'unknown'} (${options.skipLoad ? 'fresh' : 'init'})`);
    previewActId = null;
    bannerDismissed = false;
    historyFilter = 'all';
    cancelWalk();
    stopTalkAnimation();
    sam.screen = null;
    clearHotspotMagnifier();
    closeDialogue();
    closeAllModals();
    const loaded = options.skipLoad
      ? { state: createFreshState(packMeta), restored: false, migrated: false }
      : loadSavedState(loadedPack, packMeta);
    state = loaded.state;
    evaluateHistoryCards({ skipSave: !loaded.migrated });
    if (loaded.migrated) {
      saveState();
    }
    SFX.setEra(state.currentEra < packMeta.presentYear ? 'past' : 'present');
    safeDials = [0, 0, 0];
    dom.corsBanner.classList.remove('show');
    dom.brandTitle.textContent = `CHRONO-${pack.city_metadata.city_name.toUpperCase()}`;
    dom.brandSub.textContent = `${pack.city_metadata.act_title} (${pack.pack_id}.json)`;
    dom.jsonViewer.textContent = JSON.stringify(pack, null, 2);
    renderActSelector();
    renderInventory();
    renderScene();
    updateBadges();
    setSmartMode(true);
    if (loaded.restored) {
      const scrTitle = packMeta.screensById[state.screen]?.title || state.screen;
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
    if (dom.btnSmartToggle) {
      dom.btnSmartToggle.onclick = () => {
        SFX.click();
        setSmartMode(!state.smartMode);
      };
    }

    const onManualVerbSelect = (chosenVerb) => {
      SFX.click();
      setSmartMode(false, { verb: chosenVerb });
    };

    dom.verbGrid.querySelectorAll('.verb-btn').forEach(btn => {
      btn.onclick = () => onManualVerbSelect(btn.dataset.verb);
    });

    dom.mobileVerbStrip.querySelectorAll('.mobile-verb-btn').forEach(btn => {
      btn.onclick = () => onManualVerbSelect(btn.dataset.verb);
    });

    dom.btnMenuToggle.onclick = toggleMobileMenu;
    dom.btnMagnify.onclick = triggerHotspotMagnifier;

    document.getElementById('btn-map').onclick = openMapModal;
    document.getElementById('btn-map-mobile').onclick = openMapModal;
    document.getElementById('btn-close-map').onclick = () => dom.mapModal.classList.remove('open');

    document.getElementById('btn-history').onclick = openHistoryModal;
    document.getElementById('btn-history-mobile').onclick = openHistoryModal;
    document.getElementById('btn-close-history').onclick = () => dom.historyModal.classList.remove('open');

    dom.btnActBannerDismiss.onclick = () => {
      bannerDismissed = true;
      if (previewActId) {
        previewActId = null;
        renderActSelector();
        updateBadges();
      } else {
        dom.actBanner.style.display = 'none';
      }
    };

    dom.actSelector.onchange = (e) => {
      const chosenId = e.target.value;
      const act = packMeta?.actsById?.[chosenId];
      closeMobileMenu();
      if (!act) return;
      if (act.locked) {
        previewActId = chosenId;
        bannerDismissed = false;
        SFX.click();
        updateBadges();
        say('Narrator', `${act.title}: ${act.teaser || act.subtitle}`);
      } else if (chosenId === 'act_2' && !state.flags.TIMELINE_RESTORED) {
        // Dev Act Selector jump to Act 2 unlocks Act 2 cleanly for testing
        setFlag('TIMELINE_RESTORED', true);
        switchToAct(chosenId);
      } else if (chosenId === 'act_3' && !(state.flags.FLAG_ACT2_COMPLETE || state.flags.ACT2_COMPLETED)) {
        // Dev Act Selector jump to Act 3 unlocks Acts 1 & 2 cleanly for testing
        setFlag('TIMELINE_RESTORED', true);
        setFlag('ACT2_COMPLETED', true);
        setFlag('FLAG_ACT2_COMPLETE', true);
        switchToAct(chosenId);
      } else {
        switchToAct(chosenId);
      }
    };

    const btnVictoryAct2 = document.getElementById('btn-victory-act2');
    if (btnVictoryAct2) {
      btnVictoryAct2.onclick = () => {
        dom.victoryModal.classList.remove('open');
        switchToAct('act_2');
      };
    }

    const btnVictoryAct3 = document.getElementById('btn-victory-act3');
    if (btnVictoryAct3) {
      btnVictoryAct3.onclick = () => {
        dom.victoryModal.classList.remove('open');
        switchToAct('act_3');
      };
    }

    const btnVictoryHistory = document.getElementById('btn-victory-history');
    if (btnVictoryHistory) {
      btnVictoryHistory.onclick = () => {
        dom.victoryModal.classList.remove('open');
        openHistoryModal();
      };
    }

    document.getElementById('btn-hint').onclick = giveHint;
    document.getElementById('btn-hint-mobile').onclick = giveHint;
    const btnCities = document.getElementById('btn-cities');
    if (btnCities) btnCities.onclick = openCityLauncher;
    const btnCitiesMobile = document.getElementById('btn-cities-mobile');
    if (btnCitiesMobile) btnCitiesMobile.onclick = openCityLauncher;
    const btnCloseCityLauncher = document.getElementById('btn-close-city-launcher');
    if (btnCloseCityLauncher) btnCloseCityLauncher.onclick = () => dom.cityLauncherModal?.classList.remove('open');
    if (dom.cityLauncherModal) {
      dom.cityLauncherModal.onclick = (e) => {
        if (e.target === dom.cityLauncherModal) dom.cityLauncherModal.classList.remove('open');
      };
    }

    const btnBeta = document.getElementById('btn-beta');
    if (btnBeta) btnBeta.onclick = openBetaModal;
    const btnCloseBeta = document.getElementById('btn-close-beta');
    if (btnCloseBeta) btnCloseBeta.onclick = () => dom.betaModal?.classList.remove('open');
    if (dom.betaModal) {
      dom.betaModal.onclick = (e) => {
        if (e.target === dom.betaModal) dom.betaModal.classList.remove('open');
      };
    }
    if (dom.betaCategory) dom.betaCategory.onchange = refreshBetaPreview;
    if (dom.betaNote) dom.betaNote.oninput = refreshBetaPreview;
    const btnBetaCopy = document.getElementById('btn-beta-copy');
    if (btnBetaCopy) btnBetaCopy.onclick = copyBetaReport;
    const btnBetaExport = document.getElementById('btn-beta-export');
    if (btnBetaExport) btnBetaExport.onclick = exportBetaJsonLog;

    window.addEventListener('error', (ev) => {
      recordBetaEvent('runtime_error', ev.message || 'Unknown error');
    });
    window.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        closeAllModals();
        closeMobileMenu();
        return;
      }
      if (e.target && e.target.matches && e.target.matches('input, textarea, select')) return;
      const anyModalOpen = document.querySelector('.modal-backdrop.open');
      if (anyModalOpen) return;
      if (e.key === 'm' || e.key === 'M') openMapModal();
      else if (e.key === 'h' || e.key === 'H') openHistoryModal();
      else if (e.key === 'f' || e.key === 'F') triggerHotspotMagnifier();
      else if (e.key === 'b' || e.key === 'B') openBetaModal();
    });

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
      updateJsonActStatus();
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

    // Load optional hot-swap character sprite manifest (prevents 404 console spam when absent)
    try {
      const spriteRes = await fetch('./assets/chars/sprites.json');
      if (spriteRes.ok) {
        const parsedSprites = await spriteRes.json();
        if (parsedSprites && typeof parsedSprites === 'object') {
          spriteManifest = {
            shared: Array.isArray(parsedSprites.shared) ? parsedSprites.shared : [],
            packs: parsedSprites.packs && typeof parsedSprites.packs === 'object' ? parsedSprites.packs : {},
            props: parsedSprites.props && typeof parsedSprites.props === 'object' ? parsedSprites.props : {},
            scales: parsedSprites.scales && typeof parsedSprites.scales === 'object' ? parsedSprites.scales : {},
          };
        }
      }
    } catch (_) {
      spriteManifest = { shared: [], packs: {}, props: {}, scales: {} };
    }
    scheduleNextBlinkLoop();

    // Load manifest & default pack (or ?pack= query param)
    const params = new URLSearchParams(window.location.search);
    const requestedPack = params.get('pack');

    try {
      const res = await fetch('./packs/manifest.json');
      if (!res.ok) throw new Error('Manifest load failed');
      const manifest = await res.json();
      manifestPacks = Array.isArray(manifest.packs) ? manifest.packs : [];
      const hasRequested = Boolean(requestedPack && manifestPacks.some(p => p.pack_id === requestedPack));
      const targetPackId = hasRequested ? requestedPack : (manifest.default_pack || 'us_oh_canton');
      dom.packSelector.innerHTML = '';
      manifestPacks.forEach(p => {
        const opt = document.createElement('option');
        opt.value = p.file;
        opt.textContent = p.label;
        if (p.pack_id === targetPackId) {
          opt.selected = true;
        }
        dom.packSelector.appendChild(opt);
      });
      dom.packSelector.onchange = () => {
        const selected = manifestPacks.find(p => p.file === dom.packSelector.value);
        if (selected) {
          selectCityPack(selected);
        } else {
          closeMobileMenu();
          loadPackByUrl(`./${dom.packSelector.value}`);
        }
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
