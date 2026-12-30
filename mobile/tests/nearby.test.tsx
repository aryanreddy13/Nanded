import { fireEvent, screen } from "@testing-library/react-native";
import { NearbyIncidents } from "../src/components/NearbyIncidents";
import { api } from "../src/lib/api";
import { show } from "./helpers";

afterEach(() => jest.restoreAllMocks());

test("the home screen shows an area incident nearby with one tap to join", async () => {
  const near = { area_id: 4, grievance_id: "NS-000001", people: 50, people_text: "", problem: "Flooding", place: "Loha", department: "Water", status: "ASSIGNED", status_text: "Assigned", due_at: "", area_title: "Flood in Loha" };
  jest.spyOn(api, "areaNear").mockResolvedValue([near]);
  const join = jest.spyOn(api, "join").mockResolvedValue({ ...near, people: 51, joined: true, first: false });
  await show(<NearbyIncidents lang="en" />);
  expect(await screen.findByText("Flood in Loha")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Same problem, join" }));
  expect(await screen.findByText("51 people reported this")).toBeOnTheScreen();
  expect(join).toHaveBeenCalledWith("NS-000001", { phone: "9876543210", language: "en" });
});
