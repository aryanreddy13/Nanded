import Ionicons from "@expo/vector-icons/Ionicons";
import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, Animated, Easing, View } from "react-native";
import Svg, { Circle, Ellipse, G, Path } from "react-native-svg";
import { t, type Key, type Lang } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { T } from "./ui";

const STAGE: Record<string, number> = { SUBMITTED: 0, HUMAN_REVIEW: 0, ASSIGNED: 1, IN_PROGRESS: 1, REOPENED: 1, PROVISIONALLY_CLOSED: 2, CLOSED: 3 };
const CAR = 92;

/** The same car as on the website (frontend/src/components/Bridge.tsx). */
export function Car({ width = CAR }: { width?: number }) {
  return (
    <Svg viewBox="0 0 200 66" width={width} height={width * 0.33} fill="none">
      <Ellipse cx="100" cy="63" rx="92" ry="2.5" fill="#10231c" opacity={0.25} />
      <Path d="M24 40H176V54H24Z" fill="#10231c" />
      <Path d="M8 44C6 37 8 31 15 28C38 23 54 8 90 7C110 6.5 121 13 135 24C158 24 178 27 188 35C193 39 194 45 192 50L189 53H175A17.5 17.5 0 0 0 140 53H60A17.5 17.5 0 0 0 25 53H12C9 52 8 48 8 44Z" fill="#0e7a58" />
      <Path d="M8 44C40 40 150 39 193 43C193.5 46 193 48.5 192 50L189 53H175A17.5 17.5 0 0 0 140 53H60A17.5 17.5 0 0 0 25 53H12C9 52 8 48 8 44Z" fill="#0a5c43" />
      <Path d="M15 28C38 23 54 8 90 7C110 6.5 121 13 135 24C158 24 178 27 188 35" stroke="#5fb898" strokeWidth={1.4} />
      <Path d="M49 25.5C62 15.5 76 11.5 93 11.2L94.5 25.5ZM98 11.2C110 11.8 118 17 127.5 25.5H99.5Z" fill="#16302a" />
      <Path d="M96.5 27C95 37 96 45 99 52M131 26C134 34 134 43 131 52" stroke="#063b2c" strokeWidth={1.1} />
      <Path d="M7 26.5C14 24.5 22 24.5 30 25" stroke="#063b2c" strokeWidth={2.6} strokeLinecap="round" />
      <Path d="M8 35.5 18 34" stroke="#c4281c" strokeWidth={2.8} strokeLinecap="round" />
      <Ellipse cx="183" cy="35.5" rx="5.2" ry="3.8" fill="#fff6d6" stroke="#063b2c" strokeWidth={1} />
      {[42.5, 157.5].map((x) => (
        <G key={x}>
          <Circle cx={x} cy="50" r="13.5" fill="#10231c" /><Circle cx={x} cy="50" r="9" fill="#d9e2dd" />
          {[36, 108, 180, 252, 324].map((a) => <Path key={a} d={`M${x} 47.5 ${x - 2.6} 42h5.2z`} transform={`rotate(${a} ${x} 50)`} fill="#10231c" />)}
        </G>
      ))}
    </Svg>
  );
}

/** How far the complaint has come: the car drives to the stage it has reached. */
export function Road({ status, lang: fixed }: { status: string; /** The department screens are always in English. */ lang?: Lang }) {
  const [chosen] = useLang();
  const lang = fixed ?? chosen;
  const [width, setWidth] = useState(0);
  const x = useRef(new Animated.Value(-CAR)).current;
  const at = STAGE[status] ?? 0;

  useEffect(() => {
    if (!width) return;
    const toValue = ((at + 0.5) * width) / 4 - CAR / 2;
    let live = true;
    void AccessibilityInfo.isReduceMotionEnabled().catch(() => false).then((still) => {
      if (!live) return;
      if (still) x.setValue(toValue);
      else Animated.timing(x, { toValue, duration: 1400, easing: Easing.out(Easing.cubic), useNativeDriver: true }).start();
    });
    return () => { live = false; x.stopAnimation(); };
  }, [at, width, x]);

  return (
    <View onLayout={(e) => setWidth(e.nativeEvent.layout.width)}>
      <View style={{ flexDirection: "row" }}>
        {[0, 1, 2, 3].map((i) => {
          const past = i < at || status === "CLOSED";
          const now = i === at && !past;
          return (
            <View key={i} style={{ flex: 1, alignItems: "center" }}>
              <View style={{ width: 52, height: 78, borderTopLeftRadius: 26, borderTopRightRadius: 26, overflow: "hidden", backgroundColor: past || now ? color.white : "#e3eae6" }}>
                <View style={{ height: 30, backgroundColor: past ? color.road : now ? color.marigold : "#cdd7d1" }} />
                {past && i !== at && <Ionicons name="checkmark" size={22} color={color.road} style={{ alignSelf: "center", marginTop: 4 }} />}
              </View>
              <View style={{ height: 10, alignSelf: "stretch", backgroundColor: i <= at ? color.roadDeep : color.ahead, borderTopLeftRadius: i ? 0 : 5, borderBottomLeftRadius: i ? 0 : 5, borderTopRightRadius: i < 3 ? 0 : 5, borderBottomRightRadius: i < 3 ? 0 : 5 }} />
              <T size={14} weight={i === at ? "bold" : "regular"} tone={i === at ? color.ink : color.soft} style={{ marginTop: 6, textAlign: "center" }}>{t(lang, `path${i + 1}` as Key)}</T>
            </View>
          );
        })}
      </View>
      <Animated.View testID="car" style={{ position: "absolute", top: 78 - CAR * 0.32, transform: [{ translateX: x }], pointerEvents: "none" }}><Car /></Animated.View>
    </View>
  );
}
