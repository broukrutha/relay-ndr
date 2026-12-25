/* A report is data only. No model text or HTML is ever inserted into the desk. */
(() => {
  const box = $("copilot"), log = $("coLog"), input = $("coInput"), picks = $("coPicks");
  const lines = {
    welcome: "What would you like to check?|क्या देखना है?|Kya dekhna hai?|எதைப் பார்க்க விரும்புகிறீர்கள்?",
    case: "Why did this fail?|डिलीवरी क्यों रुकी?|Delivery kyun ruki?|டெலிவரி ஏன் தடைப்பட்டது?",
    priority: "Who needs help first?|पहले किसे देखें?|Pehle kise dekhein?|யாருக்கு முதலில் உதவ வேண்டும்?",
    silent: "No replies|जवाब नहीं मिला|Reply nahi aaya|பதில் இல்லை",
    disputed: "Who says nobody came?|किसने कहा कि कोई नहीं आया?|Kaun bola ki koi nahi aaya?|யாரும் வரவில்லை என்று சொன்னவர்கள் யார்?",
    performance: "Desk stats|कितने केस हैं?|Kitne resolved?|எத்தனை பதிவுகள்?",
    message: "Explain last message|अंतिम संदेश समझाएँ|Last message samjhao|கடைசி செய்தி என்ன?",
    cost: "Cost per rescued shipment|हर बचाई गई डिलीवरी का खर्च|Har rescue ka kharcha|மீட்கப்பட்ட ஒரு டெலிவரிக்கான செலவு",
    guide: "Select a shipment to see why delivery failed. Use Take over to reply. Check in TMS verifies the latest result.|केस चुनें। Take over से जवाब दें। Check in TMS से नतीजा जाँचें।|Case chunein. Take over karein. Check in TMS se result dekhein.|ஒரு பதிவைத் தேர்ந்தெடுக்கவும். Take over மூலம் உதவவும். Check in TMS மூலம் முடிவைப் பார்க்கவும்.",
    period: "Only all-time desk totals are available here. Choose Desk stats to see them.|यहाँ सिर्फ कुल आँकड़े हैं।|Sirf all-time stats hain.|மொத்த புள்ளிவிவரங்கள் மட்டுமே உள்ளன.",
    readonly: "I can explain a case. Changes require confirmation on the desk.|बदलाव के लिए डेस्क इस्तेमाल करें।|Changes desk se karein.|மாற்றங்களுக்கு டெஸ்க்கைப் பயன்படுத்தவும்.",
    select: "Open a shipment first, then ask again.|पहले एक केस चुनें।|Pehle case chunein.|முதலில் ஒரு பதிவைத் தேர்ந்தெடுக்கவும்.",
    waiting: "Cases needing a person|टीम की मदद चाहिए|Team ki madad chahiye|மனித உதவி தேவை",
    quiet: "Open chats without a reply|बिना जवाब की खुली चैट|Open chats bina reply|பதில் இல்லாத உரையாடல்கள்",
    nobody: "Customers who say nobody came or called|ग्राहक जो कहते हैं कि कोई नहीं आया|Customers jo bolte hain koi nahi aaya|யாரும் வரவில்லை என்று சொல்லும் வாடிக்கையாளர்கள்",
    total: "All cases|कुल केस|Total cases|மொத்தம்",
    resolved: "Resolved|हल हुए|Resolved|தீர்வு",
    verified_reattempts: "Verified reattempts|दोबारा डिलीवरी तय|Reattempts booked|மறுமுயற்சி உறுதி",
    delivered: "Delivered after NDR|बाद में डिलीवर हुए|Baad mein delivered|பின்னர் வழங்கப்பட்டவை",
    returns: "Returns|वापसी|Returns|திரும்பியவை",
    unknown: "There is no booked delivery to work out a cost from yet.|अभी कोई डिलीवरी तय नहीं हुई है, इसलिए खर्च नहीं बता सकते।|Abhi koi delivery book nahi hui, isliye kharcha nahi bata sakte.|இன்னும் எந்த டெலிவரியும் பதிவாகவில்லை. அதனால் செலவைக் கணக்கிட முடியாது.",
    estimate: "This is an estimate from messages, model use and your team’s time. An open booking counts as 70% delivered.|यह अनुमान है: संदेश, मॉडल और टीम के समय का खर्च। तय डिलीवरी को 70% गिना गया है।|Yeh estimate hai: messages, model aur team ka time. Booked delivery 70% gini gayi hai.|இது ஒரு மதிப்பீடு: செய்திகள், மாடல், குழுவின் நேரம். பதிவான டெலிவரி 70% எனக் கணக்கிடப்படுகிறது.",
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
  function bubble(str, mine=false) {
    const el = make("article",str,mine ? "coMe" : "");
    log.append(el);
    while (log.children.length > 24) log.firstChild.remove();
    log.scrollTop = log.scrollHeight;
    return el;
  }
  function render(d) {
    if (d.metrics) {
      if (d.topic === "cost") {
        const { cost, estimate } = d.metrics;
        if (cost == null && estimate == null) return t("unknown");
        return t("cost") + " · ₹" + (cost ?? estimate) + (cost == null ? "\n" + t("estimate") : "");
      }
      return ["total","resolved","verified_reattempts","delivered","returns"].map(k=>t(k)+" · "+d.metrics[k]).join("\n");
    }
    if (d.count !== undefined) return t({silent:"quiet",disputed:"nobody"}[d.topic] || "waiting")+" · "+d.count;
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
    try {
      const d = await request(ops+"copilot",{body:{question:q,conversation_id:cid || null},signal:controller.signal});
      if (pending !== controller || cid !== lastCase) return;
      el.textContent = render(d);
      for (const row of d.links) {
        const b = make("button","••"+row.tail+" · "+(t(row.reason)||"Open shipment"));
        b.onclick = () => {box.close(); showTab("all"); open_(row.cid);};
        el.append(b);
      }
      const source = d.step ? "the shipment record" : d.count !== undefined ? "the queue, up to 5 shown" : d.metrics ? "all desk cases" : "the desk guide";
      el.append(make("small","From "+source+(d.model ? ". Question read by AI" : "")));
      enter(el, {transform:"translateY(5px)"});
    } catch {
      el.textContent = "Unable to check the desk. Please try again.";
      const retry = make("button","Retry");
      retry.onclick = () => ask(q);
      el.append(retry);
    } finally {
      clearTimeout(timer);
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
    log.replaceChildren(make("div",t("welcome"),"coHello"));
    picks.replaceChildren();
    const highlight = cid ? ["case","priority","message"] : ["priority","performance","silent"];
    for (const k of [...highlight,...(cid ? ["silent","performance","cost"] : ["disputed","cost","guide"])]) {
      const q = k==="guide" ? "How to use the demo" : t(k);
      const tile = highlight.includes(k);
      const b = make("button",q,tile?"coTile":"");
      if (tile) b.insertAdjacentHTML("beforeend",icon("i-more"));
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
      motion.from(box,{y:16,scale:.98,opacity:0,duration:.3});
      const cards = log.querySelectorAll(".coTile");
      if (cards.length) {
        motion.from(cards,{y:8,opacity:0,duration:.26,stagger:.04},.08);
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
  new MutationObserver(() => {
    if ($("main").hidden) { if (box.open) box.close(); reset(); }
  }).observe($("main"),{attributes:true,attributeFilter:["hidden"]});
  window.addEventListener("relay-case-change",()=>{ if (box.open) box.close(); reset(); });
})();
