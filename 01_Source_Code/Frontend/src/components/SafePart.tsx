import { Component, type ReactNode } from "react";
import { t } from "../i18n";
import { useLang } from "../i18n/useLang";

function Sorry() {
  const [lang] = useLang();
  return (
    <div role="alert" className="m-5 rounded-xl bg-marigold-tint p-5">
      <p className="font-medium">{t(lang, "partFailed")}</p>
      <button type="button" className="btn btn-quiet mt-3" onClick={() => window.location.reload()}>{t(lang, "partReload")}</button>
    </div>
  );
}

/** A fault in one part shows a short note there; the rest of the page stays. Give it a `key` that changes with what it shows. */
export class SafePart extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <Sorry /> : this.props.children; }
}
