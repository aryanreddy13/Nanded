import Ionicons from "@expo/vector-icons/Ionicons";
import { router } from "expo-router";
import type { ComponentProps, ReactNode } from "react";
import { Pressable, StyleSheet, Text, TextInput, View, type StyleProp, type TextInputProps, type TextProps, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import Svg, { Path } from "react-native-svg";
import { citizen, useCitizen } from "../lib/citizen";
import { LANGS, t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color, font } from "../lib/theme";

export type IconName = ComponentProps<typeof Ionicons>["name"];

export function T({ size = 17, weight = "regular", tone = color.ink, style, ...rest }: TextProps & { size?: number; weight?: keyof typeof font; tone?: string }) {
  return <Text {...rest} style={[{ fontFamily: font[weight], fontSize: size, lineHeight: Math.round(size * 1.4), color: tone, includeFontPadding: false }, style]} />;
}

const KIND = {
  primary: { bg: color.road, fg: color.white }, act: { bg: color.road, fg: color.white },
  quiet: { bg: color.white, fg: color.roadDeep }, danger: { bg: color.redTint, fg: "#8f1c13" }, stop: { bg: color.red, fg: color.white },
};

export function Button({ label, onPress, icon, kind = "primary", disabled, style }: {
  label: string; onPress: () => void; icon?: IconName; kind?: keyof typeof KIND; disabled?: boolean; style?: StyleProp<ViewStyle>;
}) {
  const { bg, fg } = KIND[kind];
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
      style={({ pressed }) => [s.button, kind === "quiet" && s.outlined, { backgroundColor: bg, opacity: disabled ? 0.45 : pressed ? 0.8 : 1 }, style]}>
      {icon && <Ionicons name={icon} size={20} color={fg} />}
      <T weight="semibold" tone={fg} style={{ flexShrink: 1 }}>{label}</T>
    </Pressable>
  );
}

export function LinkButton({ label, onPress, disabled, tone = color.road }: { label: string; onPress: () => void; disabled?: boolean; tone?: string }) {
  return (
    <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} hitSlop={6} style={s.link}>
      <T weight="semibold" tone={tone} style={{ textDecorationLine: "underline" }}>{label}</T>
    </Pressable>
  );
}

export function Field({ label, style, tone, ...rest }: TextInputProps & { label: string; /** White on a green top. */ tone?: string }) {
  return (
    <View style={{ gap: 4 }}>
      <T weight="semibold" tone={tone}>{label}</T>
      <TextInput accessibilityLabel={label} placeholderTextColor={color.soft} {...rest} style={[s.field, style]} />
    </View>
  );
}

export const Card = ({ children }: { children: ReactNode }) => <View style={s.card}>{children}</View>;

export function Notice({ text, kind = "error", icon }: { text: string; kind?: "error" | "info" | "emergency"; icon?: IconName }) {
  const [bg, fg] = kind === "error" ? [color.redTint, "#8f1c13"] : kind === "info" ? [color.roadTint, color.roadDeep] : [color.red, color.white];
  return (
    <View accessible accessibilityLabel={text} accessibilityLiveRegion="polite" accessibilityRole={kind === "info" ? undefined : "alert"} style={[s.notice, { backgroundColor: bg }]}>
      {icon && <Ionicons name={icon} size={20} color={fg} />}
      <T weight="semibold" tone={fg} style={{ flex: 1 }}>{text}</T>
    </View>
  );
}

function LangPicker() {
  const [lang, setLang] = useLang();
  return (
    <View style={s.langs}>
      {LANGS.map(([l, name]) => (
        <Pressable key={l} accessibilityRole="button" accessibilityState={{ selected: l === lang }} onPress={() => setLang(l)}
          style={[s.lang, l === lang && { backgroundColor: color.road }]}>
          <T size={15} weight="semibold" tone={l === lang ? color.white : color.ink}>{name}</T>
        </Pressable>
      ))}
    </View>
  );
}

