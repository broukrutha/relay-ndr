/* The delivery chat inside your own page.

     <script src="https://RELAY-ADDRESS/embed.js" async></script>
     <a data-relay-chat href="CHAT-LINK">Chat with us</a>

   or from a script: Relay.open(link, { title, onClose }). On a phone the chat
   is a sheet over the page, on a computer a panel at its side. The page behind
   it keeps its place, and learns only that the chat was closed. */
"use strict";
window.Relay ??= (() => {
  const home = new URL(document.currentScript.src).origin;
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const wide = matchMedia("(min-width: 700px)");
  const EASE = "cubic-bezier(0.16, 1, 0.3, 1)";
  let dialog, frame, closed, last;

  function build() {
    const place = document.body.appendChild(document.createElement("relay-chat"));
    const root = place.attachShadow({ mode: "open" });
    const look = new CSSStyleSheet();
    look.replaceSync(`
      dialog {
        position: fixed; inset: auto 0 0; box-sizing: border-box; width: 100%; max-width: none; height: var(--high, 94dvh); max-height: none;
        margin: 0; padding: 0; border: 0; overflow: hidden; border-radius: 20px 20px 0 0; background: #faf7f1; will-change: transform;
      }
      dialog::backdrop { background: rgb(24 30 26 / 0.5); animation: dim 0.3s; }
      iframe { display: block; width: 100%; height: 100%; border: 0; opacity: 0; transition: opacity 0.25s; }
      iframe.ready { opacity: 1; }
      @media (min-width: 700px) {
        dialog { inset: 16px 16px 16px auto; width: 440px; height: auto; border-radius: 22px; box-shadow: 0 24px 64px rgb(24 30 26 / 0.3); }
      }
      @keyframes dim { from { opacity: 0; } }
      @media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; } }`);
    root.adoptedStyleSheets = [look];
    dialog = root.appendChild(document.createElement("dialog"));
    frame = dialog.appendChild(document.createElement("iframe"));
    frame.allow = "microphone; autoplay; geolocation";
    frame.onload = () => frame.classList.add("ready");
    dialog.addEventListener("cancel", (e) => (e.preventDefault(), close()));
    dialog.addEventListener("click", (e) => e.target === dialog && close()); // beside the chat
    addEventListener("message", (e) => e.origin === home && e.source === frame.contentWindow && e.data === "relay:close" && close());
    // A phone's keyboard covers part of the page: the sheet stays above it.
    const fit = () => {
      const { height, offsetTop } = visualViewport;
      const covered = Math.max(0, innerHeight - height - offsetTop);
      dialog.style.setProperty("--high", covered > 80 ? height - 8 + "px" : "94dvh");
      dialog.style.bottom = covered > 80 && !wide.matches ? covered + "px" : "";
    };
    visualViewport?.addEventListener("resize", fit);
    visualViewport?.addEventListener("scroll", fit);
  }
  const slide = (back) =>
    dialog.animate([{ transform: wide.matches ? "translateX(calc(100% + 24px))" : "translateY(100%)" }, { transform: "none" }], {
      duration: calm.matches ? 0 : back ? 240 : 480,
      easing: back ? "cubic-bezier(0.6, 0, 0.9, 0.4)" : EASE,
      direction: back ? "reverse" : "normal",
      fill: back ? "forwards" : "none",
    });

  function open(link, { title = "Chat", onClose } = {}) {
    const to = new URL(link, home);
    if (to.origin !== home || to.pathname !== "/chat") throw new TypeError("Relay.open needs a chat link from " + home);
    if (!dialog) build();
    if (dialog.open) return;
    closed = onClose;
    if (last !== to.hash) {
      last = to.hash;
      frame.classList.remove("ready");
      // Not an entry of the browser's history: "back" leaves the page, as it did before.
      frame.contentWindow.location.replace(to.href);
    } else frame.contentWindow.postMessage("relay:opened", home);
    frame.title = title;
    dialog.showModal();
    slide();
    frame.focus();
  }
  function close() {
    if (!dialog?.open || dialog.inert) return;
    dialog.inert = true;
    slide(true).finished.finally(() => {
      dialog.close();
      dialog.getAnimations().forEach((a) => a.cancel());
      dialog.inert = false;
      frame.contentWindow.postMessage("relay:closed", home);
      closed?.();
    });
  }

  document.addEventListener("click", (e) => {
    const link = e.target.closest?.("a[data-relay-chat][href]");
    if (!link || e.button || e.ctrlKey || e.metaKey || e.shiftKey || !window.HTMLDialogElement) return;
    e.preventDefault();
    open(link.getAttribute("href"), { title: link.textContent.trim() });
  });
  return { open, close };
})();
