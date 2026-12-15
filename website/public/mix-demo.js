// Three original eight-second parts. Drawing their samples needs no audio device.
(() => {
  const root = document.getElementById('mixDemo');
  if (!root) return;
  const play = root.querySelector('#mixPlay'), reset = root.querySelector('#mixReset');
  const time = root.querySelector('#mixTime'), clock = root.querySelector('#mixClock');
  const error = root.querySelector('#mixError');
  const keys = ['a', 'b', 'music'];
  const buttons = keys.map(key => root.querySelector('[data-mix-track="' + key + '"]'));
  const levels = keys.map(key => root.querySelector('[data-mix-level="' + key + '"]'));
  const values = keys.map(key => root.querySelector('[data-mix-value="' + key + '"]'));
  if (![play, reset, time, clock, error, ...buttons, ...levels, ...values].every(Boolean)) return;

  const Audio = window.AudioContext || window.webkitAudioContext;
  const duration = 8, rate = 24000, tau = 2 * Math.PI;
  const enabled = [true, false, true];
  let context, samples, buffers, voices = [], position = 0, anchor = 0, frame = 0;
  let playing = false, visible = true, request = 0;

  function compose() {
    const {sin, exp, min} = Math;
    const parts = keys.map(() => new Float32Array(rate * duration));
    const [beat, lead, bass] = parts;
    const hz = note => 440 * 2 ** ((note - 69) / 12);
    function sound(part, start, length, sample) {
      const first = Math.round(start * rate), count = Math.round(length * rate);
      for (let i = 0; i < count && first + i < part.length; i++) {
        const t = i / rate;
        // Short fades keep note boundaries quiet, including the last sample.
        const envelope = min(1, t / .006, (length - t) / .038);
        part[first + i] += sample(t) * envelope;
      }
    }
    // Four bars at 120 bpm. The same filtered noise is used on every replay.
    let seed = 71, previous = 0;
    function tick() {
      seed = (1664525 * seed + 1013904223) >>> 0;
      const value = seed / 2147483648 - 1;
      const difference = value - previous;
      previous = value;
      return difference;
    }
    const melody = [[69,72,76,74], [65,69,72,69], [67,69,72,76], [74,72,67,64]];
    [38,34,41,36].forEach((note, bar) => {
      const start = 2 * bar;
      for (const offset of [0, 1, 1.75]) {
        sound(beat, start + offset, .25, t =>
          .105 * sin(tau * (56 * t + 2.3 * (1 - exp(-44 * t)))) * exp(-15 * t));
      }
      for (const offset of [.5, 1.5]) {
        sound(beat, start + offset, .18, t =>
          (.038 * sin(tau * 186 * t) + .019 * tick()) * exp(-24 * t));
      }
      for (const offset of [.25, .75, 1.25, 1.75]) {
        sound(beat, start + offset, .075, t => .014 * tick() * exp(-32 * t));
      }
      for (const [offset, pitch, length] of [[0, note, .68], [.75, note + 12, .23], [1, note, .84]]) {
        const omega = tau * hz(pitch);
        sound(bass, start + offset, length, t =>
          (.085 * sin(omega * t) + .033 * sin(2 * omega * t)) * exp(-2.6 * t));
      }
      melody[bar].forEach((pitch, i) => {
        const omega = tau * hz(pitch);
        sound(lead, start + [0, .5, .75, 1.25][i], .75, t =>
          (.055 * sin(omega * t) + .012 * sin(2.003 * omega * t)) * exp(-4.7 * t));
      });
    });
    return parts;
  }

  function waveform(data) {
    // Scale each lane by its own peak RMS so the quietest part stays legible.
    const width = data.length / 120;
    const levels = Array.from({length:120}, (_, bar) => {
      let energy = 0;
      for (let i = bar * width; i < (bar + 1) * width; i++) energy += data[i] * data[i];
      return Math.sqrt(energy / width);
    });
    const peak = Math.max(...levels) || 1;
    return levels.map((level, bar) => {
      const height = Math.max(.5, 17 * (level / peak) ** .7);
      return 'M' + (2 + 4 * bar) + ' ' + (20 - height).toFixed(1) + 'V' + (20 + height).toFixed(1);
    }).join('');
  }
  function prepareAudio() {
    samples ??= compose();
    buffers = samples.map(data => {
      const buffer = context.createBuffer(1, data.length, rate);
      buffer.getChannelData(0).set(data);
      return buffer;
    });
    samples = null;
  }

  const hebrew = () => document.documentElement.lang.split('-')[0] === 'he';
  const clamp = value => Math.min(duration, Math.max(0, value));
  const current = () => voices.length ? clamp(context.currentTime - anchor) : position;
  function display(seconds) {
    const hundredths = Math.round(seconds * 100);
    const text = (hundredths / 100).toFixed(2);
    time.value = text;
    time.setAttribute('aria-valuetext', hebrew() ? text + ' שניות מתוך 8' : text + ' of 8 seconds');
    clock.textContent = '00:' + text.padStart(5, '0');
    root.style.setProperty('--position', (seconds / duration * 100) + '%');
  }
  function label() {
    const mode = playing ? 1 : position >= duration ? 2 : 0;
    play.setAttribute('aria-pressed', String(playing));
    play.setAttribute('aria-label', (hebrew()
      ? ['השמעת המיקס', 'השהיית המיקס', 'השמעת המיקס מחדש']
      : ['Play mix', 'Pause mix', 'Replay mix'])[mode]);
  }
  // Keep the fader independent of mute, including while paused or seeking.
  const gainFor = i => enabled[i] ? Number(levels[i].value) / 100 : 0;
  function describeLevel(i) {
    const value = levels[i].value + '%';
    values[i].textContent = value;
    levels[i].setAttribute('aria-valuetext', value + (enabled[i] ? '' : hebrew() ? ', מושתק' : ', muted'));
  }
  function updateLane(i) {
    buttons[i].setAttribute('aria-pressed', String(enabled[i]));
    describeLevel(i);
    // Ramp the existing voice rather than restarting or stepping its gain.
    if (voices[i]) voices[i].gain.gain.setTargetAtTime(gainFor(i), context.currentTime, .005);
  }
  function stopVoices() {
    cancelAnimationFrame(frame);
    for (const {source, gain} of voices) {
      source.onended = null;
      source.stop();
      source.disconnect();
      gain.disconnect();
    }
    voices = [];
  }
  function pause(at = current()) {
    request++;
    playing = false;
    position = at;
    stopVoices();
    display(position);
    label();
  }
  function tick() {
    const seconds = current();
    if (seconds >= duration) return pause(duration);
    display(seconds);
    frame = requestAnimationFrame(tick);
  }
  function startVoices() {
    const start = context.currentTime;
    anchor = start - position;
    buffers.forEach((buffer, i) => {
      const source = context.createBufferSource(), gain = context.createGain();
      source.buffer = buffer;
      gain.gain.value = 0;
      gain.gain.setTargetAtTime(gainFor(i), start, .003);
      source.connect(gain);
      gain.connect(context.destination);
      source.start(start, position);
      voices.push({source, gain});
      if (!i) source.onended = () => { if (voices[0]?.source === source) pause(duration); };
    });
    tick();
  }
  play.addEventListener('click', async () => {
    if (playing) return pause();
    if (!Audio || document.hidden || !visible) return;
    const token = ++request;
    if (position >= duration) position = 0;
    playing = true;
    error.hidden = true;
    label();
    try {
      context ??= new Audio();
      if (context.state !== 'running') await context.resume();
      if (token !== request) return;
      if (document.hidden || !visible) return pause();
      if (!buffers) prepareAudio();
      startVoices();
    } catch {
      if (token !== request) return;
      pause();
      error.hidden = false;
    }
  });
  time.addEventListener('input', () => {
    position = clamp(Number(time.value) || 0);
    if (position === duration) return pause(duration);
    if (voices.length) {
      stopVoices();
      startVoices();
    } else display(position);
    label();
  });
  buttons.forEach((button, i) => {
    button.addEventListener('click', () => { enabled[i] = !enabled[i]; updateLane(i); });
    levels[i].addEventListener('input', () => updateLane(i));
  });
  function initial() {
    pause(0);
    levels.forEach((input, i) => {
      input.value = input.defaultValue;
      enabled[i] = i !== 1;
      updateLane(i);
    });
    error.hidden = Boolean(Audio);
  }
  reset.addEventListener('click', initial);
  root.addEventListener('keydown', event => { if (event.key === 'Escape' && playing) pause(); });
  const leave = () => { if (playing) pause(); };
  document.addEventListener('visibilitychange', () => { if (document.hidden) leave(); });
  window.addEventListener('pagehide', leave);
  function visibility(value) {
    visible = value;
    if (!visible) leave();
  }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries => visibility(entries.at(-1).isIntersecting)).observe(root);
  } else {
    const check = () => {
      const rect = root.getBoundingClientRect();
      visibility(rect.bottom > 0 && rect.top < window.innerHeight);
    };
    window.addEventListener('scroll', check, {passive:true});
    window.addEventListener('resize', check);
  }
  new MutationObserver(() => { label(); display(current()); keys.forEach((_, i) => describeLevel(i)); })
    .observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
  play.disabled = !Audio;
  keys.forEach((key, i) => {
    const path = root.querySelector('[data-mix-wave="' + key + '"]');
    if (!path) return;
    samples ??= compose();
    path.setAttribute('fill', 'none');
    path.setAttribute('stroke', 'currentColor');
    path.setAttribute('stroke-width', '2');
    path.setAttribute('stroke-linecap', 'round');
    path.setAttribute('d', waveform(samples[i]));
  });
  initial();
  root.hidden = false;
})();
