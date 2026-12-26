import { AnekDevanagari_400Regular, AnekDevanagari_600SemiBold, AnekDevanagari_700Bold } from "@expo-google-fonts/anek-devanagari";
import Ionicons from "@expo/vector-icons/Ionicons";
import { useFonts } from "expo-font";
import { Tabs } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { IconName } from "../components/ui";
import { t, type Key } from "../lib/i18n";
import { LangProvider, useLang } from "../lib/lang";
import { color, font } from "../lib/theme";

void SplashScreen.preventAutoHideAsync();

const TABS: [string, Key, IconName][] = [
  ["index", "navRegister", "create-outline"],
  ["track", "navTrack", "search"],
  ["call", "navCall", "call-outline"],
  ["sevak", "navSevak", "chatbubble-ellipses-outline"],
];

function Screens() {
  const [lang] = useLang();
  const insets = useSafeAreaInsets();
  return (
    <Tabs screenOptions={{
      headerShown: false, sceneStyle: { backgroundColor: color.ground }, tabBarHideOnKeyboard: true,
      tabBarActiveTintColor: color.road, tabBarInactiveTintColor: color.soft, tabBarLabelStyle: { fontFamily: font.semibold, fontSize: 13, lineHeight: 18 }, tabBarStyle: { height: 62 + insets.bottom, paddingTop: 4 },
    }}>
      {TABS.map(([name, label, icon]) => (
        <Tabs.Screen key={name} name={name} options={{ title: t(lang, label), tabBarIcon: ({ focused, size }) => <Ionicons name={icon} size={size} color={focused ? color.road : color.soft} /> }} />
      ))}
    </Tabs>
  );
}

export default function Layout() {
  const [ready, failed] = useFonts({ [font.regular]: AnekDevanagari_400Regular, [font.semibold]: AnekDevanagari_600SemiBold, [font.bold]: AnekDevanagari_700Bold });
  useEffect(() => { if (ready || failed) void SplashScreen.hideAsync(); }, [ready, failed]);
  if (!ready && !failed) return null;
  return <LangProvider><StatusBar style="dark" /><Screens /></LangProvider>;
}
