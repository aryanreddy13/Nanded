import { useSyncExternalStore } from "react";
import { citizen } from "../api/client";

export const useCitizen = () => useSyncExternalStore(citizen.subscribe, citizen.get);