/** The white bar on every screen: for a citizen who is logged in the name leads home. `picker` where the screen has no language buttons of its own. */
export function Header({ picker, staff }: { picker?: boolean; /** A department's screen: the citizen's log out does not belong there. */ staff?: boolean }) {
  const [lang] = useLang();
  const me = useCitizen();
  const insets = useSafeAreaInsets();
  return (
    <View style={[s.header, { paddingTop: insets.top + 8 }]}>
      <Pressable accessibilityRole="link" accessibilityLabel={t(lang, "brand")} disabled={staff || !me} onPress={() => router.navigate("/")} style={s.brand}>
        <Svg viewBox="0 0 32 32" width={32} height={32}><Path fill={color.roadDeep} d="M1 7h30v6h-1.5v13h-4.500v-4a4 4 0 0 0-8 0v4h-2v-4a4 4 0 0 0-8 0v4H2.500V13H1z" /></Svg>
        <T weight="bold" size={21} tone={color.roadDeep}>{t(lang, "brand")}</T>
      </Pressable>
      {me && !staff && <LinkButton label={t(lang, "logOut")} onPress={citizen.clear} />}
      {picker && <LangPicker />}
    </View>
  );
}

/** The header and the green top of a screen, the same on every screen, with the language choice. */
export function Top({ title, note, small, children }: { title: string; note?: string; small?: boolean; children?: ReactNode }) {
  return (
    <>
      <Header />
      <View style={s.top}>
        <LangPicker />
        <T accessibilityRole="header" weight="bold" tone={color.white} size={small ? 21 : 36} style={{ marginTop: small ? 10 : 18, lineHeight: small ? 28 : 45 }}>{title}</T>
        {note && <T tone={color.white} style={{ marginTop: 6 }}>{note}</T>}
        {children}
      </View>
    </>
  );
}

/** The green top of a screen that has the language choice in its header: the front page and both logins. */
export const Band = ({ children }: { children: ReactNode }) => <View style={[s.top, { gap: 14, paddingTop: 26, paddingBottom: 26 }]}>{children}</View>;

/** The round button that opens the assistant, in the bottom right corner of every citizen screen. */
export function AskSevak({ onPress = () => router.navigate("/sevak") }: { onPress?: () => void }) {
  const [lang] = useLang();
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={t(lang, "openSevak")} onPress={onPress} style={({ pressed }) => [s.fab, pressed && { opacity: 0.8 }]}>
      <Ionicons name="chatbubble-outline" size={26} color={color.white} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  button: { minHeight: 50, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 10, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
  outlined: { borderWidth: 1, borderColor: "#b9c5be" },
  link: { minHeight: 40, justifyContent: "center", alignSelf: "flex-start" },
  field: { minHeight: 50, borderRadius: 12, borderWidth: 1, borderColor: color.line, backgroundColor: color.white, paddingHorizontal: 14, paddingVertical: 10, fontFamily: font.regular, fontSize: 17, color: color.ink },
  card: { backgroundColor: color.white, borderRadius: 18, padding: 18, gap: 14 },
  notice: { borderRadius: 12, padding: 14, flexDirection: "row", gap: 10 },
  header: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: 8, backgroundColor: color.white, borderBottomWidth: 1, borderColor: color.line, paddingHorizontal: 20, paddingBottom: 10 },
  brand: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 44 },
  fab: { position: "absolute", right: 18, bottom: 18, width: 58, height: 58, borderRadius: 29, alignItems: "center", justifyContent: "center", backgroundColor: color.road, elevation: 6, shadowColor: color.roadDeep, shadowOpacity: 0.35, shadowRadius: 12, shadowOffset: { width: 0, height: 6 } },
  top: { backgroundColor: color.roadDeep, paddingHorizontal: 20, paddingTop: 18, paddingBottom: 22 },
  langs: { flexDirection: "row", alignSelf: "flex-start", backgroundColor: color.white, borderWidth: 1, borderColor: color.line, borderRadius: 12, padding: 4 },
  lang: { minHeight: 40, borderRadius: 9, paddingHorizontal: 14, justifyContent: "center" },
});
