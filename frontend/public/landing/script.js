/**
 * AETHERIA / CLEO — High-Performance Cinematic Strata Engine
 * Optimized for 60+ FPS: zero layout thrashing, GPU compositor transforms,
 * garbage-collection-free canvas particle loop, and resilient video handling.
 */

(function () {
  'use strict';

  // DOM Elements
  const bgWrapper = document.getElementById('bgWrapper');
  const progressBar = document.getElementById('progressBar');
  const snapToggle = document.getElementById('snapToggle');
  const snapLabel = document.getElementById('snapLabel');
  const soundToggle = document.getElementById('soundToggle');
  const soundIcon = document.getElementById('soundIcon');
  const soundLabel = document.getElementById('soundLabel');
  const particleCanvas = document.getElementById('particleCanvas');
  const telemetryModal = document.getElementById('telemetryModal');
  const openTelemetryBtn = document.getElementById('openTelemetryBtn');
  const modalCloseBtn = document.getElementById('modalCloseBtn');
  const subscribeForm = document.getElementById('subscribeForm');
  const emailInput = document.getElementById('emailInput');
  const formFeedback = document.getElementById('formFeedback');

  // Modal telemetry data fields
  const modalStratum = document.getElementById('modalStratum');
  const modalScroll = document.getElementById('modalScroll');
  const modalDensity = document.getElementById('modalDensity');
  const modalLuminance = document.getElementById('modalLuminance');

  // Navigation Links & Steps
  const navLinks = document.querySelectorAll('.nav-link');
  const hudSteps = document.querySelectorAll('.hud-step');

  // State
  let currentStratum = 1;
  let scrollProgress = 0;
  let isSnapActive = true;
  let isSoundActive = false;
  let isModalOpen = false;
  let audioCtx = null;
  let synthNodes = null;

  /* ===================================================================
     1. DIMENSION CACHING (PREVENTS FORCED SYNCHRONOUS REFLOWS ON SCROLL)
     =================================================================== */
  let cachedViewportHeight = window.innerHeight;
  let cachedMaxScroll = 1;
  let cachedMaxTranslate = 0;

  function recalculateDimensions() {
    cachedViewportHeight = window.innerHeight;
    cachedMaxScroll = Math.max(1, document.documentElement.scrollHeight - cachedViewportHeight);
    if (bgWrapper) {
      const wrapperHeight = bgWrapper.offsetHeight || cachedViewportHeight * 1.9;
      cachedMaxTranslate = Math.max(0, wrapperHeight - cachedViewportHeight);
    }
  }

  // Initial calculation
  recalculateDimensions();

  /* ===================================================================
     2. PANORAMIC PARALLAX SCROLL ENGINE (COMPOSITOR ACCELERATED)
     =================================================================== */
  function updateScroll() {
    const scrollY = window.scrollY || window.pageYOffset || 0;
    
    // Normalize progress 0.0 to 1.0 using cached max scroll
    scrollProgress = cachedMaxScroll > 0 ? Math.min(Math.max(scrollY / cachedMaxScroll, 0), 1) : 0;

    // 1. Update Progress Bar using GPU scaleX transform (Zero Reflow)
    if (progressBar) {
      progressBar.style.transform = `scaleX(${scrollProgress})`;
    }

    // 2. Hardware-accelerated background parallax translation
    if (bgWrapper) {
      const translateY = -Math.round(scrollProgress * cachedMaxTranslate);
      bgWrapper.style.transform = `translate3d(-50%, ${translateY}px, 0)`;
    }

    // 3. Determine active Stratum
    let newStratum = 1;
    if (scrollProgress >= 0.66) {
      newStratum = 3;
    } else if (scrollProgress >= 0.33) {
      newStratum = 2;
    }

    if (newStratum !== currentStratum) {
      currentStratum = newStratum;
      applyStratumState(currentStratum);
    }

    // 4. Update Telemetry data ONLY if modal is currently open
    if (isModalOpen) {
      updateTelemetryModal(scrollY, scrollProgress);
    }
  }

  function applyStratumState(stratum) {
    document.body.classList.remove('stratum-1', 'stratum-2', 'stratum-3');
    document.body.classList.add(`stratum-${stratum}`);

    // Update Nav Link Highlights
    navLinks.forEach((link) => {
      const linkStratum = parseInt(link.getAttribute('data-stratum'), 10);
      link.classList.toggle('active', linkStratum === stratum);
    });

    // Update Side HUD Step Highlights if present
    hudSteps.forEach((step, idx) => {
      step.classList.toggle('active', idx + 1 === stratum);
    });

    // Modulate audio if active
    if (isSoundActive && synthNodes) {
      modulateAudio(stratum);
    }
  }

  // Smooth scroll listener via requestAnimationFrame (decoupled from scroll event rate)
  let ticking = false;
  window.addEventListener('scroll', () => {
    if (!ticking) {
      window.requestAnimationFrame(() => {
        updateScroll();
        ticking = false;
      });
      ticking = true;
    }
  }, { passive: true });

  window.addEventListener('resize', () => {
    recalculateDimensions();
    updateScroll();
    initParticleCanvas();
  }, { passive: true });

  /* ===================================================================
     3. NAVIGATION INTERACTIONS
     =================================================================== */
  // Smooth scroll click handler for Nav and HUD
  document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
    anchor.addEventListener('click', function (e) {
      const targetId = this.getAttribute('href').substring(1);
      const targetElem = document.getElementById(targetId);
      if (targetElem) {
        e.preventDefault();
        targetElem.scrollIntoView({ behavior: 'smooth' });
      }
    });
  });

  hudSteps.forEach((step) => {
    step.addEventListener('click', () => {
      const targetId = step.getAttribute('data-target');
      const targetElem = document.getElementById(targetId);
      if (targetElem) {
        targetElem.scrollIntoView({ behavior: 'smooth' });
      }
    });
  });



  const navStartBtn = document.getElementById('navStartBtn');
  if (navStartBtn) {
    navStartBtn.addEventListener('click', (e) => {
      e.preventDefault();
      window.location.href = '/studio.html';
    });
  }

  const meadowGetStartedBtn = document.getElementById('meadowGetStartedBtn');
  if (meadowGetStartedBtn) {
    meadowGetStartedBtn.addEventListener('click', (e) => {
      e.preventDefault();
      window.location.href = '/studio.html';
    });
  }

  /* ===================================================================
     4. SCROLL SNAP TOGGLE
     =================================================================== */
  if (snapToggle) {
    snapToggle.addEventListener('click', () => {
      isSnapActive = !isSnapActive;
      document.documentElement.classList.toggle('snap-active', isSnapActive);
      if (snapLabel) snapLabel.textContent = isSnapActive ? 'Snap: ON' : 'Snap: OFF';
      snapToggle.style.opacity = isSnapActive ? '1' : '0.7';
    });
  }

  /* ===================================================================
     5. PARTICLES ENGINE (GC-FREE AMBIENT CANVAS)
     =================================================================== */
  let ctx = null;
  let particles = [];
  const PARTICLE_COUNT = 32;
  let animFrameId = null;
  let isPageVisible = !document.hidden;

  function initParticleCanvas() {
    if (!particleCanvas) return;
    particleCanvas.width = window.innerWidth;
    particleCanvas.height = window.innerHeight;
    ctx = particleCanvas.getContext('2d');

    particles = [];
    for (let i = 0; i < PARTICLE_COUNT; i++) {
      particles.push(createParticle());
    }
  }

  function createParticle() {
    return {
      x: Math.random() * window.innerWidth,
      y: Math.random() * window.innerHeight,
      radius: Math.random() * 2.0 + 0.8,
      speedX: (Math.random() - 0.5) * 0.3,
      speedY: (Math.random() - 0.5) * 0.3,
      alpha: Math.random() * 0.6 + 0.3,
      pulseOffset: Math.random() * Math.PI * 2,
    };
  }

  function renderParticles() {
    if (!ctx || !isPageVisible) return;
    const width = particleCanvas.width;
    const height = particleCanvas.height;
    ctx.clearRect(0, 0, width, height);

    const time = Date.now() * 0.0015;

    // Single static fill style per stratum prevents 2000+ GC string allocations per second
    if (currentStratum === 1) {
      ctx.fillStyle = '#e0e7ff';
    } else if (currentStratum === 2) {
      ctx.fillStyle = '#fef3c7';
    } else {
      ctx.fillStyle = '#facc15';
    }

    const len = particles.length;
    for (let i = 0; i < len; i++) {
      const p = particles[i];

      if (currentStratum === 1) {
        // Cosmos: gentle twinkling starlight
        const currentAlpha = 0.25 + 0.45 * Math.sin(time * 2 + p.pulseOffset);
        ctx.globalAlpha = Math.max(0.08, currentAlpha);
      } else if (currentStratum === 2) {
        // Clouds: gentle horizontal mist drift
        p.x += 0.35;
        ctx.globalAlpha = p.alpha * 0.55;
      } else {
        // Meadow: gentle upward floating pollen
        p.y -= 0.35;
        p.x += Math.sin(time + p.pulseOffset) * 0.2;
        ctx.globalAlpha = p.alpha * 0.65;
      }

      p.x += p.speedX;
      p.y += p.speedY;

      // Wrap boundaries
      if (p.x < 0) p.x = width;
      else if (p.x > width) p.x = 0;
      if (p.y < 0) p.y = height;
      else if (p.y > height) p.y = 0;

      ctx.beginPath();
      ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.globalAlpha = 1.0;
    animFrameId = requestAnimationFrame(renderParticles);
  }

  // Suspend particle loop when tab is backgrounded to save CPU & battery
  document.addEventListener('visibilitychange', () => {
    isPageVisible = !document.hidden;
    if (isPageVisible) {
      if (animFrameId) cancelAnimationFrame(animFrameId);
      animFrameId = requestAnimationFrame(renderParticles);
    } else if (animFrameId) {
      cancelAnimationFrame(animFrameId);
    }
  });

  initParticleCanvas();
  renderParticles();

  /* ===================================================================
     6. AMBIENT AUDIO SYNTHESIZER (Web Audio API)
     =================================================================== */
  function initAudio() {
    if (audioCtx) return;

    const AudioContext = window.AudioContext || window.webkitAudioContext;
    audioCtx = new AudioContext();

    // Master Gain
    const masterGain = audioCtx.createGain();
    masterGain.gain.setValueAtTime(0.001, audioCtx.currentTime);
    masterGain.connect(audioCtx.destination);

    // Warm Low Drone Oscillator
    const osc1 = audioCtx.createOscillator();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(110, audioCtx.currentTime); // A2

    // Filter for warmth
    const filter = audioCtx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.setValueAtTime(350, audioCtx.currentTime);

    // Ethereal Upper Harmonic Oscillator
    const osc2 = audioCtx.createOscillator();
    osc2.type = 'triangle';
    osc2.frequency.setValueAtTime(220, audioCtx.currentTime); // A3

    const osc2Gain = audioCtx.createGain();
    osc2Gain.gain.setValueAtTime(0.12, audioCtx.currentTime);

    osc1.connect(filter);
    osc2.connect(osc2Gain);
    osc2Gain.connect(filter);
    filter.connect(masterGain);

    osc1.start();
    osc2.start();

    synthNodes = {
      masterGain,
      osc1,
      osc2,
      filter,
    };
  }

  function modulateAudio(stratum) {
    if (!audioCtx || !synthNodes) return;
    const now = audioCtx.currentTime;

    if (stratum === 1) {
      // Cosmos: Deep, mysterious space drone
      synthNodes.osc1.frequency.exponentialRampToValueAtTime(82.4, now + 1.2); // E2
      synthNodes.osc2.frequency.exponentialRampToValueAtTime(164.8, now + 1.2);
      synthNodes.filter.frequency.exponentialRampToValueAtTime(280, now + 1.2);
    } else if (stratum === 2) {
      // Clouds: Bright, airy, floating harmonic chord
      synthNodes.osc1.frequency.exponentialRampToValueAtTime(146.8, now + 1.2); // D3
      synthNodes.osc2.frequency.exponentialRampToValueAtTime(293.6, now + 1.2);
      synthNodes.filter.frequency.exponentialRampToValueAtTime(850, now + 1.2);
    } else {
      // Meadow: Warm, peaceful pentatonic earth hum
      synthNodes.osc1.frequency.exponentialRampToValueAtTime(130.8, now + 1.2); // C3
      synthNodes.osc2.frequency.exponentialRampToValueAtTime(261.6, now + 1.2);
      synthNodes.filter.frequency.exponentialRampToValueAtTime(450, now + 1.2);
    }
  }

  if (soundToggle) {
    soundToggle.addEventListener('click', () => {
      if (!isSoundActive) {
        initAudio();
        if (audioCtx.state === 'suspended') {
          audioCtx.resume();
        }
        synthNodes.masterGain.gain.exponentialRampToValueAtTime(0.12, audioCtx.currentTime + 1.0);
        isSoundActive = true;
        if (soundIcon) soundIcon.textContent = '🔊';
        if (soundLabel) soundLabel.textContent = 'Sound On';
        soundToggle.classList.add('playing');
        modulateAudio(currentStratum);
      } else {
        if (synthNodes) {
          synthNodes.masterGain.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + 0.6);
        }
        isSoundActive = false;
        if (soundIcon) soundIcon.textContent = '🔇';
        if (soundLabel) soundLabel.textContent = 'Sound Off';
        soundToggle.classList.remove('playing');
      }
    });
  }

  /* ===================================================================
     7. TELEMETRY MODAL
     =================================================================== */
  function openModal() {
    if (!telemetryModal) return;
    isModalOpen = true;
    telemetryModal.classList.add('open');
    telemetryModal.setAttribute('aria-hidden', 'false');
    const scrollY = window.scrollY || window.pageYOffset || 0;
    updateTelemetryModal(scrollY, scrollProgress);
  }

  function closeModal() {
    if (!telemetryModal) return;
    isModalOpen = false;
    telemetryModal.classList.remove('open');
    telemetryModal.setAttribute('aria-hidden', 'true');
  }

  if (openTelemetryBtn) openTelemetryBtn.addEventListener('click', openModal);
  if (modalCloseBtn) modalCloseBtn.addEventListener('click', closeModal);
  if (telemetryModal) {
    telemetryModal.addEventListener('click', (e) => {
      if (e.target === telemetryModal) closeModal();
    });
  }

  function updateTelemetryModal(scrollY, progress) {
    if (!modalStratum) return;

    if (currentStratum === 1) {
      modalStratum.textContent = '01 • Deep Cosmos';
      if (modalDensity) modalDensity.textContent = '0.0002 atm (Ionosphere)';
      if (modalLuminance) modalLuminance.textContent = '0.08 Lux (Starlight)';
    } else if (currentStratum === 2) {
      modalStratum.textContent = '02 • Sunlit Cumulus';
      if (modalDensity) modalDensity.textContent = '0.58 atm (Stratosphere)';
      if (modalLuminance) modalLuminance.textContent = '75,000 Lux (Golden Sunlight)';
    } else {
      modalStratum.textContent = '03 • Terra Firma';
      if (modalDensity) modalDensity.textContent = '1.00 atm (Sea Level)';
      if (modalLuminance) modalLuminance.textContent = '32,000 Lux (Afternoon Sun)';
    }

    if (modalScroll) {
      modalScroll.textContent = `${Math.round(scrollY)} px (${(progress * 100).toFixed(1)}%)`;
    }
  }

  /* ===================================================================
     8. FORM INTERACTION
     =================================================================== */
  if (subscribeForm && emailInput && formFeedback) {
    subscribeForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const val = emailInput.value.trim();

      if (!val || !val.includes('@') || !val.includes('.')) {
        formFeedback.className = 'form-feedback error';
        formFeedback.textContent = 'Please enter a valid email address.';
        return;
      }

      formFeedback.className = 'form-feedback success';
      formFeedback.textContent = '✦ Welcome aboard! You are now connected across all horizons.';
      emailInput.value = '';

      setTimeout(() => {
        formFeedback.textContent = '';
      }, 5000);
    });
  }

  /* ===================================================================
     9. MULTI-AGENT BEAR VIDEO HOVER PLAYBACK (SCROLL-SAFE)
     =================================================================== */
  const bearVideoCards = document.querySelectorAll('.bear-video-card');
  const hoverVideos = [];
  let isScrolling = false;
  let scrollIdleTimer = null;

  function pauseHoverVideos() {
    hoverVideos.forEach((video) => {
      if (!video.paused) video.pause();
    });
  }

  bearVideoCards.forEach((card) => {
    const video = card.querySelector('video');
    if (!video) return;

    // Ensure muted for autoplay policies across all modern browsers
    video.muted = true;
    hoverVideos.push(video);

    const playVideo = () => {
      // The card can only be hovered while on-screen, so only a live scroll
      // blocks playback; the section observer just stops stale playback.
      if (isScrolling) return;
      // One decoder at a time keeps scrolling smooth.
      pauseHoverVideos();
      const playPromise = video.play();
      if (playPromise !== undefined) {
        playPromise.catch(() => {});
      }
    };

    const cancelAndPause = () => {
      if (!video.paused) video.pause();
    };

    card.addEventListener('mouseenter', playVideo);
    card.addEventListener('mouseleave', cancelAndPause);
    card.addEventListener('focus', playVideo);
    card.addEventListener('blur', cancelAndPause);

    // Mobile touch interaction
    card.addEventListener('touchstart', () => {
      if (video.paused) {
        pauseHoverVideos();
        const playPromise = video.play();
        if (playPromise !== undefined) playPromise.catch(() => {});
      } else {
        video.pause();
      }
    }, { passive: true });
  });

  // Stop hover playback the instant the page moves; video decode must not
  // compete with scroll compositing.
  window.addEventListener('scroll', () => {
    isScrolling = true;
    pauseHoverVideos();
    clearTimeout(scrollIdleTimer);
    scrollIdleTimer = setTimeout(() => {
      isScrolling = false;
    }, 160);
  }, { passive: true });

  // Outside section 2 the tiles are not visible: release the video decoders.
  const videoSection = document.querySelector('section[data-stratum="2"]');
  if (videoSection && 'IntersectionObserver' in window) {
    const videoSectionObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) pauseHoverVideos();
      });
    }, { threshold: 0.01 });
    videoSectionObserver.observe(videoSection);
  }

  // The four loops total under 500 KB: buffer them once they are within a
  // viewport so the first hover starts on decoded frames instead of stalling.
  let videoBuffersWarmed = false;
  function warmVideoBuffers() {
    if (videoBuffersWarmed) return;
    videoBuffersWarmed = true;
    hoverVideos.forEach((video) => {
      if (!video.paused || video.readyState >= 3) return;
      // Switching preload starts buffering without resetting the element.
      video.preload = 'auto';
    });
  }

  if (videoSection && 'IntersectionObserver' in window) {
    const warmObserver = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        warmVideoBuffers();
        warmObserver.disconnect();
      }
    }, { rootMargin: '120% 0px' });
    warmObserver.observe(videoSection);
  }

  window.addEventListener('load', () => {
    setTimeout(warmVideoBuffers, 800);
  });

  // Initial trigger after all resources have bound
  window.addEventListener('load', () => {
    recalculateDimensions();
    updateScroll();
  });
})();
