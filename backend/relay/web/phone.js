/* A call between an operator and a customer. Their two devices connect directly
   (WebRTC), so no speech service and no server hears it. Only one offer and one
   answer pass through Relay, and they are deleted when the call ends. */
"use strict";
const canPhone = () => !!(navigator.mediaDevices?.getUserMedia && window.RTCPeerConnection);
const GATHER_MS = 2500; // how long a device may look for ways to be reached
const REACH_MS = 15000; // and how long the two may take to find each other

/* `chat` is the conversation. `changed` hears "connected" once, and "lost" when the devices lose each other. */
async function openPhone(chat, ice, changed) {
  const mic = await navigator.mediaDevices
    .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
    .catch((e) => {
      throw Object.assign(e, { microphone: true });
    });
  const [track] = mic.getAudioTracks();
  const peer = new RTCPeerConnection({ iceServers: ice });
  const voice = new Audio();
  let muted = false, both = false, over = false, reached = false, timer = 0;
  peer.addTrack(track, mic);
  peer.ontrack = ({ streams: [theirs] }) => {
    voice.srcObject = theirs;
    voice.play().catch(() => {});
  };
  peer.onconnectionstatechange = () => {
    if (peer.connectionState === "connected") {
      clearTimeout(timer);
      if (!reached) (reached = true), changed("connected");
    } else if (peer.connectionState === "failed" || peer.connectionState === "closed") lost();
    else if (peer.connectionState === "disconnected") timer = setTimeout(lost, 6000); // it may come back
  };
  const lost = () => {
    if (over) return;
    close();
    changed("lost");
  };

  /* One person can play both sides in two windows of one browser. Then only the window
     in front has its microphone open, or every word would come back as an echo. */
  const room = window.BroadcastChannel && new BroadcastChannel("relay-call-" + chat);
  const listens = () => (track.enabled = !muted && (!both || document.hasFocus()));
  if (room)
    room.onmessage = ({ data }) => {
      if (!both) (both = true), listens();
      if (data === "here") room.postMessage("too");
    };
  const watch = () => setTimeout(listens);
  addEventListener("focus", watch);
  addEventListener("blur", watch);

  const gathered = () =>
    new Promise((ready) => {
      if (peer.iceGatheringState === "complete") return ready();
      peer.addEventListener("icegatheringstatechange", () => peer.iceGatheringState === "complete" && ready());
      setTimeout(ready, GATHER_MS);
    });
  const mine = async (description) => {
    await peer.setLocalDescription(description);
    await gathered();
    return peer.localDescription.sdp;
  };
  const hurry = () => {
    room?.postMessage("here");
    timer = setTimeout(lost, REACH_MS);
  };
  function close() {
    if (over) return;
    over = true;
    clearTimeout(timer);
    removeEventListener("focus", watch);
    removeEventListener("blur", watch);
    room?.close();
    track.stop();
    peer.close();
    voice.srcObject = null;
  }
  return {
    offer: async () => mine(await peer.createOffer()),
    async answer(sdp) {
      await peer.setRemoteDescription({ type: "offer", sdp });
      hurry();
      return mine(await peer.createAnswer());
    },
    async answered(sdp) {
      await peer.setRemoteDescription({ type: "answer", sdp });
      hurry();
    },
    mute(on) {
      muted = on;
      listens();
    },
    close,
    get bothSides() {
      return both;
    },
  };
}

/* The seconds of a call, written into `el` until it is stopped. */
function callClock(el) {
  const since = Date.now();
  const tick = () => (el.textContent = lasted(Math.floor((Date.now() - since) / 1000)));
  tick();
  const timer = setInterval(tick, 500);
  return () => clearInterval(timer);
}
