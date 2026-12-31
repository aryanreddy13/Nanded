import { ScrollView, View } from "react-native";
import { CallMeNow, OtherWays } from "../components/CallMeNow";
import { Guard } from "../components/Login";
import { AskSevak, Header, Top } from "../components/ui";
import { tm } from "../lib/i18n";
import { useLang } from "../lib/lang";

export default function Page() {
  return <Guard><Call /></Guard>;
}

/** Seva Sathi in three ways: a call back to the citizen's phone, the helpline, and a WhatsApp chat. */
export function Call() {
  const [lang] = useLang();
  return (
    <View style={{ flex: 1 }}>
      <Header />
      <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 96 }}>
        <Top title={tm(lang, "voiceAgentTitle")} note={tm(lang, "voiceAgentSub")} />
        <View style={{ padding: 20, gap: 18 }}>
          <CallMeNow />
          <OtherWays />
        </View>
      </ScrollView>
      <AskSevak />
    </View>
  );
}
