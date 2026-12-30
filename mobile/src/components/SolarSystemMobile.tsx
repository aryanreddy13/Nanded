import { StyleSheet, View } from "react-native";
import Svg, { Circle, G, Path, Polygon, Text as SvgText } from "react-native-svg";
import { LOOK, SIZE, SUN, solar, type SolarTask } from "../../../frontend/src/utils/solar";
import { color } from "../lib/theme";

/** The same solar system view as on the website, worked out by the same file: the case is the sun, every department a planet. */
export function SolarSystemMobile({ items, caseId, label }: { items: SolarTask[]; caseId: string; /** The picture in words. */ label: string }) {
  const { rings, planets, links } = solar(items);
  const C = SIZE / 2;
  return (
    <View testID="solar" accessible accessibilityRole="image" style={s.sky}
      accessibilityLabel={`${caseId}. ${label}`}>
      <Svg viewBox={`0 0 ${SIZE} ${SIZE}`} width="100%" height="100%">
        {rings.map((r) => <Circle key={r} cx={C} cy={C} r={r} fill="none" stroke="#ffffff" strokeOpacity={0.16} />)}
        <Circle cx={C} cy={C} r={SUN + 9} fill={color.marigold} fillOpacity={0.16} />
        <Circle cx={C} cy={C} r={SUN} fill={color.marigold} />
        <SvgText x={C} y={C + 5} textAnchor="middle" fontSize={14} fontWeight="700" fill={color.ink}>{caseId.split("-").slice(-1)[0]}</SvgText>
        {links.map((l) => (
          <G key={`${l.from}-${l.to}`}>
            <Path d={l.path} fill="none" stroke={l.met ? "#5fd39b" : color.marigold} strokeWidth={2.5} strokeDasharray={l.met ? undefined : "7 5"} />
            <Polygon points={l.head} fill={l.met ? "#5fd39b" : color.marigold} />
          </G>
        ))}
        {planets.map(({ task: p, x, y, r }) => {
          const look = LOOK[p.status] ?? LOOK.READY;
          return (
            <G key={p.number}>
              {p.status === "ESCALATED" && <Circle cx={x} cy={y} r={r + 8} fill="#ff8a7d" fillOpacity={0.22} stroke="#ff8a7d" strokeWidth={3} />}
              <Circle cx={x} cy={y} r={r} fill={look.fill} stroke="#ffffff" strokeWidth={look.dashed ? 2 : 0} strokeDasharray={look.dashed ? "4 3" : undefined} />
              <SvgText x={x} y={y + 1} textAnchor="middle" fontSize={16} fontWeight="700" fill={look.ink}>{p.number}</SvgText>
              <SvgText x={x} y={y + 14} textAnchor="middle" fontSize={11} fontWeight="700" fill={look.ink}>{look.sign}</SvgText>
            </G>
          );
        })}
      </Svg>
    </View>
  );
}

const s = StyleSheet.create({
  sky: { width: "100%", maxWidth: 400, alignSelf: "center", aspectRatio: 1, borderRadius: 16, backgroundColor: color.roadDeep, overflow: "hidden" },
});
