/* Motion on this page only ever changes transform and opacity, so the browser
   can run it at the full refresh rate of the screen. */
(() => {
  const $ = (id) => document.getElementById(id);
  const samples = JSON.parse($("samples").textContent);
  const languages = JSON.parse($("languageList").textContent);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  gsap.registerPlugin(ScrollTrigger);

  /* The front: a missed delivery, then the slot the customer asks for. The light
     changes with it, the door opens and the parcel stands on the step. */
  const front = $("front");
  const slotButtons = [...front.querySelectorAll(".slots button")];
  const at = (selector) => front.querySelectorAll(selector);
  const arrived = () => {
    gsap.set(at(".leaf.l"), { rotateY: 68 });
    gsap.set(at(".leaf.r"), { rotateY: -68 });
    gsap.set(at(".slip"), { opacity: 0 });
    gsap.set(at(".scene > .parcel, .parcel-shadow, .talk p"), { opacity: 1 });
  };
  function light(slot, seconds) {
    front.dataset.slot = slot;
    for (const button of slotButtons) button.setAttribute("aria-pressed", button.dataset.slot === slot);
    for (const part of at(".light, .shade"))
      gsap.to(part, { opacity: part.classList.contains(slot) ? 1 : 0, duration: seconds, ease: "sine.inOut", overwrite: true });
  }
  const name = (slot) => at(".talk b").forEach((word) => (word.textContent = slot));
  let visit;
  function arrive(slot) {
    const first = front.dataset.slot === "missed";
    visit?.kill();
    if (still) {
      name(slot);
      arrived();
      return light(slot, 0);
    }
    visit = gsap.timeline({ defaults: { ease: "power3.out" } });
    if (!first) visit.to(at(".talk p"), { opacity: 0, y: -8, duration: 0.18, ease: "power1.in" }, 0);
    visit
      .add(() => name(slot))
      .fromTo(at(".asks"), { opacity: 0, y: 26, scale: 0.9 }, { opacity: 1, y: 0, scale: 1, duration: 0.6 })
      .add(() => light(slot, 1.1), first ? "+=0.35" : "<0.1");
    if (first) {
      visit
        .to(at(".slip"), { rotate: 16, duration: 0.3, ease: "power2.in" }, "<0.2")
        .to(at(".slip"), { y: 230, x: 46, rotate: 64, opacity: 0, duration: 0.75, ease: "power2.in" })
        .to(at(".leaf.l"), { rotateY: 68, duration: 1.25, ease: "expo.out" }, "<0.3")
        .to(at(".leaf.r"), { rotateY: -68, duration: 1.25, ease: "expo.out" }, "<0.06");
    } else {
      gsap.set(at(".slip"), { opacity: 0 });
      visit.to(at(".leaf.l"), { rotateY: 68, duration: 0.6 }, "<").to(at(".leaf.r"), { rotateY: -68, duration: 0.6 }, "<");
    }
    visit
      .fromTo(at(".scene > .parcel"), { opacity: 0, y: -190, rotate: -7 }, { y: 0, rotate: 0, duration: 0.62, ease: "power2.in" }, first ? "<0.45" : "<0.15")
      .to(at(".scene > .parcel"), { opacity: 1, duration: 0.14, ease: "none" }, "<")
      .fromTo(at(".parcel-shadow"), { opacity: 0, scale: 0.4 }, { opacity: 1, scale: 1, duration: 0.62, ease: "power2.in" }, "<")
      .to(at(".scene > .parcel"), { scaleY: 0.86, scaleX: 1.07, duration: 0.09, ease: "power1.out" })
      .to(at(".scene > .parcel"), { scaleY: 1, scaleX: 1, duration: 0.7, ease: "elastic.out(1, 0.42)" })
      .fromTo(at(".told"), { opacity: 0, y: 26, scale: 0.9 }, { opacity: 1, y: 0, scale: 1, duration: 0.6 }, "<0.12");
  }
  for (const button of slotButtons) button.onclick = () => arrive(button.dataset.slot);
  if (still) arrive("evening");
  else {
    const breeze = gsap
      .timeline({ defaults: { ease: "sine.inOut", yoyo: true, repeat: -1 } })
      .fromTo(at(".strand.l"), { rotate: -1.4 }, { rotate: 1.6, duration: 2.9 }, 0)
      .fromTo(at(".strand.r"), { rotate: 1.5 }, { rotate: -1.3, duration: 3.3 }, 0)
      .fromTo(at(".bloom"), { rotate: -1.2 }, { rotate: 1.4, duration: 4.6 }, 0)
      .fromTo(at(".dapple"), { x: -26, y: -8, rotate: -1.2 }, { x: 30, y: 12, rotate: 1.4, duration: 7.5 }, 0);
    new IntersectionObserver(([seen]) => (seen.isIntersecting ? breeze.play() : breeze.pause())).observe(front);
    document.fonts.ready.then(() => {
      gsap.from(at("h1 span"), { yPercent: 60, opacity: 0, duration: 1.1, ease: "expo.out", stagger: 0.07 });
      gsap.from(at(".copy > :not(h1), .slots"), { y: 22, opacity: 0, duration: 0.9, ease: "expo.out", stagger: 0.08, delay: 0.3 });
      gsap.delayedCall(1.3, () => front.dataset.slot === "missed" && !visit && arrive("morning"));
    });
  }
  new IntersectionObserver(([edge]) => document.querySelector(".top").classList.toggle("stuck", !edge.isIntersecting)).observe($("edge"));

  /* Headings, rows and cards rise once, as they come into view. */
  if (!still) {
    const rise = (items, from = {}) =>
      ScrollTrigger.batch(items, {
        start: "top 88%",
        once: true,
        onEnter: (group) => gsap.to(group, { opacity: 1, y: 0, duration: 0.95, ease: "expo.out", stagger: 0.07, clearProps: "transform", ...from }),
      });
    const rising = ".stage h2, .bench, .fixes h2, .fixes tbody tr, .control h2, .card, .close h2, .close p, .close > a";
    gsap.set(rising, { opacity: 0, y: 44 });
    rise(rising);
    gsap.fromTo(".kolam path", { strokeDashoffset: 1 }, {
      strokeDashoffset: 0, ease: "none",
      scrollTrigger: { trigger: ".close", start: "top 85%", end: "bottom bottom", scrub: 0.6 },
    });
    gsap.set(".replies li", { opacity: 0, x: -24 });
    ScrollTrigger.create({
      trigger: ".replies", start: "top 82%", once: true,
      onEnter: () =>
        gsap.timeline().to(".replies li", { opacity: 1, x: 0, duration: 0.7, ease: "expo.out", stagger: 0.38 })
          .from(".replies em", { opacity: 0, scale: 0.7, duration: 0.45, ease: "back.out(2.4)", stagger: 0.38 }, 0.3),
    });
  }

  /* Code 39, the barcode couriers print. This one reads 4127. */
  const CODE39 = { 1: "wnnwnnnnw", 2: "nnwwnnnnw", 4: "nnnwwnnnw", 7: "nnnwnnwnw", "*": "nwnnwnwnn" };
  function drawBarcode(svg, text) {
    let x = 0,
      bars = "";
    for (const character of "*" + text + "*") {
      [...CODE39[character]].forEach((size, i) => {
        const width = size === "w" ? 3 : 1;
        if (i % 2 === 0) bars += `M${x} 0h${width}v1h-${width}z`;
        x += width;
      });
      x += 1;
    }
    svg.setAttribute("viewBox", `0 0 ${x} 1`);
    svg.setAttribute("preserveAspectRatio", "none");
    svg.innerHTML = `<path d="${bars}" fill="currentColor"/>`;
  }
  drawBarcode($("barcode"), "4127");

  let scene;
  function play(language) {
    scene?.kill();
    const list = $("messages");
    list.lang = language.code;
    list.replaceChildren(
      ...samples[language.code].map(([who, text]) => {
        const item = document.createElement("li");
        item.className = who;
        item.dir = "auto";
        item.textContent = text;
        return item;
      }),
    );
    $("slipLanguage").textContent = language.name;
    const messages = [...list.children];
    const across = matchMedia("(min-width: 901px)").matches ? "scaleX" : "scaleY";
    if (still) return;
    scene = gsap
      .timeline({ defaults: { ease: "power3.out", duration: 0.55 } })
      .set("#slip", { yPercent: -102 })
      .set(".wire i", { [across]: 0 });
    messages.forEach((message, i) => {
      const mine = message.className === "customer";
      scene.from(
        message,
        { opacity: 0, y: 18, scale: 0.97, transformOrigin: mine ? "100% 100%" : "0% 100%" },
        i === 0 ? 0.15 : "+=0.75",
      );
    });
    /* The yes is the fourth message: that is when Relay writes. */
    const yes = scene.getChildren(false, true, false).find((tween) => tween.targets()[0] === messages[3]);
    scene.to(".wire i", { [across]: 1, duration: 0.45, ease: "power2.inOut" }, yes.startTime() + 0.45);
    scene.to("#slip", { yPercent: 0, duration: 0.95, ease: "expo.out" }, yes.startTime() + 0.8);
  }

  let current = languages[0];
  function choose(language) {
    current = language;
    for (const button of $("languages").children)
      button.setAttribute("aria-pressed", button.dataset.code === language.code);
    const word = document.createElement("i");
    word.textContent = language.native;
    word.lang = language.code;
    $("spoken").replaceChildren(word);
    if (!still) gsap.from(word, { yPercent: 45, opacity: 0, duration: 0.7, ease: "expo.out" });
    play(language);
  }
  for (const language of languages) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.code = button.lang = language.code;
    button.title = language.name;
    button.textContent = language.native;
    button.onclick = () => choose(language);
    $("languages").append(button);
  }
  $("replay").onclick = () => play(current);
  /* It starts when it is seen: until then the front has the stage. */
  new IntersectionObserver(([seen], watching) => {
    if (!seen.isIntersecting) return;
    watching.disconnect();
    document.fonts.ready.then(() => choose(current));
  }, { rootMargin: "0px 0px -25% 0px" }).observe($("languages"));

  /* The dropped connection, drawn as you scroll. */
  if (!still) {
    const steps = [...$("steps").children];
    const [send, lost, read, found] = document.querySelectorAll(".hop");
    const [booked, confirmed] = document.querySelectorAll(".event");
    const rest = matchMedia("(max-width: 900px)").matches ? 0 : 0.5;
    const line = gsap.timeline({
      defaults: { ease: "none", duration: 1 },
      scrollTrigger: { trigger: ".booking", start: "top top", end: "bottom bottom", scrub: 0.35 },
    });
    const show = (i) => {
      if (i) line.to(steps[i - 1], { opacity: rest, duration: 0.25 }, ">0.5").to(steps[i], { opacity: 1, duration: 0.25 }, "<");
    };
    const hop = (row) => {
      line.from(row.querySelector("span"), { opacity: 0, duration: 0.3 });
      line.from(row.querySelector("b"), { xPercent: row.classList.contains("back") ? 101 : -101 }, "<");
    };
    const stamp = (box) => line.from(box, { opacity: 0, scale: 1.15, duration: 0.3 });
    gsap.set(steps.slice(1), { opacity: rest });
    hop(send);
    show(1);
    stamp(booked);
    hop(lost);
    show(2);
    hop(read);
    show(3);
    hop(found);
    stamp(confirmed);
    line.to({}, { duration: 0.8 });
  }
})();
