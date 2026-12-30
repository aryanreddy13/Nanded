process.env.EXPO_PUBLIC_VOICE_URL = "https://voice.example";
jest.mock("@react-native-async-storage/async-storage", () => require("@react-native-async-storage/async-storage/jest/async-storage-mock"));
jest.mock("expo-crypto", () => ({ randomUUID: () => "session-1" }));
jest.mock("../src/lib/audio", () => ({ play: jest.fn(async () => {}), hush: jest.fn(), beep: jest.fn(async () => {}), useVoice: jest.fn(() => ({ recording: false, toggle: jest.fn() })) }));
jest.mock("../src/lib/where", () => ({ whereAmI: jest.fn(async () => null) }));
