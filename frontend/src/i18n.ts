/**
 * Interface strings for the core journey. Machine-assisted translations — have native speakers review
 * before launch. Copilot replies come from the server and are still English.
 */
export const LANGS = {
  en: { name: "English", locale: "en-IN", dir: "ltr" },
  hi: { name: "हिन्दी", locale: "hi-IN", dir: "ltr" },
  es: { name: "Español", locale: "es-ES", dir: "ltr" },
  fr: { name: "Français", locale: "fr-FR", dir: "ltr" },
  ar: { name: "العربية", locale: "ar-AE", dir: "rtl" },
} as const;
export type Lang = keyof typeof LANGS;

const en = {
  tagline: "Plan it. Verify it. Book it. Adapt.",
  lede: "Tell us the trip in your own words. Every price is checked with the supplier, and nothing is booked without your signed approval.",
  where: "Where to? Press / to type", plan_trip: "Plan trip", starting: "Starting…", your_trips: "Your trips",
  destinations: "destinations", invented: "invented prices", signed: "signed approvals",
  rooms: "Rooms", experiments: "Experiments", prices_live: "Prices verified live",
  "tab.Compare": "Compare", "tab.Itinerary": "Itinerary", "tab.Verify": "Verify", "tab.My Trip": "My Trip", "tab.Live": "Live", "tab.Forge": "Forge",
  share: "Share", live: "Live", idle: "Idle", all_days: "All days", day: "Day {n}", print: "Print",
  approve_book: "Approve & book {amount}", booking: "Booking…", booked: "Booked", recheck: "Recheck", change_plan: "Change plan",
  recheck_live: "Recheck live prices", what_you_sign: "WHAT YOU SIGN", quote_held: "Quote held {t}", quote_lapsed: "Quote lapsed — recheck before approving",
  charged_in: "You are charged {amount}. Converted amounts are estimates at ECB reference rates.",
  boarding_pass: "BOARDING PASS", passenger: "Passenger", flight: "Flight", departs: "Departs", seat: "Seat", pnr: "PNR",
  whats_in_code: "What's in the code", hide: "Hide",
  entry_title: "Entry requirements", passport: "Passport", language: "Language", currency: "Currency",
  entry_choose: "Choose your passport above to see where to check entry rules.",
  entry_none: "No border crossing for your passport on this trip.",
  entry_disclaimer: "Waypoint does not decide whether you need a visa. Rules depend on your passport, purpose and stay.",
  unverified: "could not be checked automatically",
  stages: "PLAN|VERIFY|BOOK|ADAPT",
  how_to_get_there: "How to get there", why_price: "Why this price — and why it moves", local_time: "local time",
} as const;
type Key = keyof typeof en;

