import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, type Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { PortalShell } from "./PortalShell";
import "./home.css";

interface SlideCopy {
  badge: string;
  title: string;
  body: string;
  cta: string;
  to: string;
  meta: string;
}

interface StepItem {
  num: string;
  title: string;
  desc: string;
}

interface CapabilityItem {
  tag: string;
  title: string;
  desc: string;
  icon: string;
}

interface Copy {
  tilePost: string;
  tilePostSub: string;
  tileTrack: string;
  tileTrackSub: string;
  tileRemind: string;
  tileRemindSub: string;
  quickCall: string;
  quickSevak: string;
  quickLogin: string;
  howHeading: string;
  howSub: string;
  howCta: string;
  aboutHeading: string;
  aboutLead: string;
  aboutP1: string;
  aboutP2: string;
  aboutMore: string;
  capHeading: string;
  dashHeading: string;
  dashSub: string;
  dashCategories: string;
  dashLedger: string;
  dashDomain: string;
  dashFallback: string;
  dashView: string;
  resPost: string;
  resTrack: string;
  resApp: string;
  resOfficer: string;
  pause: string;
  play: string;
  close: string;
  manualTitle: string;
  manualSteps: string[];
  appTitle: string;
  appBody: string;
  registerTop: string;
  trackTop: string;
  slides: SlideCopy[];
  steps: StepItem[];
  capabilities: CapabilityItem[];
}

const I = {
  post: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5M15 17l3-3 2 2-3 3",
  track: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h7M14 2v6h6M16.5 17.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 20l2.5 2.5",
  remind: "M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l2.5 2.5M5 3L2 6M22 6l-3-3",
  briefcase: "M4 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2zM9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2",
  phone: "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z",
  bot: "M12 8V4M8 4h8M6 10h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM9.5 15h.01M14.5 15h.01",
  user: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  smartphone: "M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM12 18h.01",
  pause: "M10 4v16M14 4v16",
  play: "M6 4l14 8-14 8z",
  close: "M6 6l12 12M18 6L6 18",
  arrowRight: "M5 12h14M13 6l6 6-6 6",
  shield: "M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z",
  globe: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z",
  lock: "M5 11h14v10H5zM8 11V7a4 4 0 0 1 8 0v4",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  check: "M9 12l2 2 4-4M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z",
};

