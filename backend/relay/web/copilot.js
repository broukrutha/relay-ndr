/* A report is data only. No model text or HTML is ever inserted into the desk. */
(() => {
  const box = $("copilot"), log = $("coLog"), input = $("coInput"), picks = $("coPicks");
  const lines = {
    welcome: "What would you like to check?|क्या देखना है?|Kya dekhna hai?|எதைப் பார்க்க விரும்புகிறீர்கள்?",
    case: "Why did this fail?|डिलीवरी क्यों रुकी?|Delivery kyun ruki?|டெலிவரி ஏன் தடைப்பட்டது?",
    priority: "Who needs help first?|पहले किसे देखें?|Pehle kise dekhein?|யாருக்கு முதலில் உதவ வேண்டும்?",
    silent: "No replies|जवाब नहीं मिला|Reply nahi aaya|பதில் இல்லை",
    performance: "Desk stats|कितने केस हैं?|Kitne resolved?|எத்தனை பதிவுகள்?",
    message: "Explain last message|अंतिम संदेश समझाएँ|Last message samjhao|கடைசி செய்தி என்ன?",
    cost: "Cost per rescue|खर्च कितना है?|Kitne paise bache?|செலவு என்ன?",
    guide: "Select a shipment to see why delivery failed. Use Take over to reply. Check in TMS verifies the latest result.|केस चुनें। Take over से जवाब दें। Check in TMS से नतीजा जाँचें।|Case chunein. Take over karein. Check in TMS se result dekhein.|ஒரு பதிவைத் தேர்ந்தெடுக்கவும். Take over மூலம் உதவவும். Check in TMS மூலம் முடிவைப் பார்க்கவும்.",
    period: "Only all-time desk totals are available here. Choose Desk stats to see them.|यहाँ सिर्फ कुल आँकड़े हैं।|Sirf all-time stats hain.|மொத்த புள்ளிவிவரங்கள் மட்டுமே உள்ளன.",
    readonly: "I can explain a case. Changes require confirmation on the desk.|बदलाव के लिए डेस्क इस्तेमाल करें।|Changes desk se karein.|மாற்றங்களுக்கு டெஸ்க்கைப் பயன்படுத்தவும்.",
    select: "Open a shipment first, then ask again.|पहले एक केस चुनें।|Pehle case chunein.|முதலில் ஒரு பதிவைத் தேர்ந்தெடுக்கவும்.",
    waiting: "Cases needing a person|टीम की मदद चाहिए|Team ki madad chahiye|மனித உதவி தேவை",
    quiet: "Open chats without a reply|बिना जवाब की खुली चैट|Open chats bina reply|பதில் இல்லாத உரையாடல்கள்",
    total: "All cases|कुल केस|Total cases|மொத்தம்",
    resolved: "Resolved|हल हुए|Resolved|தீர்வு",
    verified_reattempts: "Verified reattempts|दोबारा डिलीवरी तय|Reattempts booked|மறுமுயற்சி உறுதி",
    delivered: "Delivered after NDR|बाद में डिलीवर हुए|Baad mein delivered|பின்னர் வழங்கப்பட்டவை",
    returns: "Returns|वापसी|Returns|திரும்பியவை",
    unknown: "Cost per rescue is unavailable. It requires actual costs and confirmed deliveries.|खर्च और डिलीवरी की पुष्टि चाहिए।|Cost aur confirmed deliveries chahiye.|செலவும் உறுதியான டெலிவரியும் தேவை.",
    CUSTOMER_NOT_REACHABLE: "The courier couldn’t reach the customer.|ग्राहक से संपर्क नहीं हुआ।|Customer se contact nahi hua.|வாடிக்கையாளரைத் தொடர்பு கொள்ள முடியவில்லை.",
    ADDRESS_ISSUE: "The courier flagged an address problem.|पते में समस्या थी।|Address mein issue tha.|முகவரியில் சிக்கல் இருந்தது.",
    COD_NOT_READY: "Cash was unavailable at delivery.|नकद तैयार नहीं था।|Cash ready nahi tha.|பணம் தயாராக இல்லை.",
    CUSTOMER_REFUSED: "The customer declined delivery.|ग्राहक ने मना किया।|Customer ne mana kiya.|வாடிக்கையாளர் மறுத்தார்.",
    FUTURE_DELIVERY_REQUESTED: "The customer requested a later delivery.|बाद में डिलीवरी माँगी गई।|Baad mein delivery maangi.|பிறகு வழங்கக் கேட்டார்.",
    slot: "Ask for a day and time slot, then confirm both.|दिन और समय पूछकर पुष्टि करें।|Din aur slot confirm karein.|நாளையும் நேரத்தையும் உறுதி செய்யவும்.",
    address: "Check the address, landmark and PIN before confirming.|पता, पहचान और पिन कोड जाँचें।|Address, landmark aur PIN check karein.|முகவரி, அடையாளம் மற்றும் அஞ்சல் குறியீட்டைச் சரிபார்க்கவும்.",
    cash: "Ask whether they prefer another attempt or prepaid delivery.|दोबारा डिलीवरी या ऑनलाइन भुगतान का विकल्प पूछें।|Reattempt ya prepaid ka option poochhein.|மறுமுயற்சி அல்லது முன்பணம் வேண்டுமா எனக் கேளுங்கள்.",
    refused: "Confirm their decision before any return.|वापसी से पहले पुष्टि लें।|Return se pehle confirm karein.|திருப்பும் முன் உறுதி செய்யவும்.",
    stop: "The customer opted out. Do not contact them.|संपर्क बंद है। संदेश न भेजें।|Opt-out hua. Message mat bhejein.|தொடர்பை நிறுத்தச் சொன்னார். செய்தி அனுப்ப வேண்டாம்.",
    final: "The shipment has a final status. Review the record.|अंतिम स्थिति दर्ज है। रिकॉर्ड देखें।|Final status aa gaya. Record dekhein.|இறுதி நிலை பதிவானது. பதிவைப் பார்க்கவும்.",
    verify: "A write is still being verified. Check in TMS before retrying.|पुष्टि बाकी है। पहले TMS जाँचें।|Verification baaki hai. Pehle TMS dekhein.|உறுதி நிலுவையில் உள்ளது. முதலில் TMS பார்க்கவும்.",
    verified: "The TMS verified a change. Review the record before making another.|बदलाव की पुष्टि हो गई। रिकॉर्ड देखें।|Change verified hai. Record dekhein.|மாற்றம் உறுதியானது. பதிவைப் பார்க்கவும்.",
    closed: "This case is closed.|केस बंद है।|Case band hai.|பதிவு மூடப்பட்டது.",
    confirm: "A proposal is waiting for explicit customer approval.|ग्राहक की स्पष्ट पुष्टि बाकी है।|Customer ka clear yes baaki hai.|வாடிக்கையாளரின் ஒப்புதல் தேவை.",
    agent: "This needs a person. Read the latest reply and check the shipment record.|टीम की मदद चाहिए। जवाब और रिकॉर्ड देखें।|Team ki help chahiye. Reply aur record dekhein.|மனித உதவி தேவை. பதிலையும் பதிவையும் பார்க்கவும்.",
    meaning: "Likely intent|संभावित मंशा|Likely intent|சாத்தியமான நோக்கம்",
    none: "No customer reply yet.|अभी जवाब नहीं आया।|Abhi reply nahi aaya.|இன்னும் பதில் இல்லை.",
    handoff: "Asking for a person.|टीम से बात करना चाहते हैं।|Agent se baat karni hai.|மனித உதவி கேட்கிறார்.",
    prepaid: "Asking about online payment.|ऑनलाइन भुगतान।|Online payment.|ஆன்லைன் பணம்.",
    rto: "Possible return request. Verify first.|वापसी का अनुरोध हो सकता है।|Return ho sakta hai.|திருப்ப விரும்பலாம்.",
    timing: "Discussing a delivery day or time.|दिन या समय की बात है।|Date ya time ki baat hai.|நாள் அல்லது நேரம் பற்றி.",
    negative: "A possible refusal or correction.|मना करना या सुधार।|Mana ya correction.|மறுப்பு அல்லது திருத்தம்.",
    positive: "An affirmative phrase. Check for conditions before treating it as approval.|सहमति जैसा जवाब। शर्तें जाँचें।|Haan jaisa reply. Conditions dekhein.|ஒப்புதல் போல் உள்ளது. நிபந்தனைகளைச் சரிபார்க்கவும்.",
    unclear: "Unclear. Ask the customer to clarify.|स्पष्ट नहीं। फिर पूछें।|Clear nahi hai. Dobara poochhein.|தெளிவில்லை. மீண்டும் கேளுங்கள்.",
  };
  const t = k => Object.hasOwn(lines,k) ? lines[k].split("|")[$("coLang").selectedIndex] : "";
  const move = () => window.gsap && !calm.matches;
  let lastCase, pending, motion;
  const make = (type, text, cls="") => {
    const el = document.createElement(type);
    el.textContent = text;
    el.className = cls;
    return el;
  };
  function artwork() {
    const ns = "http://www.w3.org/2000/svg";
    const art = document.createElementNS(ns, "svg");
    art.setAttribute("viewBox", "0 0 400 100");
    art.setAttribute("aria-hidden", "true");
    art.classList.add("coWave");
    for (let i=0; i<18; i++) {
      const path=document.createElementNS(ns,"path");
      const a=i*2.8;
      path.setAttribute("d", "M-12 53 C90 "+(55-a)+" 106 "+(125-a*2.25)+" 194 "+(62-a/2)+" S298 "+(6+a*2)+" 416 50");
      path.setAttribute("stroke", i<6 ? "#e19634" : i<12 ? "#7a5bd9" : "#2840c9");
      path.setAttribute("opacity", ".48");
      art.append(path);
    }
    return art;
  }
  function bubble(str, mine=false) {
    const el = make("article",str,mine ? "coMe" : "");
    log.append(el);
    while (log.children.length > 24) log.firstChild.remove();
    log.scrollTop = log.scrollHeight;
    return el;
  }
  function render(d) {
    if (d.metrics) {
      if (d.topic === "cost") return d.metrics.cost == null ? t("unknown") : t("cost")+" · ₹"+d.metrics.cost;
      return ["total","resolved","verified_reattempts","delivered","returns"].map(k=>t(k)+" · "+d.metrics[k]).join("\n");
    }
    if (d.count !== undefined) return (d.topic === "silent" ? t("quiet") : t("waiting"))+" · "+d.count;
    if (d.meaning) return t("meaning")+"\n"+t(d.meaning);
    if (d.step) return "••"+d.tail+" · "+(t(d.reason)||t("unclear"))+"\n\n"+t(d.step);
    return t(d.topic) || t("guide");
  }
  function lock(value) {
    $("coSend").disabled = value;
    for (const el of picks.children) el.disabled = value;
    log.setAttribute("aria-busy",String(value));
  }
  async function ask(q) {
    if (pending || !q.trim()) return;
    const controller = new AbortController();
    pending = controller;
    const timer = setTimeout(()=>controller.abort(),12000);
    lock(true);
    if (input.value.trim() === q) input.value = "";
    if (log.querySelector(".coHello")) log.replaceChildren();
    bubble(q,true);
    const el = bubble("Checking the desk…");
    const pulse = move() && gsap.to(".coMark i",{rotation:180,repeat:-1,ease:"power2.inOut",duration:1.1});
    try {
      const d = await request(ops+"copilot",{body:{question:q,conversation_id:cid || null},signal:controller.signal});
      if (pending !== controller || cid !== lastCase) return;
      el.textContent = render(d);
      for (const row of d.links) {
        const b = make("button","••"+row.tail+" · "+(t(row.reason)||"Open shipment")+" →");
        b.onclick = () => {box.close(); showTab("all"); open_(row.cid);};
        el.append(b);
      }
      const source = d.step ? "Shipment record" : d.count !== undefined ? "Queue · up to 5 shown" : d.metrics ? "All desk cases" : "Desk guide";
      el.append(make("small",(d.model ? "GPT-OSS 20B" : "Local")+" · "+source));
      enter(el, {transform:"translateY(5px)"});
    } catch {
      el.textContent = "Unable to check the desk. Please try again.";
      const retry = make("button","Retry");
      retry.onclick = () => ask(q);
      el.append(retry);
    } finally {
      clearTimeout(timer);
      if (pulse) pulse.revert();
      if (pending === controller) {
        pending = null;
        lock(false);
        log.scrollTop = Math.min(el.offsetTop-log.offsetTop,log.scrollHeight);
      }
    }
  }
  function reset() {
    pending?.abort();
    pending = null;
    input.value = "";
    log.replaceChildren(artwork(),make("div",t("welcome"),"coHello"));
    picks.replaceChildren();
    const highlight = cid ? ["case","priority","message"] : ["priority","performance","silent"];
    for (const k of [...highlight,...(cid ? ["silent","performance","cost"] : ["cost","guide"])]) {
      const q = k==="guide" ? "How to use the demo" : t(k);
      const tile = highlight.includes(k);
      const b = make("button",q,tile?"coTile":"");
      if (tile) b.append(make("span","", "coArrow"));
      b.onclick = () => ask(q);
      (tile ? log : picks).append(b);
    }
    // After the welcome view, keep the shortcut questions available.
    for (const k of highlight) {
      const b = make("button",t(k),"coRepeat");
      b.onclick = () => ask(t(k));
      picks.append(b);
    }
    lock(false);
  }
  function fitViewport() {
    if (!box.open || !window.visualViewport) return;
    const v = visualViewport;
    const keyboard = window.innerHeight - v.height - v.offsetTop;
    if (keyboard > 90) {
      box.style.bottom = keyboard+"px";
      box.style.height = Math.max(180,v.height-12)+"px";
      box.classList.add("coTyping");
    } else {
      box.style.removeProperty("bottom");
      box.style.removeProperty("height");
      box.classList.remove("coTyping");
    }
  }
  window.visualViewport?.addEventListener("resize",fitViewport);
  function reveal() {
    if (lastCase !== cid) reset();
    lastCase = cid;
    $("coScope").textContent = current?.shipment?.awb ? "Shipment ••"+current.shipment.awb.slice(-4) : "All desk cases";
    box.showModal();
    fitViewport();
    if (wide.matches) input.focus();
    if (move()) {
      motion = gsap.timeline({defaults:{ease:"power3.out",clearProps:"transform,opacity"}});
      motion.from(box,{y:22,scale:.94,opacity:0,duration:.36});
      const cards = log.querySelectorAll(".coTile");
      if (cards.length) {
        motion.from(cards,{y:12,opacity:0,duration:.29,stagger:.055},.1)
          .from(".coWave path",{scaleY:.2,transformOrigin:"50% 50%",stagger:.018,duration:.64},.05);
      }
    }
  }
  $("askRelay").onclick = $("askInline").onclick = reveal;
  $("coClear").onclick = reset;
  $("coLang").onchange = () => {
    const draft = input.value;
    reset();
    input.value = draft;
  };
  $("coForm").onsubmit = e => {e.preventDefault(); ask(input.value.trim());};
  box.addEventListener("close",()=>{
    motion?.progress(1).kill();
    if (pending) reset();
  });
  $("askRelay").addEventListener("pointerenter",()=>{
    if (move()) gsap.fromTo("#askRelay span",{rotation:0},{rotation:180,duration:.5,ease:"power3.out",overwrite:true});
  });
  new MutationObserver(() => {
    if ($("main").hidden) { if (box.open) box.close(); reset(); }
  }).observe($("main"),{attributes:true,attributeFilter:["hidden"]});
  window.addEventListener("relay-case-change",()=>{ if (box.open) box.close(); reset(); });
})();
