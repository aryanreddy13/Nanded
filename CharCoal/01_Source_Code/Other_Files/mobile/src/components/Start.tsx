import { useState, type ReactNode } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import SevakScreen from "../app/sevak";
import { useCitizen } from "../lib/citizen";
import { t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { useOfficer } from "../lib/officer";
import { color } from "../lib/theme";
import { CitizenLogin } from "./Login";
import { OfficerLogin, OfficerScreen } from "./officer/OfficerScreen";
import { AskSevak, T } from "./ui";

/** The app begins with a login. A citizen then gets the app (`children`), a department its own screens and nothing else. */
export function Start({ children }: { children: ReactNode }) {
  const me = useCitizen(), staff = useOfficer();
  const [lang] = useLang();
  const [who, setWho] = useState<"citizen" | "officer">("citizen");
  const [asking, setAsking] = useState(false); // Sevak answers before the login too
  if (staff) return <View style={{ flex: 1, backgroundColor: color.ground }}><OfficerScreen onLogOut={() => setWho("officer")} /></View>;
  if (me) return children;
  if (asking) return <View style={{ flex: 1, backgroundColor: color.ground }}><SevakScreen onLogin={() => setAsking(false)} /></View>;
  const choice = (
    <View accessibilityRole="tablist" style={s.choice}>
      {(["citizen", "officer"] as const).map((w) => (
        <Pressable key={w} accessibilityRole="tab" accessibilityLabel={t(lang, w === "citizen" ? "citizenTab" : "officerTab")} accessibilityState={{ selected: who === w }} onPress={() => setWho(w)}
          style={[s.one, who === w && { backgroundColor: color.road }]}>
          <T weight="semibold" tone={who === w ? color.white : color.ink}>{t(lang, w === "citizen" ? "citizenTab" : "officerTab")}</T>
        </Pressable>
      ))}
    </View>
  );
  return <View style={{ flex: 1, backgroundColor: color.ground }}>{who === "citizen" ? <><CitizenLogin top={choice} /><AskSevak onPress={() => setAsking(true)} /></> : <OfficerLogin top={choice} />}</View>;
}

const s = StyleSheet.create({
  choice: { flexDirection: "row", backgroundColor: color.white, borderRadius: 14, padding: 5, gap: 5 },
  one: { flex: 1, minHeight: 48, borderRadius: 10, alignItems: "center", justifyContent: "center" },
});