const COPY: Record<Lang, Copy> = {
  en: {
    tilePost: "Post Grievance",
    tilePostSub: "Text, voice or photo intake",
    tileTrack: "Track Grievances Status",
    tileTrackSub: "Token status & SLA estimate",
    tileRemind: "Send Reminder",
    tileRemindSub: "Follow up or escalate overdue case",
    quickCall: "Seva Sathi Voice Call",
    quickSevak: "Sevak AI Assistant",
    quickLogin: "Citizen Login",
    howHeading: "How It Works",
    howSub: "Four transparent stages from filing to verified closure.",
    howCta: "File a Complaint",
    aboutHeading: "ABOUT GRIEVANCE REDRESSAL PORTAL",
    aboutLead: "One stop platform for citizens of Nanded district to register, track and verify grievance redressal.",
    aboutP1: "Complaints filed in Marathi, Hindi or English by text, voice call or photo are automatically categorised and routed to the right department with an estimated resolution timeline.",
    aboutP2: "Every action is recorded in a tamper evident SHA-256 audit ledger. Citizens can confirm or dispute closures, and sensitive cases remain protected under Shield Mode privacy.",
    aboutMore: "Open User Guide",
    capHeading: "KEY PORTAL CAPABILITIES",
    dashHeading: "DASHBOARD",
    dashSub: "Public system coverage across the active domain. Detailed heatmaps and analytics open after Officer Login.",
    dashCategories: "Grievance Categories Covered",
    dashLedger: "Audited Ledger Events",
    dashDomain: "Active Domain",
    dashFallback: "Connect the backend on port 8000 for live counts.",
    dashView: "Officer Console",
    resPost: "Post Grievance",
    resTrack: "Track Status",
    resApp: "Mobile App",
    resOfficer: "Officer Login",
    pause: "Pause",
    play: "Play",
    close: "Close",
    manualTitle: "How to use Nyaya Setu",
    manualSteps: [
      "Choose Post Grievance to file a complaint by typing, speaking in Marathi/Hindi/English, or attaching a photo.",
      "Prefer speaking on a call? Open Seva Sathi Voice Call to register or track hands free without filling any form.",
      "Save the generated grievance ID (and private token for confidential cases) to check status and estimated resolution time on Track Grievance.",
      "Use Send Reminder on overdue cases to follow up, and confirm or dispute the closure after an officer uploads proof.",
    ],
    appTitle: "Nyaya Setu Mobile App (Expo Go)",
    appBody: "The companion citizen app provides mobile filing, tracking and Seva Sathi calling over the same backend. Start the mobile server on your computer and scan the QR code in Expo Go on the same Wi-Fi.",
    registerTop: "Post Grievance",
    trackTop: "Track Grievance",
    slides: [
      {
        badge: "Multilingual AI Intake",
        title: "Register grievances in Marathi, Hindi or English",
        body: "Describe your issue in text, voice or with a photo. Smart classification routes your complaint to the right department while protecting personal details.",
        cta: "Post a Grievance",
        to: "/citizen",
        meta: "30 district categories · 20 departments",
      },
      {
        badge: "Live Voice Service",
        title: "Speak directly with Seva Sathi",
        body: "No forms required before calling. Register a new complaint or check status naturally by voice in Hindi, Marathi or English.",
        cta: "Open Voice Call",
        to: "/call",
        meta: "Hands free audio · Multilingual support",
      },
      {
        badge: "Transparent Redressal",
        title: "Track status, SLA estimates and audited updates",
        body: "Follow every stage from submission to verified closure. Every AI recommendation and officer action is logged in a SHA-256 hash chain.",
        cta: "Track Grievance",
        to: "/track",
        meta: "Shield Mode privacy · Citizen dispute reopen",
      },
    ],
    steps: [
      {
        num: "01",
        title: "Describe your issue",
        desc: "File in Marathi, Hindi or English by typing, speaking, calling Seva Sathi, or attaching a photo.",
      },
      {
        num: "02",
        title: "Smart routing & privacy guard",
        desc: "AI suggests the department and category; confidential cases automatically activate Shield Mode.",
      },
      {
        num: "03",
        title: "SLA tracking & escalation",
        desc: "Assigned officers act within the SLA window while the watchdog tracks overdue milestones.",
      },
      {
        num: "04",
        title: "Citizen confirms closure",
        desc: "Review officer resolution proof and either confirm closure or dispute to reopen the case.",
      },
    ],
    capabilities: [
      {
        tag: "Intake",
        title: "Multilingual Voice & Photo Filing",
        desc: "Submit in Marathi, Hindi or English with live voice input and optional photo category suggestions.",
        icon: I.globe,
      },
      {
        tag: "Privacy",
        title: "Shield Mode Protection",
        desc: "Sensitive cases hide description and GPS from the public and require a one time private token.",
        icon: I.lock,
      },
      {
        tag: "Timeliness",
        title: "SLA Watchdog & Delay Estimates",
        desc: "See target resolution dates, overdue escalation alerts, and follow up reminders in real time.",
        icon: I.clock,
      },
      {
        tag: "Trust",
        title: "SHA-256 Tamper Evident Ledger",
        desc: "Every AI recommendation and officer decision is chained cryptographically for full accountability.",
        icon: I.check,
      },
    ],
  },
  hi: {
    tilePost: "शिकायत दर्ज करें",
    tilePostSub: "टेक्स्ट, आवाज़ या फ़ोटो से",
    tileTrack: "शिकायत की स्थिति देखें",
    tileTrackSub: "टोकन स्थिति व अनुमानित समय",
    tileRemind: "रिमाइंडर भेजें",
    tileRemindSub: "लंबित मामले की जाँच व एस्केलेशन",
    quickCall: "सेवा साथी वॉइस कॉल",
    quickSevak: "सेवक AI सहायक",
    quickLogin: "नागरिक लॉगिन",
    howHeading: "यह कैसे काम करता है",
    howSub: "दर्ज करने से लेकर सत्यापित समाधान तक 4 पारदर्शी चरण।",
    howCta: "शिकायत दर्ज करें",
    aboutHeading: "शिकायत निवारण पोर्टल के बारे में",
    aboutLead: "नांदेड़ जिले के नागरिकों के लिए शिकायत दर्ज करने, ट्रैक करने और समाधान सत्यापित करने का एकीकृत मंच।",
    aboutP1: "मराठी, हिंदी या अंग्रेज़ी में टेक्स्ट, वॉइस कॉल या फ़ोटो से दर्ज शिकायतें स्वतः वर्गीकृत होकर अनुमानित समय सीमा के साथ संबंधित विभाग को भेजी जाती हैं।",
    aboutP2: "प्रत्येक कार्यवाही SHA-256 ऑडिट लेजर में दर्ज होती है। नागरिक समाधान की पुष्टि या आपत्ति कर सकते हैं, और संवेदनशील मामले Shield Mode में सुरक्षित रहते हैं।",
    aboutMore: "उपयोगकर्ता मार्गदर्शिका खोलें",
    capHeading: "मुख्य पोर्टल सुविधाएँ",
    dashHeading: "डैशबोर्ड",
    dashSub: "सक्रिय डोमेन की सार्वजनिक जानकारी। विस्तृत हीटमैप और विश्लेषण अधिकारी लॉगिन के बाद खुलते हैं।",
    dashCategories: "शिकायत श्रेणियाँ",
    dashLedger: "ऑडिट लेजर प्रविष्टियाँ",
    dashDomain: "सक्रिय डोमेन",
    dashFallback: "लाइव आँकड़ों के लिए पोर्ट 8000 पर बैकएंड चलाएँ।",
    dashView: "अधिकारी कंसोल",
    resPost: "शिकायत दर्ज करें",
    resTrack: "स्थिति देखें",
    resApp: "मोबाइल ऐप",
    resOfficer: "अधिकारी लॉगिन",
    pause: "रोकें",
    play: "चलाएँ",
    close: "बंद करें",
    manualTitle: "न्याय सेतु का उपयोग कैसे करें",
    manualSteps: [
      "टेक्स्ट, मराठी/हिंदी/अंग्रेज़ी आवाज़ या फ़ोटो से शिकायत दर्ज करने के लिए शिकायत दर्ज करें चुनें।",
      "फ़ॉर्म भरे बिना बोलकर दर्ज करने या स्थिति जानने के लिए सेवा साथी वॉइस कॉल खोलें।",
      "प्राप्त शिकायत संख्या (और गोपनीय मामलों के लिए निजी टोकन) संभालकर रखें और स्थिति देखें में ट्रैक करें।",
      "लंबित मामलों के लिए रिमाइंडर देखें और समाधान प्रमाण अपलोड होने के बाद पुष्टि या आपत्ति दर्ज करें।",
    ],
    appTitle: "न्याय सेतु मोबाइल ऐप (Expo Go)",
    appBody: "मोबाइल ऐप से आप फ़ोन से शिकायत दर्ज कर सकते हैं, स्थिति देख सकते हैं और सेवा साथी से बात कर सकते हैं। उसी Wi-Fi पर Expo Go में QR कोड स्कैन करें।",
    registerTop: "शिकायत दर्ज करें",
    trackTop: "स्थिति देखें",
    slides: [
      {
        badge: "बहुभाषी AI पंजीकरण",
        title: "मराठी, हिंदी या अंग्रेज़ी में शिकायत दर्ज करें",
        body: "टेक्स्ट, आवाज़ या फ़ोटो के ज़रिए अपनी समस्या बताएं। स्मार्ट वर्गीकरण शिकायत को सही विभाग तक पहुँचाता है।",
        cta: "शिकायत दर्ज करें",
        to: "/citizen",
        meta: "30 जिला श्रेणियाँ · 20 विभाग",
      },
      {
        badge: "लाइव वॉइस सेवा",
        title: "सेवा साथी से सीधे बात करें",
        body: "कॉल से पहले किसी फ़ॉर्म की ज़रूरत नहीं। बोलकर नई शिकायत दर्ज करें या स्थिति जानें।",
        cta: "वॉइस कॉल खोलें",
        to: "/call",
        meta: "हैंड्स-फ़्री ऑडियो · बहुभाषी सहायता",
      },
      {
        badge: "पारदर्शी निवारण",
        title: "स्थिति, SLA समय और ऑडिट रिकॉर्ड देखें",
        body: "हर चरण की जानकारी ट्रैक करें। हर निर्णय SHA-256 हैश चेन में सुरक्षित दर्ज होता है।",
        cta: "स्थिति ट्रैक करें",
        to: "/track",
        meta: "Shield Mode गोपनीयता · पुनः खोलने की सुविधा",
      },
    ],
    steps: [
      { num: "01", title: "समस्या बताएं", desc: "मराठी, हिंदी या अंग्रेज़ी में लिखकर, बोलकर या फ़ोटो जोड़कर शिकायत दर्ज करें।" },
      { num: "02", title: "स्मार्ट रूटिंग व गोपनीयता", desc: "AI सही विभाग सुझाता है; संवेदनशील मामले स्वतः Shield Mode में सुरक्षित होते हैं।" },
      { num: "03", title: "SLA निगरानी व एस्केलेशन", desc: "अधिकारी समय सीमा में कार्यवाही करते हैं और विलंब पर स्वतः चेतावनी मिलती है।" },
      { num: "04", title: "नागरिक पुष्टि या आपत्ति", desc: "समाधान प्रमाण देखकर केस बंद करने की पुष्टि करें या फिर से खोलें।" },
    ],
    capabilities: [
      { tag: "पंजीकरण", title: "बहुभाषी आवाज़ व फ़ोटो सुविधा", desc: "मराठी, हिंदी या अंग्रेज़ी में लाइव आवाज़ और फ़ोटो आधारित श्रेणी सुझाव।", icon: I.globe },
      { tag: "गोपनीयता", title: "Shield Mode सुरक्षा", desc: "संवेदनशील मामलों का विवरण व GPS सार्वजनिक रूप से छिपा रहता है।", icon: I.lock },
      { tag: "समयबद्धता", title: "SLA निगरानी व अनुमानित समय", desc: "अपेक्षित समाधान तारीख, एस्केलेशन अलर्ट और रिमाइंडर की रियल-टाइम जानकारी।", icon: I.clock },
      { tag: "विश्वास", title: "SHA-256 ऑडिट लेजर", desc: "हर AI सुझाव और अधिकारी कार्यवाही सुरक्षित रूप से हैश चेन में दर्ज।", icon: I.check },
    ],
  },
  mr: {
    tilePost: "तक्रार नोंदवा",
    tilePostSub: "मजकूर, आवाज किंवा फोटोद्वारे",
    tileTrack: "तक्रारीची स्थिती पहा",
    tileTrackSub: "टोकन स्थिती व अंदाजित वेळ",
    tileRemind: "स्मरणपत्र पाठवा",
    tileRemindSub: "प्रलंबित तक्रारीचा पाठपुरावा",
    quickCall: "सेवा साथी व्हॉइस कॉल",
    quickSevak: "सेवक AI सहाय्यक",
    quickLogin: "नागरिक लॉगिन",
    howHeading: "हे कसे कार्य करते",
    howSub: "नोंदणीपासून पडताळलेल्या निवारणापर्यंत ४ पारदर्शक टप्पे.",
    howCta: "तक्रार नोंदवा",
    aboutHeading: "तक्रार निवारण पोर्टलबद्दल",
    aboutLead: "नांदेड जिल्ह्यातील नागरिकांसाठी तक्रार नोंदणी, पाठपुरावा आणि निवारण पडताळणीचे एकसंध पोर्टल.",
    aboutP1: "मराठी, हिंदी किंवा इंग्रजीत मजकूर, व्हॉइस कॉल किंवा फोटोद्वारे नोंदवलेल्या तक्रारी आपोआप वर्गीकृत होऊन अंदाजित कालावधीसह योग्य विभागाकडे पाठवल्या जातात.",
    aboutP2: "प्रत्येक कृती SHA-256 ऑडिट लेजरमध्ये नोंदवली जाते. नागरिक निवारणाची पुष्टी किंवा हरकत घेऊ शकतात आणि संवेदनशील तक्रारी Shield Mode मध्ये सुरक्षित राहतात.",
    aboutMore: "वापरकर्ता मार्गदर्शिका उघडा",
    capHeading: "मुख्य पोर्टल वैशिष्ट्ये",
    dashHeading: "डॅशबोर्ड",
    dashSub: "सक्रिय क्षेत्राची सार्वजनिक माहिती. सविस्तर नकाशा व विश्लेषण अधिकारी लॉगिननंतर उघडतात.",
    dashCategories: "तक्रार प्रकार",
    dashLedger: "ऑडिट लेजर नोंदी",
    dashDomain: "सक्रिय डोमेन",
    dashFallback: "थेट आकडेवारीसाठी पोर्ट 8000 वर बॅकएंड सुरू करा.",
    dashView: "अधिकारी कन्सोल",
    resPost: "तक्रार नोंदवा",
    resTrack: "स्थिती पहा",
    resApp: "मोबाइल अ‍ॅप",
    resOfficer: "अधिकारी लॉगिन",
    pause: "थांबवा",
    play: "सुरू करा",
    close: "बंद करा",
    manualTitle: "न्याय सेतू कसे वापरावे",
    manualSteps: [
      "मजकूर, मराठी/हिंदी/इंग्रजी आवाज किंवा फोटोद्वारे तक्रार देण्यासाठी तक्रार नोंदवा निवडा.",
      "फॉर्म न भरता बोलून तक्रार देण्यासाठी किंवा स्थिती तपासण्यासाठी सेवा साथी व्हॉइस कॉल उघडा.",
      "मिळालेला तक्रार क्रमांक (व गोपनीय प्रकरणासाठी खासगी टोकन) जतन करून स्थिती पहा मध्ये तपासा.",
      "प्रलंबित प्रकरणासाठी पाठपुरावा करा आणि निवारण पुराव्यानंतर पुष्टी किंवा हरकत नोंदवा.",
    ],
    appTitle: "न्याय सेतू मोबाइल अ‍ॅप (Expo Go)",
    appBody: "सहकारी मोबाइल अ‍ॅपद्वारे नागरिक तक्रार नोंदणी, स्थिती तपासणी आणि सेवा साथी कॉल वापरू शकतात. एकाच Wi-Fi वर Expo Go मध्ये QR कोड स्कॅन करा.",
    registerTop: "तक्रार नोंदवा",
    trackTop: "स्थिती पहा",
    slides: [
      {
        badge: "बहुभाषिक AI नोंदणी",
        title: "मराठी, हिंदी किंवा इंग्रजीत तक्रार नोंदवा",
        body: "मजकूर, आवाज किंवा फोटोद्वारे तुमची अडचण सांगा. स्मार्ट वर्गीकरण तक्रार योग्य विभागाकडे पाठवते.",
        cta: "तक्रार नोंदवा",
        to: "/citizen",
        meta: "30 जिल्हा प्रकार · 20 विभाग",
      },
      {
        badge: "थेट व्हॉइस सेवा",
        title: "सेवा साथीशी थेट बोला",
        body: "कॉलपूर्वी कोणताही फॉर्म भरण्याची गरज नाही. बोलून नवी तक्रार नोंदवा किंवा स्थिती विचारा.",
        cta: "व्हॉइस कॉल उघडा",
        to: "/call",
        meta: "हँड्स-फ्री ऑडिओ · बहुभाषिक मदत",
      },
      {
        badge: "पारदर्शक निवारण",
        title: "स्थिती, SLA वेळ आणि ऑडिट नोंदी पहा",
        body: "नोंदणीपासून पुष्टीपर्यंत प्रत्येक टप्पा पहा. सर्व कृती SHA-256 हॅश साखळीत सुरक्षित राहतात.",
        cta: "स्थिती तपासा",
        to: "/track",
        meta: "Shield Mode गोपनीयता · पुनर्उघडण्याची सोय",
      },
    ],
    steps: [
      { num: "01", title: "तुमची समस्या सांगा", desc: "मराठी, हिंदी किंवा इंग्रजीत टाईप करून, बोलून किंवा फोटो जोडून तक्रार नोंदवा." },
      { num: "02", title: "स्मार्ट रूटिंग व गोपनीयता", desc: "AI योग्य विभाग सुचवते; संवेदनशील प्रकरणे Shield Mode मध्ये सुरक्षित राहतात." },
      { num: "03", title: "SLA देखरेख व पाठपुरावा", desc: "अधिकारी वेळेत कार्यवाही करतात व विलंब झाल्यास सूचना पाठवली जाते." },
      { num: "04", title: "नागरिक पुष्टी किंवा हरकत", desc: "निवारण पुरावा पाहून तक्रार बंद करण्याची पुष्टी करा किंवा पुन्हा उघडा." },
    ],
    capabilities: [
      { tag: "नोंदणी", title: "बहुभाषिक आवाज व फोटो नोंदणी", desc: "मराठी, हिंदी किंवा इंग्रजीत थेट आवाज आणि फोटोवरून प्रकार सूचना.", icon: I.globe },
      { tag: "गोपनीयता", title: "Shield Mode सुरक्षा", desc: "संवेदनशील तक्रारींचा तपशील व GPS सार्वजनिकपणे लपवलेले राहतात.", icon: I.lock },
      { tag: "वेळेवर", title: "SLA देखरेख व अंदाजित वेळ", desc: "अंदाजित निवारण तारीख, वाढीव इशारे आणि पाठपुरावा सुविधा.", icon: I.clock },
      { tag: "विश्वास", title: "SHA-256 ऑडिट लेजर", desc: "प्रत्येक AI सूचना आणि अधिकारी निर्णय हॅश साखळीत सुरक्षित नोंदवले जातात.", icon: I.check },
    ],
  },
};

