// Health advice and AQI band names in Telugu and Hindi. The rest of the site is English.
import { useEffect, useState } from "react";

export const LANGUAGES = [["en", "English"], ["te", "తెలుగు"], ["hi", "हिन्दी"]];

const BANDS = {
  te: { Good: "మంచిది", Satisfactory: "సంతృప్తికరం", Moderate: "మధ్యస్థం", Poor: "బాగాలేదు", "Very Poor": "చాలా బాగాలేదు", Severe: "తీవ్రం" },
  hi: { Good: "अच्छी", Satisfactory: "संतोषजनक", Moderate: "मध्यम", Poor: "खराब", "Very Poor": "बहुत खराब", Severe: "गंभीर" },
};

const BAND_ADVICE = {
  te: {
    Good: "గాలి శుభ్రంగా ఉంది. బయట పనులకు, ఆటలకు మంచి రోజు.",
    Satisfactory: "చాలా మందికి ఇబ్బంది లేదు. బాగా సున్నితమైన వారికి కొద్దిగా అసౌకర్యం కలగవచ్చు.",
    Moderate: "ఆస్తమా లేదా గుండె జబ్బు ఉన్నవారు బయట ఎక్కువసేపు శ్రమ చేయడం తగ్గించాలి.",
    Poor: "బయట ఎక్కువసేపు శ్రమ చేయకండి. బయటకు వెళ్తే N95 మాస్క్ వాడటం మంచిది.",
    "Very Poor": "వీలైనంత వరకు ఇంట్లోనే ఉండండి, బయట N95 మాస్క్ ధరించండి, కిటికీలు మూసి ఉంచండి.",
    Severe: "ఆరోగ్య అత్యవసర స్థితి. బయటకు వెళ్లకండి, ఇంట్లో ఎయిర్ ప్యూరిఫైయర్ వాడండి.",
  },
  hi: {
    Good: "हवा साफ़ है। बाहर की गतिविधि के लिए बढ़िया दिन।",
    Satisfactory: "ज़्यादातर लोगों के लिए ठीक है। बहुत संवेदनशील लोगों को थोड़ी परेशानी हो सकती है।",
    Moderate: "दमा या दिल के रोगी बाहर देर तक मेहनत कम करें।",
    Poor: "बाहर देर तक मेहनत न करें। बाहर N95 मास्क पहनने पर विचार करें।",
    "Very Poor": "जहाँ तक हो घर के अंदर रहें, बाहर N95 मास्क पहनें और खिड़कियाँ बंद रखें।",
    Severe: "स्वास्थ्य आपातस्थिति। बाहर न जाएँ और घर में एयर प्यूरीफ़ायर चलाएँ।",
  },
};

// Keys are the exact English sentences from backend/app/insights.py.
const PERSONAL = {
  te: {
    "Fine for outdoor activity.": "బయట పనులకు ఇబ్బంది లేదు.",
    "Okay, but keep hard exercise short and notice any symptoms.": "ఫర్వాలేదు, కానీ కష్టమైన వ్యాయామం కొద్దిసేపే చేయండి, ఏవైనా లక్షణాలు కనిపిస్తే గమనించండి.",
    "Better to stay indoors or keep it light today.": "ఈరోజు ఇంట్లో ఉండటం లేదా తేలికపాటి పనులే చేయడం మంచిది.",
    "No current reading, so no advice can be given.": "ప్రస్తుత రీడింగ్ లేదు, కాబట్టి సలహా ఇవ్వలేము.",
  },
  hi: {
    "Fine for outdoor activity.": "बाहर की गतिविधि के लिए ठीक है।",
    "Okay, but keep hard exercise short and notice any symptoms.": "ठीक है, पर भारी कसरत कम देर करें और किसी भी लक्षण पर ध्यान दें।",
    "Better to stay indoors or keep it light today.": "आज घर के अंदर रहना या हल्का काम करना बेहतर है।",
    "No current reading, so no advice can be given.": "अभी कोई रीडिंग नहीं है, इसलिए सलाह नहीं दी जा सकती।",
  },
};

export const bandName = (label, lang) => BANDS[lang]?.[label] || label;
export const bandAdvice = (label, fallback, lang) => BAND_ADVICE[lang]?.[label] || fallback;
export const personalAdvice = (text, lang) => PERSONAL[lang]?.[text] || text;

const KEY = "airsense-lang";
export const readLang = () => { try { return localStorage.getItem(KEY) || "en"; } catch { return "en"; } };

/** The chosen language, kept in step between every component that shows it. */
export function useLang() {
  const [lang, setLang] = useState(readLang);
  useEffect(() => {
    const sync = (e) => setLang(e.detail);
    window.addEventListener(KEY, sync);
    return () => window.removeEventListener(KEY, sync);
  }, []);
  const choose = (value) => {
    try { localStorage.setItem(KEY, value); } catch { /* private mode */ }
    window.dispatchEvent(new CustomEvent(KEY, { detail: value }));
  };
  return [lang, choose];
}
