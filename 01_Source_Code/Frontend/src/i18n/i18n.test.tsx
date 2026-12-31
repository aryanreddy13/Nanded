import { act, render, screen } from "@testing-library/react";
import { beforeEach } from "vitest";
import en from "./en.json";
import hi from "./hi.json";
import mr from "./mr.json";
import { useLang } from "./useLang";

beforeEach(() => sessionStorage.clear());

test("every text exists in all three languages", () => {
  expect(Object.keys(hi).sort()).toEqual(Object.keys(en).sort());
  expect(Object.keys(mr).sort()).toEqual(Object.keys(en).sort());
});

test("a language picked in one place changes every part of the page", () => {
  const Header = () => <p>{useLang()[0]}</p>;
  const Picker = () => { const [, set] = useLang(); return <button onClick={() => set("mr")}>pick</button>; };
  render(<><Header /><Picker /></>);
  expect(screen.getByText("en")).toBeInTheDocument();
  act(() => screen.getByRole("button").click());
  expect(screen.getByText("mr")).toBeInTheDocument();
});
