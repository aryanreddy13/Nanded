import AsyncStorage from "@react-native-async-storage/async-storage";
import { officer } from "../src/lib/officer";

function makeFakeJwt(expSeconds: number): string {
  const payload = Buffer.from(JSON.stringify({ sub: "SUPERVISOR", dom: "district", exp: expSeconds })).toString("base64url");
  return `${payload}.sig`;
}

describe("officer session expiry", () => {
  beforeEach(async () => {
    await AsyncStorage.clear();
    officer.clear();
  });

  test("keeps a valid future token", async () => {
    const exp = Math.floor(Date.now() / 1000) + 3600;
    officer.set({ token: makeFakeJwt(exp), officer_id: "SUPERVISOR", name: "Test Sup", department_id: "D001", level: 2 });
    expect(officer.get()?.officer_id).toBe("SUPERVISOR");
    await officer.load();
    expect(officer.get()?.officer_id).toBe("SUPERVISOR");
  });

  test("drops an expired token on get and load", async () => {
    const exp = Math.floor(Date.now() / 1000) - 60;
    await AsyncStorage.setItem(
      "nyaya.officer",
      JSON.stringify({ token: makeFakeJwt(exp), officer_id: "SUPERVISOR", name: "Expired", department_id: "D001", level: 2 }),
    );
    await officer.load();
    expect(officer.get()).toBeNull();
  });
});