function PortalIcon({ path, size = 20 }: { path: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={path} />
    </svg>
  );
}

function Modal({ title, onClose, closeLabel, children }: { title: string; onClose: () => void; closeLabel: string; children: ReactNode }) {
  return (
    <div className="ns-modal-backdrop" role="dialog" aria-modal="true" aria-label={title} onClick={onClose}>
      <div className="w-full max-w-lg rounded-2xl bg-white p-6 text-[#1e242b] shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-[#e2e5ea] pb-3">
          <h3 className="text-lg font-bold">{title}</h3>
          <button type="button" onClick={onClose} aria-label={closeLabel} className="rounded-lg p-1 text-[#4b5563] hover:bg-[#f3f4f6]">
            <PortalIcon path={I.close} />
          </button>
        </div>
        <div className="mt-4 space-y-3 text-sm leading-relaxed text-[#374151]">{children}</div>
      </div>
    </div>
  );
}

export function Home() {
  const [lang] = useLang();
  const c = COPY[lang];

  const [slideIdx, setSlideIdx] = useState(0);
  const [paused, setPaused] = useState(false);
  const [infoModal, setInfoModal] = useState<"manual" | "app" | null>(null);
  const [chatOpen, setChatOpen] = useState(false);

  const [stats, setStats] = useState<{ domain?: string; categories?: number; ledgerEvents?: number; ok: boolean }>({ ok: false });

  useEffect(() => {
    let alive = true;
    Promise.allSettled([api.health(), api.categories(), api.head()]).then(([h, cats, head]) => {
      if (!alive) return;
      setStats({
        domain: h.status === "fulfilled" ? h.value.domain : undefined,
        categories: cats.status === "fulfilled" ? cats.value.length : undefined,
        ledgerEvents: head.status === "fulfilled" ? head.value.seq : undefined,
        ok: h.status === "fulfilled" || cats.status === "fulfilled" || head.status === "fulfilled",
      });
    });
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    if (paused) return;
    const t = window.setInterval(() => setSlideIdx((i) => (i + 1) % c.slides.length), 6000);
    return () => window.clearInterval(t);
  }, [paused, c.slides.length]);

  const slide = c.slides[slideIdx % c.slides.length];

  return (
    <PortalShell active="home" chatOpen={chatOpen} onChatOpenChange={setChatOpen}>
      {/* Hero section: 3 left pill-rounded action tiles + right carousel */}
      <section className="ns-hero-wrap py-9 md:py-12">
        <div className="ns-container grid gap-8 lg:grid-cols-[minmax(300px,420px)_1fr] lg:items-center lg:gap-12">
          <div className="flex flex-col gap-4">
            <Link to="/citizen" className="ns-action-tile" title={c.tilePostSub}>
              <PortalIcon path={I.post} size={44} />
              <span>{c.tilePost}</span>
            </Link>
            <Link to="/track" className="ns-action-tile" title={c.tileTrackSub}>
              <PortalIcon path={I.track} size={44} />
              <span>{c.tileTrack}</span>
            </Link>
            <Link to="/track" className="ns-action-tile" title={c.tileRemindSub}>
              <PortalIcon path={I.remind} size={44} />
              <span>{c.tileRemind}</span>
            </Link>
          </div>

          <div className="flex flex-col gap-4">
            <div className="ns-hero-card">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold text-white">
                  <PortalIcon path={I.shield} size={14} />{slide.badge}
                </span>
                <span className="text-xs font-medium text-white/80">{slide.meta}</span>
              </div>

              <div className="my-6 max-w-[540px]">
                <h1 className="text-2xl font-bold leading-tight text-white sm:text-3xl md:text-4xl">{slide.title}</h1>
                <p className="mt-3 text-sm leading-relaxed text-white/85 sm:text-base">{slide.body}</p>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <Link
                  to={slide.to}
                  className="inline-flex items-center gap-2 rounded-xl bg-[#ffcf33] px-5 py-2.5 text-sm font-bold text-[#111827] transition hover:bg-[#f5be11]"
                >
                  <span>{slide.cta}</span>
                  <PortalIcon path={I.arrowRight} size={16} />
                </Link>
                <Link
                  to="/admin"
                  className="inline-flex items-center gap-2 rounded-xl border border-white/30 bg-white/10 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-white/20"
                >
                  <PortalIcon path={I.briefcase} size={16} />
                  <span>{c.resOfficer}</span>
                </Link>
              </div>
            </div>

            {/* Carousel dots + pause button */}
            <div className="flex items-center gap-3 pl-1">
              <div className="flex items-center gap-2" role="tablist" aria-label="Highlights">
                {c.slides.map((s, idx) => (
                  <button
                    key={s.title}
                    type="button"
                    role="tab"
                    aria-selected={idx === slideIdx}
                    aria-label={`Slide ${idx + 1}: ${s.badge}`}
                    onClick={() => setSlideIdx(idx)}
                    className={`h-2.5 w-2.5 rounded-full transition ${idx === slideIdx ? "bg-[#64417a]" : "bg-[#9ca3af] hover:bg-[#6b7280]"}`}
                  />
                ))}
              </div>
              <button
                type="button"
                onClick={() => setPaused((v) => !v)}
                aria-label={paused ? c.play : c.pause}
                className="inline-flex h-7 w-7 items-center justify-center rounded-full border-2 border-[#64417a] text-[#64417a] hover:bg-[#f5f2f8]"
              >
                <PortalIcon path={paused ? I.play : I.pause} size={12} />
              </button>
            </div>

            {/* Essential quick-access pills */}
            <div className="mt-1 flex flex-wrap items-center gap-2.5">
              <Link to="/call" className="ns-service-pill">
                <span className="text-[#64417a]"><PortalIcon path={I.phone} size={16} /></span>{c.quickCall}
              </Link>
              <button type="button" onClick={() => setChatOpen(true)} className="ns-service-pill">
                <span className="text-[#1677b8]"><PortalIcon path={I.bot} size={16} /></span>{c.quickSevak}
              </button>
              <Link to="/login" className="ns-service-pill">
                <span className="text-[#c2412d]"><PortalIcon path={I.user} size={16} /></span>{c.quickLogin}
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Mid section: Deep U-arch How It Works + Rounded White About card */}
      <section id="how-it-works" className="ns-hatch">
        <div className="ns-container grid gap-8 pb-12 lg:grid-cols-[minmax(320px,460px)_1fr] lg:items-stretch lg:gap-12 lg:pb-0">
          <div className="ns-whats-new mb-0 lg:mb-12">
            <h2 className="text-center text-3xl font-bold tracking-tight text-white">{c.howHeading}</h2>
            <p className="mt-2 text-center text-sm text-white/80">{c.howSub}</p>

            <ol className="mt-6 divide-y divide-white/20">
              {c.steps.map((step) => (
                <li key={step.num} className="flex items-start gap-4 py-4">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-white/15 text-sm font-bold text-[#ffdfcf] ring-1 ring-white/25">
                    {step.num}
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-base font-bold leading-snug text-white">{step.title}</h3>
                    <p className="mt-1 text-sm text-white/85">{step.desc}</p>
                  </div>
                </li>
              ))}
            </ol>

            <div className="mt-5 text-center">
              <Link
                to="/citizen"
                className="inline-flex items-center gap-1.5 rounded-full bg-[#ffcf33] px-5 py-2 text-sm font-bold text-[#1e1b2e] transition hover:bg-[#f5be11]"
              >
                <span>{c.howCta}</span>
                <PortalIcon path={I.arrowRight} size={15} />
              </Link>
            </div>
          </div>

          <div id="about" className="ns-about-card flex flex-col justify-center text-center">
            <h2 className="text-2xl font-extrabold tracking-tight text-[#111827] md:text-[32px]">{c.aboutHeading}</h2>
            <p className="mx-auto mt-6 max-w-xl text-base font-medium leading-relaxed text-[#374151]">{c.aboutLead}</p>
            <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-[#4b5563]">{c.aboutP1}</p>
            <p className="mx-auto mt-5 max-w-xl text-[15px] leading-relaxed text-[#4b5563]">{c.aboutP2}</p>
            <div className="mt-8 flex flex-wrap items-center justify-center gap-4">
              <button
                type="button"
                onClick={() => setInfoModal("manual")}
                className="inline-flex items-center gap-1.5 text-[15px] font-bold text-[#c2412d] hover:underline"
              >
                <span>{c.aboutMore}</span>
                <PortalIcon path={I.arrowRight} size={15} />
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Continuous lower purple-violet band: Key Capabilities + Giant Dashboard Arch + Floating Pill Bar */}
      <section className="ns-lower-band pb-14 md:pb-16">
        <div className="ns-container grid gap-10 lg:grid-cols-2 lg:items-start lg:gap-12">
          <div className="pt-12 pb-2 lg:py-14">
            <h2 className="text-center text-2xl font-extrabold tracking-wide text-white md:text-3xl">{c.capHeading}</h2>
            <div className="mx-auto mt-8 max-w-xl space-y-4">
              {c.capabilities.map((cap) => (
                <div key={cap.title} className="ns-feedback-card flex items-start gap-4 px-5 py-4">
                  <div className="ns-feedback-avatar">
                    <PortalIcon path={cap.icon} size={24} />
                  </div>
                  <div className="min-w-0 flex-1">
                    <span className="text-xs font-bold uppercase tracking-wide text-[#643678]">{cap.tag}</span>
                    <h3 className="mt-0.5 text-sm font-bold leading-snug text-[#111827] sm:text-base">{cap.title}</h3>
                    <p className="mt-1 text-sm leading-relaxed text-[#4b5563]">{cap.desc}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div id="dashboard" className="ns-dashboard-card flex flex-col items-center text-center">
            <h2 className="text-2xl font-extrabold tracking-wide text-white md:text-3xl">{c.dashHeading}</h2>
            <div className="ns-dash-inner mt-7">
              <div className="text-6xl font-extrabold leading-none tracking-tight text-white md:text-7xl">
                {stats.categories !== undefined ? stats.categories : "—"}
              </div>
              <div className="mt-3 text-lg font-bold leading-snug text-white">{c.dashCategories}</div>

              <div className="mt-7 grid grid-cols-2 gap-4 border-t border-white/35 pt-5 text-sm">
                <div>
                  <div className="text-2xl font-bold text-white">{stats.ledgerEvents !== undefined ? stats.ledgerEvents : "—"}</div>
                  <div className="text-xs font-medium text-white/90">{c.dashLedger}</div>
                </div>
                <div>
                  <div className="text-2xl font-bold capitalize text-white">{stats.domain || "—"}</div>
                  <div className="text-xs font-medium text-white/90">{c.dashDomain}</div>
                </div>
              </div>
              {!stats.ok && <p className="mt-4 text-xs font-medium text-white/90">{c.dashFallback}</p>}
            </div>

            <Link
              to="/admin"
              className="mt-7 inline-flex items-center gap-1.5 text-base font-bold text-white hover:underline"
            >
              <span>{c.dashView}</span>
              <PortalIcon path={I.arrowRight} size={17} />
            </Link>
          </div>
        </div>

        {/* Floating full-pill resource bar */}
        <div className="ns-container mt-12 md:mt-14">
          <div className="ns-resource-pill mx-auto grid max-w-5xl grid-cols-2 gap-2 md:grid-cols-4 md:gap-4">
            <Link to="/citizen" className="ns-resource-btn">
              <PortalIcon path={I.post} size={42} />
              <span>{c.resPost}</span>
            </Link>
            <Link to="/track" className="ns-resource-btn">
              <PortalIcon path={I.track} size={42} />
              <span>{c.resTrack}</span>
            </Link>
            <button type="button" className="ns-resource-btn" onClick={() => setInfoModal("app")}>
              <PortalIcon path={I.smartphone} size={42} />
              <span>{c.resApp}</span>
            </button>
            <Link to="/admin" className="ns-resource-btn">
              <PortalIcon path={I.briefcase} size={42} />
              <span>{c.resOfficer}</span>
            </Link>
          </div>
        </div>
      </section>

      {infoModal === "manual" && (
        <Modal title={c.manualTitle} onClose={() => setInfoModal(null)} closeLabel={c.close}>
          <ol className="list-decimal space-y-2 pl-5">
            {c.manualSteps.map((s) => <li key={s}>{s}</li>)}
          </ol>
          <div className="flex flex-wrap gap-2 pt-3">
            <Link to="/citizen" className="rounded-lg bg-[#64417a] px-4 py-2 text-sm font-semibold text-white hover:bg-[#4e3162]">{c.registerTop}</Link>
            <Link to="/track" className="rounded-lg border border-[#d1d5db] px-4 py-2 text-sm font-semibold text-[#1f2937] hover:bg-[#f3f4f6]">{c.trackTop}</Link>
          </div>
        </Modal>
      )}
      {infoModal === "app" && (
        <Modal title={c.appTitle} onClose={() => setInfoModal(null)} closeLabel={c.close}>
          <p>{c.appBody}</p>
          <div className="rounded-xl bg-[#f3f4f6] p-3 font-mono text-xs text-[#111827]">
            cd mobile &amp;&amp; npx expo start --lan --clear
          </div>
        </Modal>
      )}
    </PortalShell>
  );
}
