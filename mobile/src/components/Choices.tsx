import { useMemo, useState } from "react";
import { FlatList, Modal, Pressable, StyleSheet, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import type { PlaceOption, QuestionChoices } from "../lib/api";
import { t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color, font } from "../lib/theme";
import type { Shown } from "./Bubble";
import { Button, LinkButton, T } from "./ui";

interface Props {
  choices: QuestionChoices; busy: boolean;
  /** `text` goes to the server; `shown` is what the citizen reads in the conversation. */
  onAnswer: (text: string, shown: Shown) => void;
  onNotListed: () => void;
}

/** What the current question can be answered with by a tap: yes or no, a complaint type, or a taluka. */
export function Choices({ choices, busy, onAnswer, onNotListed }: Props) {
  const [lang] = useLang();
  const [open, setOpen] = useState(false);
  const { category_guess: guess, category_options: categories = [], taluka_options: places = [] } = choices;
  return (
    <>
      {guess && (
        <View style={s.wrap}>
          <Button label={t(lang, "guessYes")} disabled={busy} onPress={() => onAnswer(guess.category_id, { text: t(lang, "guessYes"), key_: "guessYes" })} />
          <Button kind="quiet" label={t(lang, "guessNo")} disabled={busy} onPress={() => onAnswer("no", { text: t(lang, "guessNo"), key_: "guessNo" })} />
        </View>
      )}
      {categories.length > 0 && (
        <View style={{ gap: 8 }}>
          <T weight="semibold">{t(lang, "pickCategory")}</T>
          {categories.map((c) => <Button key={c.category_id} kind="quiet" label={c.label} disabled={busy} style={{ justifyContent: "flex-start" }} onPress={() => onAnswer(c.category_id, { text: c.label, id: c.category_id })} />)}
        </View>
      )}
      {places.length > 0 && (
        <View>
          <Button kind="act" icon="location-outline" label={t(lang, "pickTaluka")} disabled={busy} onPress={() => setOpen(true)} />
          {choices.allow_unverified_location && <LinkButton label={t(lang, "notListed")} disabled={busy} onPress={onNotListed} />}
          <PlacePicker places={places} open={open} onClose={() => setOpen(false)} onPick={(p) => { setOpen(false); onAnswer(p.id, { text: p.label, id: p.id }); }} />
        </View>
      )}
    </>
  );
}

/** A long list to choose one from, with a search. `search`: what is looked for, when it is not a taluka. */
export function PlacePicker({ places, open, onClose, onPick, search }: { places: PlaceOption[]; search?: string; open: boolean; onClose: () => void; onPick: (p: PlaceOption) => void }) {
  const [lang] = useLang();
  const [filter, setFilter] = useState("");
  const found = useMemo(() => {
    const wanted = filter.trim().toLowerCase();
    return places.filter((p) => `${p.label} ${p.id} ${p.group ?? ""} ${p.also ?? ""}`.toLowerCase().includes(wanted));
  }, [places, filter]);
  return (
    <Modal visible={open} animationType="slide" onRequestClose={onClose}>
      <SafeAreaView style={{ flex: 1, backgroundColor: color.white }}>
        <View style={s.bar}>
          <TextInput autoFocus style={s.search} accessibilityLabel={search ?? t(lang, "searchTaluka")} placeholder={search ?? t(lang, "searchTaluka")} placeholderTextColor={color.soft} value={filter} onChangeText={setFilter} />
          <LinkButton label={t(lang, "cancel")} onPress={onClose} />
        </View>
        <FlatList data={found} keyExtractor={(p) => p.id} keyboardShouldPersistTaps="handled" ListEmptyComponent={<T tone={color.soft} style={{ padding: 20 }}>{t(lang, "noPlace")}</T>}
          renderItem={({ item }) => (
            <Pressable accessibilityRole="button" onPress={() => onPick(item)} style={({ pressed }) => [s.place, pressed && { backgroundColor: color.roadTint }]}>
              <T weight="semibold">{item.label}</T>
              {item.group && <T size={14} tone={color.soft}>{item.group}</T>}
            </Pressable>
          )} />
      </SafeAreaView>
    </Modal>
  );
}

const s = StyleSheet.create({
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  bar: { flexDirection: "row", alignItems: "center", gap: 14, padding: 16, borderBottomWidth: 1, borderColor: color.line },
  search: { flex: 1, minHeight: 50, borderRadius: 12, backgroundColor: color.ground, paddingHorizontal: 14, fontFamily: font.regular, fontSize: 17, color: color.ink },
  place: { minHeight: 56, paddingHorizontal: 20, paddingVertical: 8, justifyContent: "center", borderBottomWidth: 1, borderColor: color.line },
});