const dict: Record<Lang, Partial<Record<Key, string>>> = {
  en,
  hi: {
    stages: "योजना|पुष्टि|बुकिंग|बदलाव",
    tagline: "योजना बनाएँ। पुष्टि करें। बुक करें। बदलें।",
    lede: "अपनी यात्रा अपने शब्दों में बताइए। हर कीमत सप्लायर से जाँची जाती है, और आपकी हस्ताक्षरित मंज़ूरी के बिना कुछ बुक नहीं होता।",
    where: "कहाँ जाना है? लिखने के लिए / दबाएँ", plan_trip: "यात्रा बनाएँ", starting: "शुरू हो रहा है…", your_trips: "आपकी यात्राएँ",
    destinations: "गंतव्य", invented: "मनगढ़ंत कीमतें", signed: "हस्ताक्षरित मंज़ूरियाँ",
    rooms: "रूम", experiments: "प्रयोग", prices_live: "कीमतें लाइव जाँची गईं",
    "tab.Compare": "तुलना", "tab.Itinerary": "यात्रा-क्रम", "tab.Verify": "पुष्टि", "tab.My Trip": "मेरी यात्रा", "tab.Live": "लाइव", "tab.Forge": "पूर्वानुमान",
    share: "साझा करें", live: "लाइव", idle: "निष्क्रिय", all_days: "सभी दिन", day: "दिन {n}", print: "प्रिंट",
    approve_book: "मंज़ूर करें और बुक करें {amount}", booking: "बुक हो रहा है…", booked: "बुक हो गया", recheck: "फिर से जाँचें", change_plan: "योजना बदलें",
    recheck_live: "लाइव कीमतें फिर से जाँचें", what_you_sign: "आप किस पर हस्ताक्षर करते हैं", quote_held: "कोट {t} तक मान्य", quote_lapsed: "कोट की अवधि समाप्त — मंज़ूरी से पहले फिर से जाँचें",
    charged_in: "आपसे {amount} लिया जाएगा। बदली गई राशियाँ ECB संदर्भ दरों पर अनुमान हैं।",
    boarding_pass: "बोर्डिंग पास", passenger: "यात्री", flight: "उड़ान", departs: "प्रस्थान", seat: "सीट", pnr: "PNR",
    whats_in_code: "कोड में क्या है", hide: "छिपाएँ",
    entry_title: "प्रवेश आवश्यकताएँ", passport: "पासपोर्ट", language: "भाषा", currency: "मुद्रा",
    entry_choose: "प्रवेश नियम कहाँ जाँचें, यह देखने के लिए ऊपर अपना पासपोर्ट चुनें।",
    entry_none: "इस यात्रा में आपके पासपोर्ट के लिए कोई सीमा पार नहीं है।",
    entry_disclaimer: "Waypoint यह तय नहीं करता कि आपको वीज़ा चाहिए या नहीं। नियम आपके पासपोर्ट, उद्देश्य और ठहराव पर निर्भर करते हैं।",
    unverified: "स्वचालित रूप से जाँचा नहीं जा सका",
    how_to_get_there: "वहाँ कैसे पहुँचें", why_price: "यह कीमत क्यों — और यह क्यों बदलती है", local_time: "स्थानीय समय",
  },
  es: {
    stages: "PLANEAR|VERIFICAR|RESERVAR|ADAPTAR",
    tagline: "Planéalo. Verifícalo. Resérvalo. Adáptalo.",
    lede: "Cuéntanos el viaje con tus palabras. Cada precio se comprueba con el proveedor y nada se reserva sin tu aprobación firmada.",
    where: "¿Adónde? Pulsa / para escribir", plan_trip: "Planear viaje", starting: "Empezando…", your_trips: "Tus viajes",
    destinations: "destinos", invented: "precios inventados", signed: "aprobaciones firmadas",
    rooms: "Salas", experiments: "Experimentos", prices_live: "Precios verificados en vivo",
    "tab.Compare": "Comparar", "tab.Itinerary": "Itinerario", "tab.Verify": "Verificar", "tab.My Trip": "Mi viaje", "tab.Live": "En vivo", "tab.Forge": "Previsión",
    share: "Compartir", live: "En vivo", idle: "Inactivo", all_days: "Todos los días", day: "Día {n}", print: "Imprimir",
    approve_book: "Aprobar y reservar {amount}", booking: "Reservando…", booked: "Reservado", recheck: "Volver a comprobar", change_plan: "Cambiar plan",
    recheck_live: "Comprobar precios en vivo", what_you_sign: "LO QUE FIRMAS", quote_held: "Cotización válida {t}", quote_lapsed: "La cotización caducó: vuelve a comprobar antes de aprobar",
    charged_in: "Se te cobra {amount}. Los importes convertidos son estimaciones al tipo de referencia del BCE.",
    boarding_pass: "TARJETA DE EMBARQUE", passenger: "Pasajero", flight: "Vuelo", departs: "Salida", seat: "Asiento", pnr: "Localizador",
    whats_in_code: "Qué contiene el código", hide: "Ocultar",
    entry_title: "Requisitos de entrada", passport: "Pasaporte", language: "Idioma", currency: "Moneda",
    entry_choose: "Elige tu pasaporte arriba para ver dónde consultar las normas de entrada.",
    entry_none: "Con tu pasaporte, este viaje no cruza fronteras.",
    entry_disclaimer: "Waypoint no decide si necesitas visado. Las normas dependen de tu pasaporte, motivo y estancia.",
    unverified: "no se pudo comprobar automáticamente",
    how_to_get_there: "Cómo llegar", why_price: "Por qué este precio y por qué cambia", local_time: "hora local",
  },
  fr: {
    stages: "PLANIFIER|VÉRIFIER|RÉSERVER|ADAPTER",
    tagline: "Planifiez. Vérifiez. Réservez. Adaptez.",
    lede: "Décrivez votre voyage avec vos mots. Chaque prix est vérifié auprès du fournisseur, et rien n'est réservé sans votre accord signé.",
    where: "Où aller ? Appuyez sur / pour écrire", plan_trip: "Planifier", starting: "Démarrage…", your_trips: "Vos voyages",
    destinations: "destinations", invented: "prix inventés", signed: "accords signés",
    rooms: "Salons", experiments: "Expériences", prices_live: "Prix vérifiés en direct",
    "tab.Compare": "Comparer", "tab.Itinerary": "Itinéraire", "tab.Verify": "Vérifier", "tab.My Trip": "Mon voyage", "tab.Live": "En direct", "tab.Forge": "Prévisions",
    share: "Partager", live: "En direct", idle: "Inactif", all_days: "Tous les jours", day: "Jour {n}", print: "Imprimer",
    approve_book: "Approuver et réserver {amount}", booking: "Réservation…", booked: "Réservé", recheck: "Revérifier", change_plan: "Changer de formule",
    recheck_live: "Revérifier les prix en direct", what_you_sign: "CE QUE VOUS SIGNEZ", quote_held: "Devis valable {t}", quote_lapsed: "Devis expiré — revérifiez avant d'approuver",
    charged_in: "Vous êtes débité de {amount}. Les montants convertis sont des estimations au taux de référence de la BCE.",
    boarding_pass: "CARTE D'EMBARQUEMENT", passenger: "Passager", flight: "Vol", departs: "Départ", seat: "Siège", pnr: "Réf. dossier",
    whats_in_code: "Contenu du code", hide: "Masquer",
    entry_title: "Conditions d'entrée", passport: "Passeport", language: "Langue", currency: "Devise",
    entry_choose: "Choisissez votre passeport ci-dessus pour savoir où vérifier les règles d'entrée.",
    entry_none: "Aucun passage de frontière pour votre passeport sur ce voyage.",
    entry_disclaimer: "Waypoint ne décide pas si vous avez besoin d'un visa. Les règles dépendent de votre passeport, du motif et de la durée.",
    unverified: "n'a pas pu être vérifié automatiquement",
    how_to_get_there: "Comment s'y rendre", why_price: "Pourquoi ce prix — et pourquoi il évolue", local_time: "heure locale",
  },
  ar: {
    stages: "خطّط|تحقّق|احجز|تكيّف",
    tagline: "خطّط. تحقّق. احجز. تكيّف.",
    lede: "أخبرنا عن رحلتك بكلماتك. نتحقّق من كل سعر لدى المورّد، ولا يُحجز شيء دون موافقتك الموقّعة.",
    where: "إلى أين؟ اضغط / للكتابة", plan_trip: "خطّط الرحلة", starting: "جارٍ البدء…", your_trips: "رحلاتك",
    destinations: "وجهات", invented: "أسعار مختلقة", signed: "موافقات موقّعة",
    rooms: "الغرف", experiments: "التجارب", prices_live: "أسعار متحقَّق منها مباشرة",
    "tab.Compare": "مقارنة", "tab.Itinerary": "خط السير", "tab.Verify": "تحقّق", "tab.My Trip": "رحلتي", "tab.Live": "مباشر", "tab.Forge": "توقّعات",
    share: "مشاركة", live: "مباشر", idle: "خامل", all_days: "كل الأيام", day: "اليوم {n}", print: "طباعة",
    approve_book: "وافق واحجز {amount}", booking: "جارٍ الحجز…", booked: "تم الحجز", recheck: "أعد التحقّق", change_plan: "غيّر الخطة",
    recheck_live: "أعد التحقّق من الأسعار المباشرة", what_you_sign: "ما الذي توقّع عليه", quote_held: "العرض صالح {t}", quote_lapsed: "انتهت صلاحية العرض — أعد التحقّق قبل الموافقة",
    charged_in: "سيُخصم منك {amount}. المبالغ المحوّلة تقديرية بأسعار البنك المركزي الأوروبي المرجعية.",
    boarding_pass: "بطاقة صعود الطائرة", passenger: "المسافر", flight: "الرحلة", departs: "المغادرة", seat: "المقعد", pnr: "رقم الحجز",
    whats_in_code: "ما الذي يحتويه الرمز", hide: "إخفاء",
    entry_title: "متطلبات الدخول", passport: "جواز السفر", language: "اللغة", currency: "العملة",
    entry_choose: "اختر جواز سفرك في الأعلى لمعرفة أين تتحقّق من قواعد الدخول.",
    entry_none: "لا يوجد عبور حدود لجواز سفرك في هذه الرحلة.",
    entry_disclaimer: "لا يقرّر Waypoint ما إذا كنت تحتاج إلى تأشيرة. تعتمد القواعد على جواز سفرك والغرض ومدة الإقامة.",
    unverified: "تعذّر التحقّق منه تلقائيًا",
    how_to_get_there: "كيف تصل", why_price: "لماذا هذا السعر — ولماذا يتغيّر", local_time: "التوقيت المحلي",
  },
};

let current: Lang = "en";
export const setLang = (l: Lang) => { current = l; };
export const getLang = () => current;
export const locale = () => LANGS[current].locale;

export function t(key: Key, vars?: Record<string, string | number>): string {
  let s: string = dict[current][key] ?? en[key];
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, String(v));
  return s;
}
