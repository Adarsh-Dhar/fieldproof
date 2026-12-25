import { createContext, useContext } from "react";

export interface ToastItem {
  id: number; kind: "success" | "error" | "info"; text: string;
}

export const ToastContext =
  createContext<(kind: ToastItem["kind"], text: string) => void>(() => {});

export function useToast() {
  return useContext(ToastContext);
}
