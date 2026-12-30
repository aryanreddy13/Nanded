import "@testing-library/jest-dom/vitest";
import { beforeEach, vi } from "vitest";

// A test must never reach a server that happens to run on this PC. What a test needs, it supplies itself.
beforeEach(() => { vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("no network in tests")))); });
