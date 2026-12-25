import Ionicons from "@expo/vector-icons/Ionicons";
import type { ComponentProps, ReactNode } from "react";
import { Pressable, StyleSheet, Text, TextInput, View, type StyleProp, type TextInputProps, type TextProps, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { LANGS } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color, font } from "../lib/theme";

export type IconName = ComponentProps<typeof Ionicons>["name"];

export function T({ size = 17, weight = "regular", tone = color.ink, style, ...rest }: TextProps & { size?: number; weight?: keyof typeof font; tone?: string }) {
  return <Text {...rest} style={[{ fontFamily: font[weight], fontSize: size, lineHeight: Math.round(size * 1.4), color: tone, includeFontPadding: false }, style]} />;
}

const KIND = {
  primary: { bg: color.road, fg: color.white }, act: { bg: color.marigold, fg: color.ink },
  quiet: { bg: color.roadTint, fg: color.roadDeep }, danger: { bg: color.redTint, fg: "#8f1c13" }, stop: { bg: color.red, fg: color.white },
};

export function Button({ label, onPress, icon, kind = "primary", disabled, style }: {
  label: string; onPress: () => void; icon?: IconName; kind?: keyof typeof KIND; disabled?: boolean; style?: StyleProp<ViewStyle>;
}) {
  const { bg, fg } = KIND[kind];
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityState={{ disabled }} disabled={disabled} onPress={onPress}
      style={({ pressed }) => [s.button, { backgroundColor: bg, opacity: disabled ? 0.45 : pressed ? 0.8 : 1 }, style]}>
      {icon && <Ionicons name={icon} size={20} color={fg} />}
      <T weight="semibold" tone={fg} style={{ flexShrink: 1 }}>{label}</T>
    </Pressable>
  );
}

export function LinkButton({ label, onPress, disabled }: { label: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" disabled={disabled} onPress={onPress} hitSlop={6} style={s.link}>
      <T weight="semibold" tone={color.road} style={{ textDecorationLine: "underline" }}>{label}</T>
    </Pressable>
  );
}

export function Field({ label, style, ...rest }: TextInputProps & { label: string }) {
  return (
    <View style={{ gap: 4 }}>
      <T weight="semibold">{label}</T>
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

/** The yellow top of a screen, with the language choice. */
export function Top({ title, note, small, children }: { title: string; note?: string; small?: boolean; children?: ReactNode }) {
  const [lang, setLang] = useLang();
  const insets = useSafeAreaInsets();
  return (
    <View style={[s.top, { paddingTop: insets.top + 12 }]}>
      <View style={s.langs}>
        {LANGS.map(([l, name]) => (
          <Pressable key={l} accessibilityRole="button" accessibilityState={{ selected: l === lang }} onPress={() => setLang(l)}
            style={[s.lang, l === lang && { backgroundColor: color.ink }]}>
            <T size={15} weight="semibold" tone={l === lang ? color.white : color.ink}>{name}</T>
          </Pressable>
        ))}
      </View>
      <T accessibilityRole="header" weight="bold" size={small ? 21 : 34} style={{ marginTop: small ? 10 : 18, lineHeight: small ? 28 : 42 }}>{title}</T>
      {note && <T style={{ marginTop: 6 }}>{note}</T>}
      {children}
    </View>
  );
}

const s = StyleSheet.create({
  button: { minHeight: 50, borderRadius: 12, paddingHorizontal: 18, paddingVertical: 10, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
  link: { minHeight: 40, justifyContent: "center", alignSelf: "flex-start" },
  field: { minHeight: 50, borderRadius: 12, borderWidth: 1, borderColor: color.line, backgroundColor: color.white, paddingHorizontal: 14, paddingVertical: 10, fontFamily: font.regular, fontSize: 17, color: color.ink },
  card: { backgroundColor: color.white, borderRadius: 18, padding: 18, gap: 14 },
  notice: { borderRadius: 12, padding: 14, flexDirection: "row", gap: 10 },
  top: { backgroundColor: color.marigold, paddingHorizontal: 20, paddingBottom: 22 },
  langs: { flexDirection: "row", alignSelf: "flex-start", backgroundColor: "#ffe9a8", borderRadius: 12, padding: 4 },
  lang: { minHeight: 40, borderRadius: 9, paddingHorizontal: 14, justifyContent: "center" },
});
