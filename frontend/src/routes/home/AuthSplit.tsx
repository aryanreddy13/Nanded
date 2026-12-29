import type { ReactNode } from "react";
import heritageImg from "../../assets/maharashtra-heritage.jpg";

export function AuthArtwork() {
  return (
    <img
      src={heritageImg}
      alt="Maharashtra heritage illustration"
      className="ns-auth-img"
    />
  );
}

export function AuthSplit({
  header,
  fullHeight = false,
  children,
}: {
  header?: ReactNode;
  fullHeight?: boolean;
  children: ReactNode;
}) {
  return (
    <div className={`ns-auth-split ${fullHeight ? "ns-auth-split-full" : ""}`}>
      <div className="ns-auth-left">
        <div className="mx-auto flex w-full max-w-[490px] flex-col">
          {header && <div className="mb-8">{header}</div>}
          {children}
        </div>
      </div>
      <div className="ns-auth-right" aria-hidden="true">
        <AuthArtwork />
      </div>
    </div>
  );
}
