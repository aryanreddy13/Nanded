import AsyncStorage from "@react-native-async-storage/async-storage";
import { render } from "@testing-library/react-native";
import type { ReactElement } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";
import type { Draft } from "../src/lib/api";
import { LangProvider } from "../src/lib/lang";

const metrics = { frame: { x: 0, y: 0, width: 390, height: 844 }, insets: { top: 40, left: 0, right: 0, bottom: 20 } };

export async function show(screen: ReactElement, lang = "en") {
  await AsyncStorage.setItem("nyaya.lang", lang);
  await render(<SafeAreaProvider initialMetrics={metrics}><LangProvider>{screen}</LangProvider></SafeAreaProvider>);
}

export const draft = (more: Partial<Draft> = {}): Draft => ({
  draft_id: "d1", language: "en", description: "Big pothole", missing_details: [], ready_to_confirm: false, shield: false, reply_text: "Where is it?",
  category_suggestion: { category_id: "C001", label: "Potholes" }, location: { taluka: null, locality: null }, review_hint: null, ...more,
});
