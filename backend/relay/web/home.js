/* Motion on this page only ever changes transform and opacity, so the browser
   can run it at the full refresh rate of the screen. */
(() => {
  const $ = (id) => document.getElementById(id);
  const samples = JSON.parse($("samples").textContent);
  const languages = JSON.parse($("languageList").textContent);
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  gsap.registerPlugin(ScrollTrigger);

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
    svg.innerHTML = `<path d="${bars}" fill="#14161d"/>`;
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
  document.fonts.ready.then(() => choose(current));

  /* The dropped connection, drawn as you scroll. */
  if (!still) {
    const steps = [...$("steps").children];
    const [send, lost, read, found] = document.querySelectorAll(".hop");
    const [booked, confirmed] = document.querySelectorAll(".event");
    const rest = matchMedia("(max-width: 900px)").matches ? 0 : 0.5;
    const line = gsap.timeline({
      defaults: { ease: "none", duration: 1 },
      scrollTrigger: { trigger: ".booking", start: "top 64px", end: "bottom bottom", scrub: 0.35 },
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
