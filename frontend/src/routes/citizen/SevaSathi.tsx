import { useLang } from "../../i18n/useLang";
import { CallMeNow, OtherWays } from "./CallMeNow";

const copy = {
  en: { title: "Talk to Seva Sathi", lead: "Register or track your complaint by speaking." },
  hi: { title: "सेवा साथी से बात करें", lead: "बोलकर शिकायत दर्ज करें या उसकी स्थिति जानें।" },
  mr: { title: "सेवा साथीशी बोला", lead: "बोलून तक्रार नोंदवा किंवा तिची स्थिती जाणून घ्या." },
};

/** Seva Sathi in three ways: a call back to the citizen's phone, the helpline, and a WhatsApp chat. */
export function SevaSathi() {
  const [lang] = useLang();
  const c = copy[lang];
  return (
    <main lang={lang} className="pb-28 md:pb-12">
      <div className="page-top on-dark">
        <div className="mx-auto max-w-6xl px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14">
          <h1 className="display text-[clamp(2.5rem,6vw,4.5rem)]">{c.title}</h1>
          <p className="mt-4 max-w-xl text-xl font-semibold">{c.lead}</p>
        </div>
      </div>
      <div className="mx-auto grid max-w-6xl gap-6 px-5 pt-7 md:px-8 lg:grid-cols-[1.1fr_1fr] lg:items-start">
        <CallMeNow />
        <OtherWays />
      </div>
    </main>
  );
}
