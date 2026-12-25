/* A voice call in the chat. Relay speaks, the customer answers aloud, and the
   chat above shows both sides in writing. One side speaks at a time: the
   microphone is off while Relay talks, and whenever an address is given.

   chat.js calls the functions of `dialer`: look (what the server last said),
   start, say (typed or tapped during a call), reask (another language was
   chosen) and hangUp. When an operator calls, Relay is not on the line: join()
   connects the two devices (phone.js) and the chat stays open beside it. */
"use strict";
const SPOKE_MS = 120; // this much sound is speech and not a click
const PAUSE_MS = 900; // a pause this long ends an answer
const QUIET_MS = 8000; // nothing was said at all
const ANSWER_MS = 18000; // longer answers are cut here; the server takes 20 s
const FAINT = 0.025; // no voice near the phone is this soft
const BEFORE_MS = 500; // kept from before speech was noticed, so no first letter is lost
const TYPING_MS = 90000;
const PIECE_MS = 20;
const canCall = () => !!(navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode && (chat.call_voice || Recognizer));
const wait = (ms) => new Promise((go) => setTimeout(go, ms));

/* The microphone, open for the whole call. listen() resolves with one answer
   as a WAV file, or null after a silence. */
async function openEars(sound) {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  const [track] = stream.getAudioTracks();
  track.enabled = false;
  let node, source;
  const close = () => {
    track.stop();
    source?.disconnect();
    node?.port.close();
  };
  try {
    await sound.audioWorklet.addModule("/assets/ears.js?v=" + $("words").dataset.version);
    node = new AudioWorkletNode(sound, "ears", { numberOfOutputs: 0 });
    source = sound.createMediaStreamSource(stream);
    source.connect(node);
  } catch (e) {
    close();
    throw e;
  }
  // The room is as loud as the quietest moment of the last second and a half:
  // speech has gaps between its syllables, traffic and fans do not.
  const room = [];
  let soft = 0;
  let turn = null;
  node.port.onmessage = ({ data: { sound: piece, level } }) => {
    if (!turn) return;
    turn.level(level);
    turn.pieces.push(piece);
    turn.heard += PIECE_MS;
    soft += (level - soft) * 0.4;
    room.push(soft);
    if (room.length > 1500 / PIECE_MS) room.shift();
    const loud = level > Math.max(0.01, Math.min(...room) * (turn.speaking ? 1.8 : 2.5));
    turn.sound = loud ? turn.sound + PIECE_MS : Math.max(0, turn.sound - PIECE_MS);
    if (!turn.speaking) {
      if (turn.sound >= SPOKE_MS) turn.speaking = true;
      else {
        if (turn.pieces.length > BEFORE_MS / PIECE_MS) turn.pieces.shift();
        if (turn.heard >= QUIET_MS) turn.end(null);
      }
      return;
    }
    turn.pause = loud ? 0 : turn.pause + PIECE_MS;
    turn.peak = Math.max(turn.peak, soft);
    if (turn.pause >= PAUSE_MS && turn.peak < FAINT) {
      Object.assign(turn, { pieces: turn.pieces.slice(-BEFORE_MS / PIECE_MS), speaking: false, sound: 0, pause: 0, peak: 0 }); // only a noise
    } else if (turn.pause >= PAUSE_MS || turn.pieces.length * PIECE_MS >= ANSWER_MS) turn.end(wav(turn.pieces));
  };
  return {
    listen(level) {
      track.enabled = true;
      return new Promise((resolve) => {
        turn = {
          level, pieces: [], heard: 0, sound: 0, pause: 0, peak: 0, speaking: false,
          end(answer) {
            turn = null;
            track.enabled = false; // the microphone is off until the next question
            level(0);
            resolve(answer);
          },
        };
      });
    },
    cancel: () => turn?.end(undefined),
    close,
    get lost() {
      return track.readyState === "ended";
    },
  };
}
function wav(pieces) {
  const size = pieces.length * pieces[0].byteLength;
  const head = new DataView(new ArrayBuffer(44));
  const word = (at, text) => [...text].forEach((c, i) => head.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF");
  head.setUint32(4, 36 + size, true);
  word(8, "WAVEfmt ");
  head.setUint32(16, 16, true);
  head.setUint16(20, 1, true); // PCM
  head.setUint16(22, 1, true); // one channel
  head.setUint32(24, 16000, true);
  head.setUint32(28, 32000, true);
  head.setUint16(32, 2, true);
  head.setUint16(34, 16, true);
  word(36, "data");
  head.setUint32(40, size, true);
  return new Blob([head, ...pieces], { type: "audio/wav" });
}
/* The answer of the server, one JSON object per line, as it arrives. */
async function* rows(res) {
  const reader = res.body.getReader(), decoder = new TextDecoder();
  let rest = "";
  for (;;) {
    const { done, value } = await reader.read();
    rest += decoder.decode(value || new Uint8Array(), { stream: !done });
    const parts = rest.split("\n");
    rest = parts.pop();
    for (const part of parts) if (part) yield JSON.parse(part);
    if (done) return;
  }
}

const dialer = (() => {
  let line = null; // the call on this page
  let ring = null; // the ring on this page
  let hushed = ""; // the ring that sounds in another window of this browser
  const seen = new Set(); // rings that were dealt with here
  window.speechSynthesis?.getVoices(); // the list is filled after the first question

  /* ---- Ringing ---- */
  function look() {
    const call = chat.calls.find((c) => c.status === "ringing" && c.by !== "customer" && (c.by !== "person" || canPhone()));
    if (!call || line || ring?.id !== call.id) stopRing();
    if (call && !line && !ring && !seen.has(call.id)) startRing(call);
    const over = line && !line.over && line.id && !["ringing", "live"].includes(chat.calls.find((c) => c.id === line.id)?.status ?? "live");
    if (over) line.person ? finish(line, true) : line.nudge?.();
    else if (line?.state === "waiting") line.nudge?.();
  }
  function startRing(call) {
    const item = chat.shipment.items[0];
    ring = { id: call.id, call };
    $("ringBrand").textContent = call.by === "person" ? caller(call) : $("title").textContent;
    word($("ringNote"), call.by === "person" ? "call_person" : "call_note");
    draw($("ringItem"), item ? picture(item) + '<strong dir="auto">' + esc(item.name) + "</strong>" : "");
    if (!$("ring").open) $("ring").showModal();
    enter($("ring"), { transform: "translateY(16px)" });
    const mine = ring;
    if (demoDesk()) pages?.postMessage({ rings: call.id });
    const tone = () => {
      if (ring !== mine) return;
      if (!document.hidden && !mine.told) {
        mine.told = true;
        request(home + "/call/" + call.id + "/received", { body: {} }).catch(() => (mine.told = false));
      }
      if (document.hidden) document.title = t("call_incoming") + " · " + $("title").textContent;
      if (hushed !== call.id) ringTone(), navigator.vibrate?.([350, 180, 350]);
      mine.timer = setTimeout(tone, 2800);
    };
    tone();
  }
  function stopRing() {
    if (!ring) return;
    clearTimeout(ring.timer);
    navigator.vibrate?.(0);
    document.title = $("title").textContent;
    ring = null;
    if ($("ring").open) $("ring").close();
  }
  function ringTone() {
    const sound = soundOn() && anySound();
    if (!sound) return;
    [[587, 0], [784, 0.16], [587, 0.62], [784, 0.78]].forEach(([pitch, at]) => {
      const start = sound.currentTime + at, tone = sound.createOscillator(), volume = sound.createGain();
      tone.frequency.value = pitch;
      volume.gain.setValueAtTime(0.0001, start);
      volume.gain.exponentialRampToValueAtTime(0.12, start + 0.02);
      volume.gain.exponentialRampToValueAtTime(0.0001, start + 0.42);
      tone.connect(volume).connect(sound.destination);
      tone.start(start);
      tone.stop(start + 0.45);
    });
  }
  /* "Priya, Delivery team", or only the team when the operator gave no name. */
  const caller = ({ agent }) => (agent && agent !== "desk" ? agent + ", " : "") + t("status_team");
  const word = (el, key) => (el.textContent = t((el.dataset.t = key)));
  $("ringYes").onclick = () => {
    const { id, call } = ring || {};
    if (!id) return $("ring").close();
    seen.add(id);
    stopRing();
    if (call.by === "person") join(call);
    else begin("/call/" + id + "/answer", id);
  };
  const decline = () => {
    const { id } = ring || {};
    stopRing();
    if (!id) return;
    seen.add(id);
    request(home + "/call/" + id + "/decline", { body: {} }).catch(() => {});
  };
  $("ringNo").onclick = decline;
  $("ring").addEventListener("cancel", (e) => (e.preventDefault(), decline()));

  /* ---- A person's call ---- */
  async function join(call) {
    if (line) return;
    playing?.stop();
    voice.cancel();
    const path = home + "/call/" + call.id + "/";
    const mine = (line = { id: call.id, person: call, state: "connecting", muted: false, over: false });
    open(mine);
    mine.beat = setInterval(() => request(path + "alive", { body: {} }).catch(() => {}), 25000);
    const failed = () => mine.over || ((mine.unreached = true), toast(t("call_failed")), finish(mine));
    try {
      const { offer, ice } = await request(path + "line");
      mine.phone = await openPhone(cid, ice, (now) => {
        if (now === "lost") return failed();
        mine.tick = callClock($("callTime"));
        state("person");
      });
      if (mine.over) return mine.phone.close();
      await request(path + "line", { body: { answer: await mine.phone.answer(offer) } });
    } catch (e) {
      if (!e.microphone) return failed();
      if (!mine.over) toast(t("no_mic")), finish(mine);
    }
  }
  function open(mine) {
    $("callAvatar").textContent = $("avatar").textContent;
    $("callTime").textContent = "0:00";
    word($("callNote"), mine.person ? "call_person" : "call_note");
    caption("");
    panel();
    controls();
    enter($("call"), { transform: "translateY(24px)" });
  }

  /* ---- Relay's call ---- */
  async function begin(path, id) {
    if (line) return;
    playing?.stop();
    voice.cancel();
    const mine = (line = { id, state: "", muted: false, typing: false, since: 0, voiced: chat.call_voice, ears: null, over: false });
    mine.state = "connecting";
    try {
      speaker ||= new AudioContext();
      if (speaker.state !== "running") speaker.resume();
    } catch {}
    mine.meter = speaker?.createAnalyser();
    mine.meter?.connect(speaker.destination);
    $("stream").setAttribute("aria-live", "off"); // Relay's voice already says it
    open(mine);
    // Ask for the microphone first: a phone may mute the page's sound while it asks.
    const mic = mine.voiced && speaker ? openEars(speaker) : Promise.resolve(null);
    mic.then((ears) => (mine.over || !mine.voiced ? ears?.close() : (mine.ears = ears)), () => (mine.blocked = true));
    await Promise.race([mic.catch(() => {}), wait(7000)]);
    if (mine.over) return;
    mine.beat = setInterval(() => mine.id && !mine.over && request(home + "/call/" + mine.id + "/alive", { body: {} }).catch(() => {}), 25000);
    let next = await talk(mine, path, { body: "{}", type: "application/json" });
    let last = next;
    while (!mine.over && next) next = await step(mine, (last = next));
    finish(mine, last === "end");
  }
  /* What comes after Relay has spoken: the next thing to send, already sent. */
  async function step(mine, next) {
    if (next === "end") return null;
    const base = "/call/" + mine.id;
    if (mine.reask && next !== "wait") {
      mine.reask = false;
      return talk(mine, base + "/more", {});
    }
    if (next === "wait" && !mine.pending) {
      state("waiting");
      await nudged(mine, 4000);
      if (mine.over) return null;
      if (!mine.pending) return talk(mine, base + "/more", {});
    }
    const said = mine.pending || (await answer(mine, next === "type"));
    mine.pending = null;
    if (mine.over) return null;
    if (said === ENDED) return talk(mine, base + "/more", {});
    state("thinking");
    const ref = newRef();
    return said instanceof Blob
      ? talk(mine, base + "/turn?ref=" + ref, { body: said, type: "audio/wav" })
      : talk(mine, base + "/turn", { body: JSON.stringify({ ...said, ref }), type: "application/json" });
  }
  const nudged = (mine, ms) =>
    new Promise((go) => {
      const timer = setTimeout(go, ms);
      mine.nudge = () => (clearTimeout(timer), go());
    }).finally(() => (mine.nudge = null));

  /* One answer of the customer: a recording, or { text, typed } from the
     keyboard, a button or the browser's own recognition. Text "" is a silence,
     ENDED means that somebody else ended the call or changed its language. */
  const ENDED = {}, SILENCE = { text: "" };
  function answer(mine, mustType) {
    return new Promise((resolve) => {
      let timer = 0, ears = null, open = true;
      const close = () => {
        clearTimeout(timer);
        mine.ears?.cancel();
        ears?.cancel();
        ears = null;
      };
      const settle = (said) => {
        if (!open) return;
        open = false;
        close();
        mine.typed = mine.nudge = mine.again = null;
        resolve(said);
      };
      const listen = () => {
        close();
        if (!open) return;
        if (mine.forced && !mustType) write(mine, (mine.forced = false)); // the address is done: back to talking
        const hears = !mustType && !mine.typing && !mine.muted && !mine.blocked && !mine.ears?.lost;
        if (hears && mine.ears) {
          state("listening");
          mine.ears.listen((level) => pulse(level * 5)).then((clip) => clip === undefined || settle(clip || SILENCE));
        } else if (hears && !mine.voiced && Recognizer) {
          state("listening");
          try {
            const own = (ears = hear(byCode[chat.language]?.locale || "hi-IN"));
            own.done.then(
              (text) => ears === own && settle({ text }),
              () => ears === own && ((mine.blocked = true), listen()),
            );
            timer = setTimeout(() => {
              own.stop();
              timer = setTimeout(() => settle(SILENCE), 1500); // some browsers never say that they heard nothing
            }, ANSWER_MS);
          } catch {
            mine.blocked = true;
            listen();
          }
        } else {
          state("typing");
          if (mine.blocked && !mustType) caption(t("no_mic"));
          if ((mustType || mine.blocked) && !mine.typing) {
            mine.forced = mustType;
            write(mine, true);
          }
          timer = setTimeout(() => settle(SILENCE), TYPING_MS);
        }
      };
      mine.typed = settle;
      mine.nudge = () => settle(ENDED);
      mine.again = listen; // muted, or the keyboard opened: start over
      listen();
    });
  }

  /* Send, then say what comes back. Resolves with what to do next. */
  async function talk(mine, path, { body = "", type }) {
    for (let tries = 0; !mine.over; tries++) {
      const control = (mine.control = new AbortController());
      const guard = setTimeout(() => control.abort(), 50000);
      try {
        const res = await fetch(home + path, { method: "POST", headers: { ...auth, ...(type && { "Content-Type": type }) }, body, signal: control.signal });
        if (!res.ok) {
          const { detail } = await res.json().catch(() => ({}));
          if (detail?.code === "type") return "type";
          if (detail?.code === "over" && mine.id && !path.endsWith("/more") && !path.endsWith("/answer")) return talk(mine, "/call/" + mine.id + "/more", {});
          throw new Problem(t(res.status === 429 ? "too_many" : "wrong"), res.status);
        }
        return await perform(mine, res);
      } catch (e) {
        if (mine.over) return null;
        const again = !e.status && tries < 2 && path.includes("/turn"); // the same ref: said once, whatever arrives
        if (again) {
          state("connecting");
          await wait(800 * (tries + 1));
          continue;
        }
        toast(e.status ? e.message : t(navigator.onLine ? "no_answer" : "offline"));
        return null;
      } finally {
        clearTimeout(guard);
      }
    }
    return null;
  }
  async function perform(mine, res) {
    let next = "listen", queue = Promise.resolve();
    mine.cut = false;
    for await (const row of rows(res)) {
      if (row.heard) caption("“" + row.heard + "”");
      if (row.call) {
        mine.id = row.call.id;
        mine.since ||= Date.now();
        mine.clock ||= setInterval(() => ($("callTime").textContent = lasted(Math.floor((Date.now() - mine.since) / 1000))), 500);
        if (!row.call.voiced && mine.voiced) {
          mine.voiced = false; // from here on this device listens and speaks by itself
          mine.ears?.close();
          mine.ears = null;
        }
      }
      if (row.say) {
        const sound = row.audio && speaker?.state === "running" ? decode(row.audio) : null;
        queue = queue.then(() => speak(mine, row, sound));
      }
      if (row.next) next = row.next;
    }
    await queue;
    pulse(0);
    return mine.over ? null : next;
  }
  const decode = (audio) => speaker.decodeAudioData(Uint8Array.from(atob(audio), (c) => c.charCodeAt(0)).buffer).catch(() => null);
  async function speak(mine, { say, locale }, sound) {
    if (mine.over || mine.cut) return;
    const clip = await sound;
    if (mine.over || mine.cut) return;
    caption(say);
    state("speaking");
    const reading = 900 + say.length * 55; // for whoever only reads
    let stop = () => {};
    const cut = new Promise((go) => (mine.stop = () => (stop(), go())));
    if (clip) {
      const source = speaker.createBufferSource();
      source.buffer = clip;
      source.connect(mine.meter);
      stop = () => source.stop();
      const over = new Promise((go) => (source.onended = go));
      source.start();
      mine.watch = requestAnimationFrame(() => watch(mine));
      await Promise.race([over, cut, wait(clip.duration * 1000 + 1500)]);
      cancelAnimationFrame(mine.watch);
    } else {
      try {
        const code = locale.split("-")[0];
        if (!window.speechSynthesis?.getVoices().some((v) => v.lang.split(/[-_]/)[0] === code)) throw Error("no voice");
        const own = speakAloud(say, locale);
        stop = own.stop;
        await Promise.race([own.done, cut, wait(3000 + say.length * 130)]);
      } catch {
        await Promise.race([cut, wait(reading)]);
      }
    }
    mine.stop = null;
  }
  $("callCut").onclick = () => {
    if (!line) return;
    line.cut = true;
    line.stop?.();
  };

  /* ---- Ending ---- */
  function finish(mine, settled) {
    if (mine.over) return;
    mine.over = true;
    clearInterval(mine.beat);
    clearInterval(mine.clock);
    cancelAnimationFrame(mine.watch);
    mine.control?.abort();
    mine.stop?.();
    mine.typed?.(SILENCE);
    mine.nudge?.();
    if (mine.id && !settled) request(home + "/call/" + mine.id + "/end", { body: { lost: !!mine.unreached }, keepalive: true }).catch(() => {});
    mine.ears?.close();
    mine.phone?.close();
    mine.tick?.();
    mine.meter?.disconnect();
    if (line === mine) line = null;
    $("stream").removeAttribute("aria-live");
    $("toDesk").classList.add("primary"); // the call is over: next comes the desk
    if (mine.pending) out.add(cid, mine.pending.text); // written while it ended: a message like any other
    controls();
    if (live.running) live.look();
  }
  function hangUp() {
    stopRing();
    if (line) finish(line);
  }
  $("callEnd").onclick = hangUp;
  addEventListener("pagehide", hangUp);

  /* ---- What the panel shows ---- */
  const says = {
    connecting: "call_connecting", speaking: "call_speaking", listening: "listening", thinking: "call_moment", waiting: "confirming", typing: "call_muted",
    person: "status_team",
  };
  function state(now) {
    if (!line) return;
    line.state = now;
    panel();
  }
  function panel() {
    if (!line) return;
    $("call").dataset.state = line.state;
    $("callState").textContent = line.state === "person" ? caller(line.person) : t(says[line.state]);
    $("callCut").hidden = line.state !== "speaking";
    $("callMute").setAttribute("aria-pressed", line.muted);
    $("callMute").disabled = line.typing && !line.muted; // it is off already
    $("callMuteText").textContent = t(line.muted ? "call_unmute" : "call_mute");
    draw($("callMuteIcon"), icon(line.muted ? "i-mic-off" : "i-mic"));
    $("callType").setAttribute("aria-pressed", !!line.typing);
    $("callType").hidden = !!line.person; // the chat is open below the call
  }
  const caption = (text) => ($("callSaid").textContent = text);
  function pulse(level) {
    if (!calm.matches) $("callWave").style.transform = "scale(" + (1 + Math.min(1, level) * 0.55).toFixed(3) + ")";
  }
  function watch(mine) {
    if (mine.over || line !== mine) return;
    const wave = (mine.samples ||= new Float32Array(mine.meter.fftSize));
    mine.meter.getFloatTimeDomainData(wave);
    let power = 0;
    for (const x of wave) power += x * x;
    pulse(Math.sqrt(power / wave.length) * 3.5);
    mine.watch = requestAnimationFrame(() => watch(mine));
  }
  function write(mine, on) {
    if (mine.typing === on) return;
    mine.typing = on;
    panel();
    controls();
    if (on) $("input").focus();
  }
  $("callMute").onclick = () => {
    if (!line) return;
    line.muted = !line.muted;
    panel();
    line.phone?.mute(line.muted);
    line.again?.();
  };
  $("callType").onclick = () => {
    if (!line) return;
    write(line, !line.typing);
    line.again?.();
  };

  return {
    look,
    panel,
    hangUp,
    hush: (id) => (hushed = id),
    start: () => begin("/call"),
    /* The customer chose another language: Relay says its question again in it. */
    reask() {
      if (!line || line.person) return;
      line.cut = true;
      line.stop?.();
      if (line.typed) line.typed(ENDED);
      else line.reask = true;
    },
    /* What the customer types or taps in a call. Relay stops talking and takes it. */
    say(text) {
      caption("“" + text + "”");
      const said = { text, typed: true };
      if (line.typed) return line.typed(said);
      line.pending = said;
      line.cut = true;
      line.stop?.();
      if (line.state === "waiting") line.nudge?.();
    },
    /* Relay is on the line: what is typed or tapped is an answer to it. */
    get live() {
      return !!line && !line.person;
    },
    get open() {
      return !!line;
    },
    get typing() {
      return !!line?.typing;
    },
  };
})();
