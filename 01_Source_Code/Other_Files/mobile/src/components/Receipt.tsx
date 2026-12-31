import * as Clipboard from "expo-clipboard";
import { useState } from "react";
import { View } from "react-native";
import { named, t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { People } from "./SameProblem";
import { Button, Card, mark, T } from "./ui";

function Copy({ value }: { value: string }) {
  const [lang] = useLang();
  const [copied, setCopied] = useState(false);
  return <Button kind="quiet" icon={copied ? "checkmark" : "copy-outline"} label={t(lang, copied ? "copied" : "copy")} style={{ alignSelf: "flex-start" }}
    onPress={() => { Clipboard.setStringAsync(value).then(() => setCopied(true)).catch(() => {}); }} />;
}

/** What a citizen keeps after registering: the complaint number and, for private cases, the code. */
export function Receipt({ id, status, token, people, note }: { id: string; status?: string; token?: string | null; people?: number | null; note?: string }) {
  const [lang] = useLang();
  return (
    <Card>
      <View>
        <People n={people} lang={lang} />
        {!note && <T tone={color.soft}>{t(lang, "submitted")}</T>}
        <T weight="bold" size={32} selectable style={mark}>{id}</T>
        {status && <T weight="semibold">{named(lang, `st_${status}`, status)}</T>}
      </View>
      {!!note && <T weight="semibold">{note}</T>}
      <T>{t(lang, "keepNumber")}</T>
      <Copy value={id} />
      {token && (
        <View style={{ backgroundColor: color.marigoldTint, borderRadius: 12, padding: 14, gap: 8 }}>
          <T weight="semibold">{t(lang, "token")}</T>
          <T weight="bold" selectable>{token}</T>
          <Copy value={token} />
        </View>
      )}
    </Card>
  );
}
