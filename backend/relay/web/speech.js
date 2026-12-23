/* Speech is optional. What was heard only fills the message box: the customer
   reads it and presses Send. */
"use strict";
const Recognizer = window.SpeechRecognition || window.webkitSpeechRecognition;
const NOTE_TYPES = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/ogg"];
const canRecord = () =>
  !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && NOTE_TYPES.some((t) => MediaRecorder.isTypeSupported(t)));

/* The browser's own recognition. Resolves with the text, or "" when nothing was heard. */
function hear(locale) {
  const ears = new Recognizer();
  ears.lang = locale;
  ears.interimResults = false;
  ears.continuous = false;
  let text = "";
  const done = new Promise((resolve, reject) => {
    ears.onresult = (e) => (text = e.results[0][0].transcript);
    ears.onerror = (e) => e.error === "aborted" || e.error === "no-speech" || reject(Error(e.error));
    ears.onend = () => resolve(text);
  });
  ears.start();
  return { done, stop: () => ears.stop(), cancel: () => ears.abort() };
}

/* One short clip for Relay's own transcription, ended by the customer or after maxMs. */
async function recordNote(maxMs = 30000) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const mimeType = NOTE_TYPES.find((t) => MediaRecorder.isTypeSupported(t));
  const recorder = new MediaRecorder(stream, { mimeType });
  const parts = [];
  let wanted = true;
  recorder.ondataavailable = (e) => e.data.size && parts.push(e.data);
  const done = new Promise((resolve) => {
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      resolve(wanted && parts.length ? new Blob(parts, { type: (recorder.mimeType || mimeType).split(";")[0] }) : null);
    };
  });
  const stop = () => {
    clearTimeout(timer);
    if (recorder.state !== "inactive") recorder.stop();
  };
  const timer = setTimeout(stop, maxMs);
  recorder.start();
  return {
    done,
    stop,
    cancel() {
      wanted = false;
      stop();
    },
  };
}

/* The browser's own voice. Resolves when it has finished or was stopped. */
function deviceVoice(text, locale) {
  const language = /[\u0600-\u0dff]/.test(text) ? locale.split("-")[0] : "en";
  return window.speechSynthesis?.getVoices?.().find(v => v.localService && v.lang.split(/[-_]/)[0] === language);
}
function speakAloud(text, locale, localOnly = false) {
  const words = new SpeechSynthesisUtterance(text);
  words.lang = /[\u0600-\u0dff]/.test(text) ? locale : "en-IN";
  const done = new Promise((resolve, reject) => {
    words.onend = resolve;
    words.onerror = (e) => (["canceled", "interrupted"].includes(e.error) ? resolve() : reject(Error(e.error)));
  });
  if (localOnly) {
    const voice = deviceVoice(text, locale);
    if (!voice) throw Error("Local voice unavailable");
    words.voice = voice;
    words.lang = voice.lang;
  }
  speechSynthesis.cancel();
  speechSynthesis.speak(words);
  return { done, stop: () => speechSynthesis.cancel() };
}
